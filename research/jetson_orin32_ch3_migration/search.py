"""Chapter 3 architectural port and matched finite diagnostic policies."""

from collections import Counter
from dataclasses import dataclass
from itertools import product
import json
from time import perf_counter
from types import SimpleNamespace

import numpy as np

from runtime import Action, EPS, TAIL, Replay, snapshot
from engine import GUARD, LIMIT, ledger, recurrence
from thermal import cert, readings, verify_schedule
from audit import IndependentTile
from preflight import independent_finite

BUDGET=60.
CERT_RESERVE=2.0


class Expired(Exception):
    pass


@dataclass
class Prefix:
    seq: tuple
    state: np.ndarray
    lower: np.ndarray
    upper: np.ndarray
    energy: float
    watts: float
    drain: float
    risk: float
    slack: float
    backlog: tuple


def setup_prefix(p):
    temperature=p.thermal.to_temp(p.y0)
    carry=(0.,0.)
    if p.history:
        # Cheap advisory residual at the start. Exact queues are reconstructed
        # from the audited seam before every actual replay.
        carry=tuple(max([abs(v[8]) for v in p.history["pending"] if v[4]==i and v[5]=="running"] or [0.])
                    for i in (1,2))
    return Prefix((),p.y0.copy(),temperature.copy(),temperature.copy(),0.,0.,0.,
                  max(temperature-LIMIT),float("inf"),carry)


def resource_plane(p,rate,f):
    g,d=p.lookup[f]
    durations=p.dt[g,d]
    watts=p.w[g,d]
    stocks=np.zeros((2,2,4))
    for k,m,j in product(range(2),range(2),range(4)):
        lane=p.lane[k,m,j]
        if lane>=0:
            stocks[k,m,lane]+=durations[k,m,j]
    totals=(durations*watts).sum(axis=-1)
    rates=np.array([40,rate])
    order=(0,1,2,3)
    base=2*rates@stocks[:,0,:]
    diff=2*(stocks[:,1,:]-stocks[:,0,:])
    loads=np.column_stack((base,diff.T))
    cost=np.r_[2*rates@totals[:,0]+2*p.el.base_w(*f,p.bypass).sum(),
               2*(totals[:,1]-totals[:,0])]
    # Per-task GPU fallback mixture contributes to the GPU load and the cost
    # for an increase in a logical DLA quota.
    return loads,cost


class Candidates:
    def __init__(self,p,frozen):
        self.p=p
        self.sample=frozen["synthesize"]
        self.groups={}
        for n in set(p.loaded):
            grid=p.el.capacity(n)
            for f in p.lookup:
                indices=np.flatnonzero(grid["cap"]&grid["budget"]&(grid["gpu"]==f[0])&(grid["dla"]==f[1]))
                if not len(indices):
                    continue
                xy=np.column_stack((grid["a"][indices],grid["b"][indices]))
                plane,cost=resource_plane(p,n,f)
                energy=cost[0]+xy@cost[1:]
                # Confirm dimensional equivalence against the frozen power
                # and capacity ledger across the entire candidate group.
                utilization=plane[:,0]+xy@plane[:,1:].T
                assert np.max(abs(utilization/2-grid["u"][indices]))<1e-9
                heat=p.el.heat(grid,indices,p.bypass)
                assert np.max(abs(energy/2-heat.sum(axis=1)))<1e-9
                self.groups[n,f]=(xy,plane,cost,energy)

    def actions(self,prefix,window,mapping):
        n=self.p.loaded[window]
        for f in self.p.lookup:
            val=self.groups.get((n,f))
            if val is None:
                continue
            xy,plane,cost,energy=val
            if mapping is not None:
                x,y=mapping[window]
                if np.any((xy[:,0]==x)&(xy[:,1]==y)):
                    yield Action(*f,x,y)
                continue
            coeff=plane[1:3].copy()
            hand=(prefix.seq[-1].freq if prefix.seq else self.p.initial)
            coeff[:,0]+=np.asarray(prefix.backlog)+np.array([GUARD*(x!=y) for x,y in zip(f,hand)])
            predicted=np.max(coeff[:,0]+xy@coeff[:,1:].T,axis=1)
            score=np.lexsort((xy[:,1],xy[:,0],energy,predicted))
            k=score[0]
            center=[tuple(xy[k])]
            x=np.arange(41)
            slope=coeff[0,2]-coeff[1,2]
            line=((coeff[1,0]-coeff[0,0]+x*(coeff[1,1]-coeff[0,1]))/slope
                  if abs(slope)>1e-12 else np.full(41,float(xy[k,1])))
            slots=min(4,len(xy))
            opts=self.sample(coeff*(1.3/2),np.empty((0,3)),center,line,cost,40,n,slots)
            allowed=set(map(tuple,xy))
            keep=[k for k in dict.fromkeys(opts) if k in allowed]
            # The timing-plane selector is advisory. Fill any cuts lost to the
            # independent CPU or 40 W envelope with legal analytic neighbours.
            if len(keep)<slots:
                for a in map(tuple,xy[score]):
                    if a not in keep:
                        keep.append(a)
                    if len(keep)==slots:
                        break
            for a,b in keep:
                yield Action(*f,int(a),int(b))


