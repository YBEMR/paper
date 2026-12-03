"""Independent RC, event propagation and resource-ledger verification."""

import argparse
from collections import Counter
import csv
import gzip
import json

import numpy as np
from scipy.linalg import expm

from platform32 import Electrical, EPS, LIMIT, REG, RESULTS, SERVICE, TREF, heat_net, save
from steady import electrothermal, scope_mask, summarize


def csv_rows(path):
    opener = gzip.open if path.suffix==".gz" else open
    with opener(path,"rt",newline="",encoding="utf-8") as file:
        return list(csv.DictReader(file))


def standalone_steady_checks(output):
    max_residual=0
    comparisons=0
    cfg=REG["heat"]
    for mode in REG["modes"]:
        for w in REG["power_cases"]:
            el=Electrical(mode,w,"nominal",False)
            for b in REG["loads_b"]:
                grid=el.capacity(b)
                ids=np.flatnonzero(grid["cap"]&grid["budget"])[::97]
                if not len(ids):
                    continue
                for family in cfg["local"]:
                    for bypass in cfg["background_ttp_fraction"]:
                        for amb,rpa in ((25,0.4),(50,1)):
                            net=heat_net(family,rpa,amb)
                            energy,t,res=electrothermal(el,grid,ids,net,bypass)
                            source=el.heat(grid,ids,bypass)
                            actual=source*(1+el.alpha*(t-TREF))
                            # From branch heat conservation, without the conductance matrix.
                            ttp=amb+rpa*energy
                            common=ttp+cfg["common"]*(energy-actual[:,4])
                            local=common[:,None]+actual[:,:3]*np.array(cfg["local"][family])
                            duplicate=np.column_stack((local,common,ttp,amb+rpa*(1-REG["external_plate_share"])*energy))
                            error=np.max(np.abs(duplicate-t))
                            assert error<2e-9
                            max_residual=max(max_residual,error,res)
                            comparisons+=len(ids)
    tables=sorted(output.glob("steady_*_*.csv.gz"))
    assert len(tables)==8
    count=Counter()
    for path in tables:
        records=csv_rows(path)
        assert len(records)==3888
        for row in records:
            n,s=int(row["admissible"]),int(row["safe_quotas"])
            cat=row["category"]
            if not n:
                assert cat=="D" and s==0 and row["d_reason"] in ("power","capacity")
            else:
                t=int(row["tied_safe_count"])
                assert cat==("A" if t else "B" if s else "C")
                assert s<=n
                assert float(row["cool_hotspot_c"])<=float(row["energy_hotspot_c"])+1e-8
                assert float(row["energy_power_envelope_w"])<=40+EPS
            count[cat]+=1
    from pareto import unpack
    fronts,groups,checked=0,0,0
    masks=sorted(output.glob("front_*.csv.gz"))
    assert len(masks)==8
    for path in masks:
        rows=csv_rows(path)
        assert len(rows)==3888
        for index,row in enumerate(rows):
            ids=unpack(row["mask"],int(row["domain_size"]))
            assert len(ids)==int(row["count"])
            fronts+=len(ids)
            groups+=1
            if index%139==0:
                el=Electrical(row["mode"],row["power"],row["timing"],bool(int(row["fallback"])))
                grid=el.capacity(int(row["b_per_s"]))
                scope=None if row["scope"]=="full" else tuple(map(float,row["scope"].split("/")))
                valid=np.flatnonzero(grid["cap"] & grid["budget"] & scope_mask(grid,scope))
                if len(valid):
                    net=heat_net(row["thermal"],float(row["rpa"]),float(row["ambient_c"]))
                    en,t,res=electrothermal(el,grid,valid,net,float(row["bypass"]))
                    _,front=summarize({},grid,scope,valid,en,t,res)
                    assert np.array_equal(sorted(front),ids)
                else:
                    assert not len(ids)
                checked+=1
    info=dict(steady_rows=sum(count.values()),steady_classes=dict(count),front_points=fronts,
              front_groups=groups,front_groups_rebuilt=checked,
              independent_steady_candidates=comparisons,max_steady_residual=max_residual)
    (output/"steady_audit.json").write_text(json.dumps(info,indent=2,sort_keys=True)+"\n",encoding="utf-8",newline="\n")
    return info


def audit_tasks(tile,el,bypass):
    lanes={}
    precedence={}
    for row in tile.tasks:
        lanes.setdefault(row["resource"],[]).append(row)
        precedence.setdefault(row["request"],[]).append(row)
        assert row["release_s"]<=row["start_s"]+EPS
        assert row["end_s"]<=row["deadline_s"]+EPS
    for lane in lanes.values():
        lane.sort(key=lambda r:r["start_s"])
        assert all(r["end_s"]<=s["start_s"]+EPS for r,s in zip(lane,lane[1:]))
    for chain in precedence.values():
        chain.sort(key=lambda r:r["start_s"])
        assert chain[0]["stage"]=="pre" and chain[-1]["stage"]=="post"
        assert all(r["end_s"]<=s["start_s"]+EPS for r,s in zip(chain,chain[1:]))
    base=el.base_w(*tile.freq,bypass)
    actual=np.broadcast_to(base,(len(tile.intervals),6)).copy()
    middles=np.array([(start+end)/2 for start,end,_ in tile.intervals])
    for row in tile.tasks:
        i=row["resource"] if row["resource"] in (1,2) else 0
        actual[:,i]+=row["w"]*((row["start_s"]<=middles)&(middles<row["end_s"]))
    assert np.allclose(actual,np.array([q for _,_,q in tile.intervals]),atol=1e-10)
    return len(precedence)


