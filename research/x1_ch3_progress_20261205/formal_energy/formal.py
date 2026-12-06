"""Frozen X1 Chapter 3 algorithm and registered, budget-matched comparison arms."""
import gzip
import itertools
import json
import sys
import time
from functools import lru_cache
from pathlib import Path

ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT.parent/"integrated_evaluation"))
import platform_x1 as x
import numpy as np
from evaluate import rank_pairs
from platform_x1 import px,linprog

DESIGN=json.loads((ROOT/"design.json").read_text())
OUT=ROOT/"results"
OUT.mkdir(exist_ok=True)
ORDINARY=("Zhou-based","Li-based","CAuWS-based","Niknafs-based")
ENHANCED=("CAuWS+joint","Niknafs+joint","Reference-rank","Proposed","Reference-objective")

def workload(counts,seconds,deadline,tail):
    j,H=x.jobs(counts,seconds)
    j[:,2]=j[:,0]+deadline
    return j,H-350+tail

@lru_cache(None)
def menu(count,deadline,tail,analytic,electrical,deadline_bounds=False,capacities=None,minimal=False):
    # Cache key includes the running worker's electrical profile.
    j,H=workload([count],1,deadline,tail)
    ix=x.release_index(j)
    entry=np.array([0,8])
    a,b=count
    out=[]
    for g,d in itertools.product(range(8),range(8,12)):
        legal=[]
        box=x.deadline_box(j,g,d,px.dur) if deadline_bounds else None
        if deadline_bounds and box is None:continue
        bounds=None if box is None else box[:2]
        quotas=x.quotas(count,g,d,analytic,bounds,capacities,endpoints=minimal) if capacities is not None else x.quotas(count,g,d,analytic,bounds)
        for k,l in sorted(quotas):
            for ph,ps in [(0,0),(a//2,b//2),(0,b//2),(a//2,0)]:
                q=(g,d,k,l,ph,ps,a,b)
                modes=x.assignment(j,ix,q)
                if box is not None and np.any(px.dur[j[:,1],modes]>box[2]):continue
                p,ok=x.cm.replay(j,modes,H,entry)
                if ok:legal.append((round(x.ref_fast(j,p,H,entry),10),q))
        out.extend(q for _,q in sorted(legal)[:1 if minimal else x.REG["menu_per_pair"]])
    return tuple(sorted(out))

def setup(case):
    plant,entry,ini,h=x.plant_entry(case)
    if case["history_period"] is None and case["entry_clock"]=="history_pair":
        entry=np.asarray(x.cm.old["pair"])
        ini=plant.idle(entry)
        h=dict(safe=bool(35+max(ini[px.obs])<80),entry_peak=float(35+max(ini[px.obs])),duration_s=0)
    j,H=workload(case["counts"],case["scene_s"],case["deadline_ms"]*10,case["tail_ms"]*10)
    return plant,entry,ini,h,j,H

def store_case(name,data):
    path=OUT/(name+".json.gz")
    raw=json.dumps(data,default=x.cm.serial,separators=(",",":"),allow_nan=False).encode()
    temp=path.with_suffix(".tmp")
    temp.write_bytes(gzip.compress(raw,compresslevel=6,mtime=0))
    temp.replace(path)

def solve_case(case,methods=("Proposed",),menu_builder=None,*,seed_limit=20,mapping_policy=None,recover_hot=False,search_rule=None):
    """Return the complete audit trail. Each electrical profile must run in a fresh worker."""
    setup_start=time.perf_counter()
    plant,entry,ini,h,j,H=setup(case)
    setup_time=time.perf_counter()-setup_start
    if h["entry_peak"]>case.get("limit_C",80)+1e-8:
        h=dict(h,safe=False)
    rec=dict(case=case,entry=entry,initial_rise_K=ini,history=h,physics=plant.info,jobs=j,
             jobs_hash=x.schedule_hash(j),H_ticks=H,methods={},certificates={},plans={})
    if not h["safe"]:return rec
    lower_start=time.perf_counter()
    rec["lower_J"]=relax(case,plant,entry,ini,H)
    lower_time=time.perf_counter()-lower_start
    memo={}
    def certify(p):
        nonlocal cert_time, first_safe
        tick=time.perf_counter()
        hsh=x.schedule_hash(p)
        if hsh not in memo:
            x.cm.validate(j,p,H,entry)
            L=x.cm.ledger(j,p,H,entry)
            assert abs(x.ref_fast(j,p,H,entry)-L[2])<1e-7
            v,tr=x.cm.evaluate(case["plant"],L,ini)
            if v["safe"]:assert v["J"]>=rec["lower_J"]-1e-7
            m=(p[:,0]>=8).tobytes()
            boundaries=np.arange(1,len(case["counts"]))*case["scene_s"]*10000
            cross=[int(np.sum((j[:,0]<t)&(p[:,2]+2>t))) for t in boundaries]
            cert=dict(v,reference_J=L[2],switches=L[3],mapping=x.hashlib.sha256(m).hexdigest(),
                      cross=sum(cross),cross_per_boundary=cross,
                      slack_ms=float(min(j[:,2]-p[:,2]-2)/10))
            rec["certificates"][hsh]=cert
            rec["plans"][hsh]=p
            memo[hsh]=cert
        cert_time+=time.perf_counter()-tick
        if first_safe is None and memo[hsh]["safe"]:
            first_safe=time.perf_counter()
        return hsh
    counts=list(map(tuple,case["counts"]))
    width=case["scene_s"]*10000
    sections=np.split(j,np.searchsorted(j[:,0],width*np.arange(1,len(counts))))
    coords=[x.release_index(z) for z in sections]
    costs=px.inc+plant.beta*(px.bs-px.ib)*px.dur/10000*np.repeat(ini[1:3],[8,4])
    zscores=np.exp(np.mean(np.log(px.inc/np.exp(np.mean(np.log(px.inc),axis=1))[:,None]),axis=0))
    prepared={};ranks={};rawplans={};refinements={}
    def menus(analytic):
        if analytic not in prepared:
            t=time.perf_counter()
            builder=menu if menu_builder is None else menu_builder
            ms=[builder(n,case["deadline_ms"]*10,case["tail_ms"]*10,analytic,case["plant"].split("-")[-1]) for n in counts]
            modes=[{q:x.assignment(js,ix,q) for q in choices} for choices,js,ix in zip(ms,sections,coords)]
            if len(ms)>2:
                # Equal average-power inputs and identical request modes represent
                # one path. Keep its first menu index for the frozen tie order.
                for i,choices in enumerate(ms):
                    distinct={}
                    for q in choices:
                        key=q[:2+len(counts[i])],modes[i][q].tobytes()
                        distinct.setdefault(key,q)
                    ms[i]=tuple(distinct.values())
            prepared[analytic]=(ms,modes,time.perf_counter()-t)
            if len(prepared)==2:assert prepared[True][0]==prepared[False][0]
        return prepared[analytic]
    for arm in methods:
        if arm=="Proposed-no-joint":continue
        start=time.perf_counter()
        first_safe=None;cert_time=0.;refine_time=0.;candidate_time=0.;menu_time=0.
        seen={};stages=[];stats={"attempts":0,"timing_failures":0}
        multiple=len(counts)>2
        diversify=mapping_policy is not None and arm in ("Proposed","Reference-objective")
        timed_search=multiple or diversify
        def submit(p,stage,origin):
            key=certify(p)
            if timed_search and time.perf_counter()-start>=600.:
                return key
            if key not in seen:
                seen[key]=memo[key]
                stages.append(dict(id=key,stage=stage,origin=origin))
            return key
        def best():
            safe=[k for k,a in seen.items() if a["safe"]]
            return min(safe,key=lambda k:(seen[k]["J"],k)) if safe else None
        def done():
            return len(seen)>=seed_limit+4 or time.perf_counter()-start>=600.
        construct_start=time.perf_counter()
        nomination_time=0.
        if arm in ORDINARY[:2]:
            score=np.tile(zscores,(2,1)) if arm==ORDINARY[0] else costs*np.repeat(np.diag(np.linalg.inv(plant.K))[1:3],[8,4])
            for rho in x.REG["rho_zhou" if arm==ORDINARY[0] else "rho_li"]:
                if done():break
                p,ok=x.dispatch(j,H,entry,costs if rho==0 else score,rho)
                stats["attempts"]+=1
                if not ok:stats["timing_failures"]+=1;continue
                submit(p,"EFT" if rho==0 else "dispatch",rho)
                if arm=="Li-based" and not done():submit(x.local_lft(j,p,entry,costs),"LFT",rho)
        else:
            analytic=arm in ("Proposed","Reference-objective","Reference-rank")
            tick=time.perf_counter()
            ms,modes,_=menus(analytic)
            menu_time=time.perf_counter()-tick
            tick=time.perf_counter()
            active_policy=mapping_policy
            if search_rule and arm in ("Proposed","Reference-objective"):
                from synthesis.routing import select
                active_policy,route=select(search_rule,mapping_policy,ms,modes,counts)
                stats.update(route);diversify=active_policy is not None
                timed_search=multiple or diversify
            source={"CAuWS+joint":"CAuWS-based","Niknafs+joint":"Niknafs-based",
                    "Reference-rank":"Reference","Reference-objective":"Proposed"}.get(arm,arm)
            direct=diversify and hasattr(active_policy,"map_candidates")
            limit=seed_limit if arm in ENHANCED else 24
            if direct:
                selected,meta=active_policy.map_candidates(ms,modes,j,H,entry,plant,ini,case,limit,start+600.)
                stats.update(meta)
            else:
                if source not in ranks:
                    from multirank import rank_scenes
                    rank=rank_pairs if len(ms)==2 else rank_scenes
                    ranks[source]=rank(ms,plant,ini,case["scene_s"],source)
                ranked,meta=ranks[source]
                stats.update(meta)
                paths=ranked.iter_until(start+600.) if multiple else ranked
            if diversify:
                if not direct:
                    pool,raw=active_policy.screen(paths,ms,modes,j,H,entry,x.cm.replay,start+600.)
                    selected=active_policy.choose(pool,"cap",limit)
                    stats.update(screened=len(pool),screen_attempts=raw,policy="Unique+Potential" if search_rule in ("Mixed","MixedPrefix","MixedPrefix384") else "Cap2+Potential")
                paths=[(v["score"],*v["path"]) for v in selected]
                ready={tuple(v["path"]):v["plan"] for v in selected}
            if search_rule and not diversify:
                paths=itertools.islice(paths,1536)
            candidate_time=time.perf_counter()-tick
            for _,*path in paths:
                if done() or len(seen)>=limit:break
                q=tuple(menu[i] for menu,i in zip(ms,path))
                if q not in rawplans:
                    if diversify:
                        p,ok=ready[tuple(path)],True
                    else:
                        p,ok=x.cm.replay(j,np.concatenate([stage[recipe] for stage,recipe in zip(modes,q)]),H,entry)
                    rawplans[q]=certify(p) if ok else None
                key=rawplans[q];stats["attempts"]+=1
                if timed_search and time.perf_counter()-start>=600.:break
                if key is None:stats["timing_failures"]+=1;continue
                if key not in seen:
                    seen[key]=memo[key];stages.append(dict(id=key,stage="construct",origin=q))
            construct_time=time.perf_counter()-construct_start-cert_time-menu_time-candidate_time
            stats["seed_best"]=best()
            if arm=="Proposed":
                rec["methods"]["Proposed-no-joint"]=dict(winner=best(),certs=len(seen),attempts=stats["attempts"],
                    timing_failures=stats["timing_failures"],events=list(stages),timeout=done() and len(seen)<limit)
            if arm in ENHANCED:
                nomination_start=time.perf_counter()
                used=set();picks=[]
                metric="reference_J" if arm=="Reference-rank" else "J"
                safe=[k for k in seen if seen[k]["safe"]]
                priority={k:seen[k][metric] for k in safe}
                if diversify and search_rule!="NoPotential":
                    thermal=plant.beta*np.repeat(ini[1:3],[8,4])
                    for k in safe:
                        priority[k]-=active_policy.potential(j,rec["plans"][k],width,len(ms),thermal,px)
                ordered=sorted(safe,key=lambda k:(priority[k],k))
                if recover_hot and arm=="Proposed" and not safe and seen:
                    ordered=sorted(seen,key=lambda k:(seen[k]["peak"],seen[k]["J"],k))
                    stats["hot_recovery"]=True
                nomination_time=time.perf_counter()-nomination_start
                for key in ordered:
                    if len(used)==4 or done():break
                    mapping=seen[key]["mapping"]
                    if mapping in used:continue
                    used.add(mapping);picks.append(key)
                    frozen=(key,arm!="Reference-objective")
                    if frozen not in refinements:
                        tick=time.perf_counter()
                        p=rec["plans"][key];L=x.cm.ledger(j,p,H,entry)
                        tr=None
                        if frozen[1]:
                            v,trace=x.cm.evaluate(case["plant"],L,ini)
                            assert abs(v["J"]-seen[key]["J"])<1e-7
                            tr=trace*plant.beta
                        z=x.retime(j,p,H,entry,L,tr)
                        assert np.array_equal(z[:,0]>=8,p[:,0]>=8)
                        refinements[frozen]=z
                        refine_time+=time.perf_counter()-tick
                    stats.setdefault("joint_results",[]).append(submit(refinements[frozen],"joint",key))
                stats["seeds_for_joint"]=picks
        if arm in ORDINARY[:2]:
            construct_time=time.perf_counter()-construct_start-cert_time
        elapsed=time.perf_counter()-start
        assert len(seen)<=seed_limit+4 and (timed_search or elapsed<600),("unexpected budget exhaustion",arm,elapsed)
        stats.update(first_safe_clock=first_safe,stage_s=dict(setup=setup_time,lower=lower_time,menu=menu_time,candidate=candidate_time,construct=construct_time,nomination=nomination_time,certificate=cert_time,refine=refine_time))
        rec["methods"][arm]=dict(stats,winner=best(),certs=len(seen),events=stages,timeout=elapsed>=600.)
    if "Reference-objective" in methods and "Proposed" in methods and not rec["methods"]["Proposed"].get("hot_recovery"):
        assert rec["methods"]["Reference-objective"]["seeds_for_joint"]==rec["methods"]["Proposed"]["seeds_for_joint"]
    return rec


def relax(case,plant,entry,ini,H):
    # Comparison system with minimum idle clocks and no activity is a
    # componentwise lower temperature trajectory (positive RC system).
    low=np.array([0,8])
    floor=plant.idle(low)
    assert np.min(ini-floor)>-1e-8
    p=np.array([.6,px.idle[0],px.idle[8],.3,.85,0,0,0])
    b=np.array([.004,px.ib[0],px.ib[8],0,0,0,0,0])
    M=plant.mat(case["plant"],tuple(p),tuple(b),H)[0]
    base=(M@np.r_[ini,1.,0.])[9]
    dev=np.repeat([1,2],[8,4])
    dur=px.dur/10000
    lo=np.repeat(low,[8,4])
    cost=dur*(px.act+px.idle-px.idle[lo]+plant.beta*(px.bs-px.ib[lo])*floor[dev])
    duration=case["scene_s"]
    cap=duration+case["deadline_ms"]/1000
    eq=np.repeat(np.eye(2),12,axis=1)
    A=np.array([(dur*(dev==u)).ravel() for u in [1,2]])
    bound=base
    for counts in case["counts"]:
        n=np.array(counts)*duration
        res=linprog(cost.ravel(),A_ub=A,b_ub=[cap,cap],A_eq=eq,b_eq=n,bounds=(0,None),method="highs")
        if not res.success: raise RuntimeError(res.message)
        prices=np.maximum(0,-res.ineqlin.marginals)
        reduced=(cost.ravel()+prices@A).reshape(2,12)
        bound+=n@reduced.min(axis=1)-cap*prices.sum()+sum(n)*.00056
    return float(bound-1e-7)