def next_prefix(p,s,a,last,counts,policy):
    start=len(s.seq)*2.
    finish=start+2
    end=finish+(TAIL if last else 0.)
    seq=s.seq+(a,)
    clock=perf_counter()
    timing=p.make(seq)
    counts["replay_s"]+=perf_counter()-clock
    counts["tried"]+=1
    r=timing.stream.deadline
    q=timing.end[:,3]
    due=np.ones(len(r),dtype=bool) if last else r<=(p.offset+finish+EPS)
    slack=float(np.min(r-q))
    if np.any((r-q<-EPS)&due):
        counts["deadline_rejected"]+=1
        return None
    clock=perf_counter()
    ledger1=p.slice(timing,start,end)
    q1=ledger1[2]
    watts=float(np.max(q1.sum(axis=1)))
    if watts>40+EPS:
        counts["power_rejected"]+=1
        counts["heat_s"]+=perf_counter()-clock
        return None
    dt=ledger1[1]-ledger1[0]
    # The ordinary arm books all electrical energy. With the registered zero
    # coefficient it needs no thermal search propagation before certification.
    if policy=="ordinary":
        z,l,h=s.state,s.lower,s.upper
        e=float(dt@q1.sum(axis=1))
    else:
        z,l,h,e,_=p.thermal.run(ledger1,s.state)
    ll,hh=np.maximum(l,s.lower),np.maximum(h,s.upper)
    # Frozen risk structure: max of inherited/current peak and a one-window
    # constant-power forecast. Dual limits replace the old scalar threshold.
    if policy=="chapter3" and not last:
        average=(dt@q1)/(end-start)
        _,_,pred,_,_=p.thermal.run((np.array([0.]),np.array([2.]),average[None,:]),z)
        forecast=max(pred-LIMIT)
    else:
        forecast=max(hh-LIMIT)
    counts["heat_s"]+=perf_counter()-clock
    boundary=p.offset+finish
    drain=max(0.,float(q.max()-boundary))
    backlog=tuple(max(0.,float(np.max(np.where(timing.lane==lane,timing.end,-1.)))-boundary) for lane in (1,2))
    node=Prefix(seq,z,ll,hh,s.energy+e,max(s.watts,watts),drain,
                max(float(max(hh-LIMIT)),float(forecast)),slack,backlog)
    # Greedy policy uses only the actual current window, excluding the forecast.
    return node,float(max(h-LIMIT))


def keep_full(nodes,width,diverse,final):
    if not nodes:
        return []
    pairs=[]
    for i,n in enumerate(nodes):
        pairs.append(dict(id=i,config=n.seq,energy=n.energy,drain=n.drain,risk=n.risk))
    ordered=sorted(pairs,key=lambda t:(round(t["energy"],11),t["config"]))
    if final:
        return sorted(nodes,key=lambda n:(max(0,float(max(n.upper-LIMIT))),n.energy,n.seq))
    selected=diverse(ordered,False)
    if width>len(selected):
        used={r["id"] for r in selected}
        selected.extend(r for r in ordered if r["id"] not in used)
    return [nodes[r["id"]] for r in selected[:width]]


def beam(problem,actions,policy,frozen,stop,counts,mapping=None):
    states=[setup_prefix(problem)]
    final_choices=[]
    for j in range(len(problem.loaded)):
        last=j==len(problem.loaded)-1
        pool=[]
        for s in states:
            for act in actions.actions(s,j,mapping):
                if perf_counter()>=stop:
                    counts["interrupted_layer"]=j+1
                    return final_choices
                nxt=next_prefix(problem,s,act,last,counts,policy)
                if nxt is not None:
                    pool.append(nxt)
        counts["layers"]+=1
        if not pool:
            return []
        if policy=="ordinary":
            selected=[n for n,_ in sorted(pool,key=lambda t:(t[0].energy,t[0].seq))]
        elif policy=="greedy":
            selected=[n for n,_ in sorted(pool,key=lambda t:(max(0,t[1]),t[0].energy,t[0].seq))]
        else:
            selected=keep_full([n for n,_ in pool],4,frozen["diverse"],last)
        if last:
            final_choices=selected
        else:
            states=selected[:1] if policy in ("ordinary","greedy") else selected
    return final_choices


