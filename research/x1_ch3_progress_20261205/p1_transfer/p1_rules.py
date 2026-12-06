"""Unchanged P1 scalar rules from the original generator, sampler and retention code."""

import numpy as np

def cuts(planes,caps,xs,b):
    base=planes[:,0,None]+planes[:,1,None]*xs
    sy=planes[:,2,None]
    ratios=(caps[:,None]-base)/np.where(abs(sy)>1.e-12,sy,1.)
    low=np.maximum(0,np.max(np.where(sy< -1.e-12,ratios,-np.inf),axis=0))
    high=np.minimum(b,np.min(np.where(sy>1.e-12,ratios,np.inf),axis=0))
    constant_ok=~np.any((abs(sy)<=1.e-12)&(base>caps[:,None]+1.e-10),axis=0)
    return low,high,constant_ok

def gridpoints(xs,ys,b):
    return np.column_stack((np.broadcast_to(xs,ys.shape).ravel(),np.clip(ys,0,b).ravel())).astype(int)

def synthesize(time,planes,points,bal,cost,a,b,k,boundary_only=False):
    xs=np.arange(a+1)
    ts=np.repeat(1.3,2)
    lo,hi,ok=cuts(time,ts,xs,b)
    active=ok&(lo<=hi)
    if not np.any(active):
        return list(points)
    limits=np.r_[ts,np.repeat(80.,len(planes))]
    constraints=np.vstack((time,planes))
    low,high,_=cuts(constraints,limits,xs,b)
    # Search only integer neighbours of interval ends / balance lines.
    # Project the approximate thermal bounds back to the timing interval
    # even when the approximate thermal polygon has no integer interior.
    targets=np.clip(np.array([lo,hi,low,high,bal,(low+high)*.5]),lo,hi)
    targets=targets[:,active]
    y=np.concatenate([np.floor(targets),np.ceil(targets)],axis=0)
    pool=np.unique(gridpoints(xs[active],y,b),axis=0)
    if not len(pool):
        return list(points)
    energy=cost[0]+pool@cost[1:]
    timing=np.max(time[:,0]+pool@time[:,1:].T,axis=1)
    if len(planes) and not boundary_only:
        risk=np.max(planes[:,0]+pool@planes[:,1:].T,axis=1)
        exceed=np.maximum(0,risk-80)
    else:
        risk=timing
        exceed=np.maximum(0,timing-1.3)
    eligible=timing<=1.3+1e-9
    def order(*keys):
        # Primary key appears first in caller.
        return np.lexsort(tuple(reversed((*keys,pool[:,0],pool[:,1]))))
    picked=list(points)
    def take(indices):
        for idx in indices:
            v=tuple(map(int,pool[idx]))
            if eligible[idx] and v not in picked:
                picked.append(v)
                break
    take(order(exceed,energy))
    take(order(risk,energy))
    # Add separated boundary points by farthest-point sampling on the best
    # attainable thermal/time band; then use energy as deterministic tie break.
    while len(picked)<k:
        ds=np.min(np.sum(((pool[:,None,:]-np.array(picked)[None,:,:])/np.array([a,b]))**2,axis=2),axis=1)
        previous=len(picked)
        take(order(exceed,-ds,energy))
        if previous==len(picked):
            break
    return picked[:k]

def diverse(ordered, closed):
    from bisect import bisect_left
    metrics = ("energy","drain","risk")
    values = {k:sorted(round(float(s[k]),11) for s in ordered) for k in metrics}
    def value(s,k):
        return round(float(s[k]),11)
    def key(s,k):
        return (value(s,k),value(s,"energy"),s["config"])
    def compromise(s):
        # Equal pools make sums of dense empirical percentiles comparable.
        return (sum(bisect_left(values[k],value(s,k)) for k in metrics),*key(s,"energy"))
    chosen = [ordered[0]]
    ids = {ordered[0]["id"]}
    for fn in (lambda s:key(s,"drain"),lambda s:key(s,"risk"),compromise):
        if len(chosen)==len(ordered):
            break
        best = min((s for s in ordered if s["id"] not in ids),key=fn)
        ids.add(best["id"])
        chosen.append(best)
    return [chosen[0],*sorted(chosen[1:],key=lambda s:key(s,"risk"))] if closed else chosen
