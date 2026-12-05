"""Deterministic common mapping and grouped-frequency proposal generation."""
from functools import lru_cache
import time
import numpy as np

from base import C, R, CAPS, build, demand, expand, per_second_switches, ref_j, runs, switch_count
from bounds import needed_high
from dp import PRE_RESERVE, run_closed, run_original


@lru_cache(maxsize=32)
def mapping(rate, quota):
    n=demand(rate)
    job=R.jobs([n])
    who,_=R.map_jobs(job,[n],[(0,*quota)])
    gpu_kinds=job.kind[who==0]
    return job,who,gpu_kinds


def allocations(rate,tick_budget):
    n=np.array(demand(rate))
    quotas=np.indices((n[0]+1,n[1]+1)).reshape(2,-1).T
    gpu=n-quotas
    legal=(quotas@R.DLA<=R.W)&(gpu@R.GPU[:,1]+2*R.SWITCH<=tick_budget)&(gpu.sum(axis=1)>=2)
    quotas,gpu=quotas[legal],gpu[legal]
    saving=R.GPU[:,0]-R.GPU[:,1]
    extra=C.Q[1,[1,4]]-C.Q[1,[0,3]]
    assert (extra>0).all()
    a=np.arange(n[0]+1)[None,:]
    need=(gpu@R.GPU[:,0]+2*R.SWITCH-tick_budget)[:,None]-a*saving[0]
    b=np.maximum(np.maximum(0,(need+saving[1]-1)//saving[1]),1-a)
    ok=(a<=gpu[:,0,None])&(b<=gpu[:,1,None])&(a+b<gpu.sum(axis=1)[:,None])
    cost=extra[0]*a+extra[1]*b
    cost[~ok]=np.inf
    choice=cost.argmin(axis=1)
    i=np.arange(len(quotas))
    good=np.isfinite(cost[i,choice])
    high=np.column_stack((choice,b[i,choice]))[good]
    return quotas[good],gpu[good],high


def mappings(rate,physics,seed):
    selected={}
    for allowance in (10000,9700,9450,9100):
        quotas,gpu,high=allocations(rate,allowance)
        if not len(quotas):
            continue
        n=np.array(demand(rate))
        sec=np.column_stack([gpu[:,0]-high[:,0],high[:,0],quotas[:,0],
                             gpu[:,1]-high[:,1],high[:,1],quotas[:,1]])
        powers=C.BASE+sec@C.Q.T
        score=powers.sum(axis=1)
        duty=sec@C.RESOURCE.T
        picks=[(score,3),(high.sum(axis=1)+1e-5*score,1),
               (duty.max(axis=1),1),(quotas[:,0]+1e-4*score,1),(-quotas[:,0]+1e-4*score,1)]
        for name,p in physics.items():
            if name.endswith("_B"):
                picks.append(((powers@p.dc[0][C.NODES].T).max(axis=1),1))
        for weight,keep in picks:
            for i in np.argsort(weight,kind="stable")[:keep]:
                q=tuple(map(int,quotas[i]))
                selected.setdefault(q,set()).add(int(high[i].sum()))
    # Include the DLA-efficient count strip in the same menu for all objectives.
    n=rate//2
    for a in (n,n-2,n-5):
        max_b=max(0,(R.W-a*R.DLA[0])//R.DLA[1])
        for b in (max_b,max(0,max_b-2),max(0,max_b-5)):
            v=needed_high((n-a,n-b))
            if v is not None:
                selected.setdefault((a,b),set()).add(int(v.sum()))
    if seed:
        # Re-run with a different orientation of the same groups, and nearby
        # quota proposals fixed by the seed, independent of thermal results.
        base=list(selected)[:8]
        for a,b in base:
            q=(max(0,a-seed),max(0,b-seed))
            if q[0]*R.DLA[0]+q[1]*R.DLA[1]<=R.W:
                high=needed_high((n-q[0],n-q[1]))
                if high is not None:
                    selected.setdefault(q,set()).add(int(high.sum()))
    return selected


def grouped(length,high,blocks,phase):
    if high<blocks or length-high<blocks:
        return None
    route=np.zeros(length,dtype=np.int64)
    lows=np.full(blocks,(length-high)//blocks)
    lows[:(length-high)%blocks]+=1
    ups=np.full(blocks,high//blocks)
    ups[:high%blocks]+=1
    now=0
    for a,b in zip(lows,ups):
        route[now+a:now+a+b]=1
        now+=a+b
    return np.roll(route,int(round(phase*length))%length)


def route_library(rate,physics,seed):
    keep={}
    attempted=valid=0
    diagnostics=[]
    begun=time.thread_time()
    reps=mappings(rate,physics,seed)
    for index,(quota,hints) in enumerate(reps.items()):
        job,who,kinds=mapping(rate,quota)
        ngpu=len(kinds)
        high_options=set(hints)
        minimum=needed_high(np.bincount(kinds,minlength=2))
        if minimum is not None:
            high_options.add(int(minimum.sum()))
        routes=[("fixed",np.full(ngpu,f,dtype=np.int64)) for f in (0,1)]
        for initial in (0,1):
            for reserve in (0,PRE_RESERVE):
                route,value=run_original(job,who,initial,reserve)
                if len(route):
                    routes.append(("original_dp",route))
                diagnostics.append({"rate":rate,"quota":quota,"entry":initial,"reserve_ticks":reserve,
                                    "source":"original","value_J":value if np.isfinite(value) else None,
                                    "exit":int(route[-1]) if len(route) else None})
            # Early representatives all get capped exact isolated-GPU DP.
            if index<10:
                for cap in (2,4,8):
                    route,value=run_closed(job,who,initial,cap)
                    if len(route):
                        routes.append((f"closed_dp_{cap}",route))
                    diagnostics.append({"rate":rate,"quota":quota,"entry":initial,"reserve_ticks":0,
                                        "source":f"closed_{cap}","value_J":value if np.isfinite(value) else None,
                                        "exit":int(route[-1]) if len(route) else None})
        high_options.update([int(ngpu*t) for t in (.03,.07,.14,.24,.39,.58,.77)])
        for high in sorted(high_options):
            for bump in (0,4,10):
                for blocks in (1,2,4,8):
                    for i in range(8):
                        phase=(i/8 + seed*.019)%1
                        route=grouped(ngpu,high+bump,blocks,phase)
                        if route is not None:
                            routes.append(("group",route))
        unique=set()
        for label,route in routes:
            key=tuple(runs(route))
            if key in unique:
                continue
            unique.add(key)
            attempted+=1
            plan=build(rate,(quota,),(route,),verify_all=False)
            if plan is None:
                continue
            valid+=1
            k=switch_count(route,int(route[-1]))
            keep[plan.digest]={"digest":plan.digest,"initial":plan.initial,"quota":(quota,),"routes":(key,),"switches":k,"switch_by_second":per_second_switches(plan),
                               "tag":label,"reference_J":ref_j(plan)}
    # Keep a bounded common domain indexed by mapping and disturbance patterns.
    # Retain extremes and some phase diversity, without a heat-model decision.
    ranked=sorted(keep.values(),key=lambda x:(x["reference_J"],x["digest"]))
    selected={}
    for cap in CAPS:
        eligible=[r for r in ranked if cap is None or r["switches"]<=cap]
        reps={}
        for r in eligible:
            q=r["quota"]
            j=r["tag"]
            k=r["switches"]
            key=(q,k,j) if j!="group" else (q,k,int(sum(n for f,n in r["routes"][0] if f==1)//12))
            if reps.get(key,0)<3:
                reps[key]=reps.get(key,0)+1
                selected[r["digest"]]=r
        for r in eligible[:20]:
            selected[r["digest"]]=r
    # Verify selected schedules using the frozen detailed checker as well.
    for r in selected.values():
        p=build(rate,r["quota"],[expand(g) for g in r["routes"]])
        assert p is not None and p.digest==r["digest"]
    seconds=time.thread_time()-begun
    evidence={"rate":rate,"seed":seed,"mappings":list(dict.fromkeys(
              r["quota"][0] for r in keep.values())), "proposal_mappings":list(mappings(rate,physics,seed)),
              "attempted":attempted,"timing_legal":valid,"retained":len(selected),
              "depth_s":1,"thread_cpu_s":seconds,"dp":diagnostics}
    return list(selected.values()),evidence


def supers(rate,one,seconds,seed):
    beg=time.thread_time()
    # Different legal fixed-window actions and grouped routes share the same
    # superperiod pipeline and exact switch accounting. Bound enumeration by
    # the independently registered menu of up to 4 templates per category.
    order=sorted(one,key=lambda r:(r["reference_J"],r["digest"]))
    chosen=[]
    for cap in CAPS:
        seen=set()
        for r in order:
            if cap is not None and r["switches"]>cap:
                continue
            key=(r["quota"],r["switches"])
            if key in seen:
                continue
            seen.add(key)
            chosen.append(r)
            if len(seen)>=4:
                break
    for f in (0,1):
        chosen.extend([r for r in order if r["switches"]==0 and r["initial"]==f][:4])
    chosen=list({r["digest"]:r for r in chosen}.values())
    pair=[]
    for a in chosen:
        for b in chosen:
            for cut in (1,) if seconds==2 else (1,2,3):
                pair.append([a]*cut+[b]*(seconds-cut))
            if seconds==4:
                pair.append([a,b,a,b])
    catalog={}
    for chain in pair:
        q=tuple(r["quota"][0] for r in chain)
        seq=tuple(r["routes"][0] for r in chain)
        if (q,seq) in catalog:
            continue
        routes=[expand(x) for x in seq]
        whole=build(rate,q,routes)
        if whole is None:
            continue
        transitions=switch_count(np.concatenate(routes),whole.initial)
        catalog[q,seq]={"digest":whole.digest,"initial":whole.initial,"quota":q,"routes":seq,"switches":transitions,"switch_by_second":per_second_switches(whole),
                        "tag":"super","reference_J":ref_j(whole)}
    return list(catalog.values()),{"rate":rate,"seed":seed,"depth_s":seconds,
                                   "template_count":len(chosen),"attempted":len(pair),
                                   "retained":len(catalog),"thread_cpu_s":time.thread_time()-beg}