def continuous_suffix(case,history,problem,node):
    seq=node.seq
    if set(problem.loaded)!={60}:
        return {}
    ext=Replay(case,((60,problem.horizon+12),),history)
    s=ext.make(seq+(seq[-1],)*6)
    if np.any(s.end[:,3]>s.stream.deadline+EPS):
        return dict(suffix="deadline")
    at=ext.offset+problem.horizon+4.
    if not recurrence(s,at,2.):
        return dict(suffix="no_period_proof")
    L=ledger(s,ext.el,ext.bypass,at,at+2)
    at2=ledger(s,ext.el,ext.bypass,at+2,at+4)
    if (len(L[0])!=len(at2[0]) or not np.allclose(L[0]+2,at2[0],atol=4e-10,rtol=0)
            or not np.allclose(L[2],at2[2],atol=1e-9,rtol=0)):
        return dict(suffix="no_power_period_proof")
    zy=ext.thermal.fixed_point(L)
    y,l,h,e,_=ext.thermal.run(L,zy)
    assert np.max(abs(zy-y))<=1e-8
    period_q=float(max(L[2].sum(axis=1)))
    P=SimpleNamespace(freq=ext.initial,intervals=list(zip(*L)))
    alt=IndependentTile(P,ext.initial,ext.el,ext.net,{})
    mat=alt.xops[-1]
    independent=np.linalg.solve(np.eye(6)-mat[:6,:6],mat[:6,7])
    assert np.max(abs(independent+ext.net.ambient-ext.thermal.to_temp(zy)))<1e-7
    _,e2,l2,h2,watts=alt.step(independent)
    assert abs(e-e2)<1e-7
    prefix=ledger(s,ext.el,ext.bypass,ext.offset,at)
    z,lo,hi,_,_=ext.thermal.run(prefix,ext.y0)
    qpre=float(max(prefix[2].sum(axis=1)))
    order=bool(np.all(ext.thermal.to_temp(z)<=ext.thermal.to_temp(zy)+1e-10))
    period=cert(l,h,period_q)
    i_status=cert(l2,h2,watts)
    assert {i_status,period}!={"safe","hot"}
    status=cert(np.maximum(lo,l),np.maximum(hi,h)+1e-9,max(period_q,qpre))
    if status=="safe" and not order:
        status="unproved_startup_order"
    return dict(suffix=status,suffix_period=period,suffix_independent=i_status,suffix_order_proved=int(order),
                suffix_hot_hi=max(h[:3]),suffix_ttp_hi=h[4],suffix_cycle_j=e)


