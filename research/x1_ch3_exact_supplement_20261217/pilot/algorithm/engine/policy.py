"""Quota menu, full-flow selection, and nomination rules for the X1 comparison."""
from collections import Counter
from itertools import combinations, islice
from time import perf_counter
import numpy as np


def signature(mode):
    return int.from_bytes(np.packbits(mode>=8).tobytes(),"little")


def screen(paths, menus, modes, jobs, horizon, entry, replay, deadline=float("inf"), *, max_checks=1536):
    """Bound timing-only screening, retaining the original thermal order and feasible plans."""
    pool=[];seen=set();raw=0
    for score,*path in islice(paths,max_checks):
        if perf_counter()>=deadline:break
        raw+=1
        mode=np.concatenate([stage[menu[i]] for menu,stage,i in zip(menus,modes,path)])
        key=mode.tobytes()
        if key in seen:continue
        seen.add(key)
        plan,ok=replay(jobs,mode,horizon,entry)
        if ok:
            pool.append(dict(score=score,path=path,bits=signature(mode),plan=plan))
            if len(pool)==128:break
    return pool,raw


def local_three(rows):
    """rows = (one-second reference J, max device occupancy, mapping bits, recipe)."""
    by_energy=sorted(rows,key=lambda v:(v[0],v[3]))
    if len(rows)<=3:
        return [v[3] for v in by_energy]
    keep=[by_energy[0]]
    rest=by_energy[1:]
    spare=min(rest,key=lambda v:(v[1],v[0],v[3]))
    keep.append(spare)
    rest.remove(spare)
    keep.append(min(rest,key=lambda v:(-min((v[2]^k[2]).bit_count() for k in keep),v[0],v[3])))
    return [v[3] for v in keep]


def choose(pool, rule, limit):
    if rule=="energy" or len(pool)<=limit:
        return pool[:limit]
    if rule in ("cap","unique"):
        cap=2 if rule=="cap" else 1
        counts=Counter()
        picks=[];later=[]
        for candidate in pool:
            m=candidate["bits"]
            if counts[m]<cap:
                picks.append(candidate)
                counts[m]+=1
            else:
                later.append(candidate)
        return (picks+later)[:limit]
    if rule!="hybrid":
        raise ValueError(rule)
    # Preserve ten energy anchors. On the remaining positions use equally
    # weighted ranks of thermal proxy energy and nearest selected Hamming distance.
    chosen=list(range(min(10,limit)))
    rest=list(range(len(chosen),len(pool)))
    while len(chosen)<limit and rest:
        dist={i:min((pool[i]["bits"]^pool[k]["bits"]).bit_count() for k in chosen) for i in rest}
        ordered=sorted(dist.values())
        key=lambda i:(i+len(rest)-np.searchsorted(ordered,dist[i],side="right"),i)
        winner=min(rest,key=key)
        chosen.append(winner);rest.remove(winner)
    return [pool[i] for i in chosen]


def potential(j,plan,scene_ticks,segments,thermal,px):
    """Predict reclaimable activity energy under per-request deadline and scene occupancy."""
    freq,start,end=plan.T
    kinds=j[:,1];sc=j[:,0]//scene_ticks
    device=(freq>=8).astype(int)
    duration=end-start
    busy=np.bincount(2*sc+device,weights=duration,minlength=2*segments)/scene_ticks
    freedom=np.maximum(0,1-busy[2*sc+device])
    room=duration+freedom*np.maximum(0,j[:,2]-end-2)
    choices=np.arange(12)
    allowed=(choices>=8)==device[:,None]
    allowed &= px.dur[kinds]+5*(choices!=freq[:,None])<=room[:,None]+1e-9
    cost=(px.inc[kinds]+thermal[None,:]*(px.bs[kinds]-px.ib)*px.dur[kinds]/10000)
    current=cost[np.arange(len(j)),freq]
    alternatives=cost+.000375*(choices!=freq[:,None])
    return float(np.sum(current-np.where(allowed,alternatives,np.inf).min(axis=1)))


def distance(bits,n):
    pairs=[(x^y).bit_count()/n for x,y in combinations(bits,2)]
    return float(np.mean(pairs)) if pairs else 0.