class IndependentTile:
    """General augmented-matrix exponential and logarithmic-norm enclosure."""
    def __init__(self,tile,prior,el,net,cache):
        self.ambient=net.ambient
        adjustment=np.zeros(6)
        adjustment[1:3]=[v*(a!=b) for a,b,v in zip(tile.freq,prior,SERVICE["switch_extra_w"])]
        transitions=[np.eye(8)]
        deriv,source,betas,rate,length,qbase=[],[],[],[],[],[]
        for start,end,q in tile.intervals:
            q=q+(adjustment if end<=SERVICE["switch_ms"]/1000+EPS else 0)
            beta=el.alpha*q
            src=q*(1+el.alpha*(net.ambient-TREF))
            a=(np.diag(beta)-net.g)/net.c[:,None]
            dt=end-start
            key=(tuple(q),round(dt,13))
            if key not in cache:
                mat=np.zeros((8,8))
                mat[:6,:6]=a
                mat[:6,7]=src/net.c
                mat[6,:6]=beta
                mat[6,7]=src.sum()
                cache[key]=expm(mat*dt)
            transitions.append(cache[key]@transitions[-1])
            deriv.append(a)
            source.append(src/net.c)
            rate.append(max(0,(np.diag(a)+(np.abs(a).sum(axis=1)-np.abs(np.diag(a)))).max()))
            length.append(dt)
            betas.append(beta)
            qbase.append(src.sum())
        self.xops,self.a,self.src,self.beta,self.q0=map(np.array,(transitions,deriv,source,betas,qbase))
        self.dt,self.rate=np.array(length),np.array(rate)

    def step(self,x):
        states=self.xops@np.r_[x,0,1]
        start,end=states[:-1,:6],states[1:,:6]
        derivative=np.einsum("nij,nj->ni",self.a,start)+self.src
        curvature=(np.linalg.norm(np.einsum("nij,nj->ni",self.a,derivative),ord=np.inf,axis=1)
                   *np.exp(self.dt*self.rate))[:,None]
        t=self.dt[:,None]
        delta=np.where(np.abs(derivative)>curvature*t+1e-12,0,curvature*t*t/8)
        upper=np.maximum(start,end)+delta
        return (states[-1,:6],states[-1,6],states[:,:6].max(axis=0)+self.ambient,
                upper.max(axis=0)+self.ambient,np.max(self.q0+np.einsum("ni,ni->n",self.beta,upper)))


def independent_event_checks(output, witness):
    by_case={}
    entries=[]
    verified=set()
    for w in witness:
        case=w["case"]
        mode,power,family,fb,amb,rpa,scale,bypass=w["spec"]
        if case not in by_case:
            net=heat_net(family,rpa,amb,scale)
            el=Electrical(mode,power,w["timing"],fb)
            by_case[case] = net,el,{},{}
        net,el,blocks,cache=by_case[case]
        plan=w["plan"]
        signature="|".join(f"{t.tag}@{duration:g}" for t,(_,duration) in zip(plan,w["phases"]))
        k=(case,w["flow"],signature)
        if k in verified:
            continue
        verified.add(k)
        prior=min(el.op["gpu"]),min(el.op["dla"])
        p=el.base_w(*prior,bypass)
        x=np.linalg.solve(net.g-np.diag(p*el.alpha),p*(1+el.alpha*(amb-TREF)))
        lo,hi,energy,watts=np.full(6,-np.inf),np.full(6,-np.inf),0,0
        count=0
        for tile,(_,seconds) in zip(plan,w["phases"]):
            requests=audit_tasks(tile,el,bypass)
            for _ in range(int(seconds/SERVICE["tile_s"])):
                key=(tile.tag,prior)
                if key not in blocks:
                    blocks[key]=IndependentTile(tile,prior,el,net,cache)
                x,e,lower,upper,power_hi=blocks[key].step(x)
                lo,hi,energy,watts=np.maximum(lo,lower),np.maximum(hi,upper),energy+e,max(watts,power_hi)
                prior=tile.freq
                count+=requests
        first=w["result"]
        error=abs(energy-first["energy_j"])
        assert error<1e-6
        assert abs(lo[:3].max()-first["hotspot_lo_c"])<1e-7 and abs(lo[4]-first["ttp_lo_c"])<1e-7
        assert lo[:3].max()<=first["hotspot_hi_c"]+1e-8 and lo[4]<=first["ttp_hi_c"]+1e-8
        # Independent upper need not be as tight. Explicitly record indeterminate cases.
        status=("budget_upper_exceeded" if watts>40+EPS else
                "violates_temperature" if np.any(lo>LIMIT+1e-6) else
                "safe" if np.all(hi<=LIMIT-1e-6) else "unresolved")
        assert {first["verdict"],status}!={"safe","violates_temperature"}
        entries.append(dict(case=case,flow=w["flow"],plan=signature,policy=w["policy"],
                            tasks=count,independent_j=energy,energy_difference_j=error,
                            independent_hot_lo_c=lo[:3].max(),independent_hot_hi_c=hi[:3].max(),
                            independent_ttp_lo_c=lo[4],independent_ttp_hi_c=hi[4],
                            primary=first["verdict"],independent=status,independent_power_upper_w=watts))
    save(output,"independent_certificates",entries)
    print(f"{len(entries)} independent event certificates",flush=True)


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--output",type=lambda s:RESULTS.parent/s,default=RESULTS)
    print(standalone_steady_checks(parser.parse_args().output))