def solve(case,phases,history,method,frozen,receipt=None):
    start=perf_counter()
    def emit(payload):
        if receipt is not None:
            with receipt.open("a",encoding="utf8",newline="\n") as handle:
                handle.write(json.dumps(payload,ensure_ascii=False,
                    default=lambda v:v.item() if isinstance(v,np.generic) else str(v))+"\n")
    stop=start+BUDGET
    if method not in ("ordinary","greedy","chapter3"):
        raise ValueError(method)
    p=Replay(case,phases,history)
    sampler=Candidates(p,frozen)
    counts=Counter(constructed_s=perf_counter()-start)
    if history:
        probe=p.make([next(sampler.actions(setup_prefix(p),0,None))])
        assert snapshot(probe,p.offset)==[tuple(r) for r in history["pending"]]
    seed_budget=stop-CERT_RESERVE
    terminals=beam(p,sampler,method,frozen,seed_budget,counts)
    tested={}
    incumbent=None
    first=None
    first_recipe=None
    best_ignoring_heat=None
    trace=[]
    checks=[]
    def take(node,stage):
        nonlocal incumbent,first,best_ignoring_heat,first_recipe
        if perf_counter()>=stop or node.seq in tested:
            return
        now=perf_counter()
        s,result,_,L,z=p.incumbent(node.seq)
        assert abs(node.energy-result["energy_j"])<1e-7
        proof=independent_finite(p,s,L,result)
        if perf_counter()<stop:
            emit(dict(event="certificate",stage=stage,recipe="|".join(a.text for a in node.seq),
                      **result,**proof))
        timestamp=perf_counter()-start
        counts["cert_s"]+=perf_counter()-now
        counts["cert_n"]+=1
        if timestamp>=BUDGET:
            counts["late_cert_n"]+=1
            return
        desc=dict(feasible=result["status"]==proof["independent"]=="safe",
                  action_node=node,data=result,stage=stage,proof=proof,time=timestamp)
        tested[node.seq]=desc
        checks.append(dict(stage=stage,t_s=timestamp,recipe="|".join(q.text for q in node.seq),**result,**proof))
        if best_ignoring_heat is None or result["energy_j"]<best_ignoring_heat["data"]["energy_j"]:
            best_ignoring_heat=desc
        if desc["feasible"]:
            if first is None:
                first=timestamp
                first_recipe=desc
            if incumbent is None or result["energy_j"] < incumbent["data"]["energy_j"]-1e-9:
                incumbent=desc
    if terminals:
        take(min(terminals,key=lambda s:(s.energy,s.seq)),"initial_energy")
        for node in terminals[:(10 if method=="chapter3" else 1)]:
            take(node,"search")
    search_best=incumbent
    if method=="chapter3" and incumbent is not None:
        safe=sorted((r for r in tested.values() if r["feasible"]),key=lambda v:v["data"]["energy_j"])
        mappings={}
        for r in safe:
            node=r["action_node"]
            signature=tuple((a.a,a.b) for a in node.seq)
            mappings.setdefault(signature,r)
        seeds=list(mappings)[:4]
        hot=[r for r in tested.values() if r["data"]["status"]=="hot" and r["data"]["energy_j"]<safe[0]["data"]["energy_j"]-1e-9]
        if hot:
            node=min(hot,key=lambda r:r["data"]["energy_j"])["action_node"]
            signature=tuple((a.a,a.b) for a in node.seq)
            if signature not in seeds:
                seeds=seeds[:3]+[signature]
                counts["hot_only_seed"]+=1
        counts["mapping_seeds"]=len(seeds)
        for signature in seeds:
            if perf_counter()>=stop-CERT_RESERVE:
                break
            t=perf_counter()
            c=Counter()
            refined=beam(p,sampler,"chapter3",frozen,stop-CERT_RESERVE,c,signature)
            counts["refinement_tried"]+=c["tried"]
            counts["refinement_s"]+=perf_counter()-t
            if refined:
                assert tuple((a.a,a.b) for a in refined[0].seq)==signature
                take(refined[0],"joint_clock_refinement")
    point=incumbent or best_ignoring_heat
    result_out=dict(method=method,budget_s=BUDGET,delivered=int(incumbent is not None),first_safe_s=first,
                    termination="budget" if perf_counter()>=stop else "finite_diagnostic_search")
    if best_ignoring_heat:
        recorded=best_ignoring_heat["data"]
        result_out.update(unrestricted_min_j=recorded["energy_j"],unrestricted_thermal=recorded["status"])
    if point is not None:
        node=point["action_node"]
        data=point["data"]
        timing,_,temp,L,_=p.incumbent(node.seq,True)
        result_out.update(**data,**point["proof"],stage=point["stage"],
            recipe="|".join(a.text for a in node.seq),switch_count=len([s for s in timing.switches if s[0]>=p.offset-EPS]),
            minimum_slack_ms=1000*min((timing.stream.deadline-timing.end[:,3])[timing.stream.release>=p.offset-EPS]),
            maximum_carried=max(len(snapshot(timing,p.offset+t)) for t in range(0,int(p.horizon),2)),
            before_refinement_j=search_best["data"]["energy_j"] if search_best else "",
            before_refinement_status=search_best["data"]["status"] if search_best else "",
            before_refinement_recipe="|".join(a.text for a in search_best["action_node"].seq) if search_best else "")
        if perf_counter()<stop-.6:
            result_out.update(continuous_suffix(case,history,p,node))
        else:
            result_out["suffix"]="budget"
        times=np.r_[L[0][0],L[1]]-p.offset
        for i in np.unique(np.r_[np.linspace(0,len(times)-1,96,dtype=int),np.argmax(temp[:,:3].max(axis=1)),np.argmax(temp[:,4])]):
            trace.append(dict(time_s=times[i],**dict(zip(("cpu","gpu","dla","internal","ttp","sink"),temp[i]))))
    if perf_counter()<stop:
        emit(dict(event="final_receipt",decision=result_out,stage_cost=dict(counts)))
    spent=perf_counter()-start
    if spent>BUDGET:
        result_out["delivered"]=0
        result_out["termination"]="budget_no_receipt"
    result_out.update(total_s=spent,**counts)
    return result_out,checks,trace
