"""Reference GPU DP with periodic clock closure and an optional switch allowance."""
import numpy as np
from numba import njit

from base import R, frequency

PRE_RESERVE = 20


def ready_latest(job, who, reserve):
    completion=0
    ready=np.empty(len(job.release),dtype=np.int64)
    for i,key in enumerate(job.kind):
        completion=max(completion,int(job.release[i]))+int(R.CPU_PRE[key])
        ready[i]=completion
    gpu=(who==0)
    post=R.CPU_POST[job.kind[gpu]]
    latest=np.minimum(job.release[gpu]+R.DEADLINE-post-reserve,job.horizon-post)
    return ready[gpu],latest,R.GPU[job.kind[gpu]]


@njit(cache=True)
def closed_dp(ready,latest,duration,horizon,initial,allowance,idle,active,switch,e_switch,tick):
    n=len(ready)
    span=np.max(latest-ready)+1
    if span<=0:
        return np.empty(0,np.int64),np.inf
    pred=np.full((n,span,2,allowance+1),-1,dtype=np.int32)
    costs=np.full((span,2,allowance+1),np.inf)
    costs[0,initial,0]=0.
    origin=0
    for i in range(n):
        layer=np.full_like(costs,np.inf)
        for (delta,old,s),cost in np.ndenumerate(costs):
            if not np.isfinite(cost):
                continue
            last=origin+delta
            for f in range(2):
                change=int(old!=f)
                count=s+change
                if count>allowance:
                    continue
                start=max(int(ready[i]),last+switch*change)
                end=start+duration[i,f]
                if end>latest[i]:
                    continue
                v=cost+(idle[old]*(start-last)+(active[f]+idle[f])*duration[i,f])*tick+e_switch*change
                pos=end-ready[i]
                if v<layer[pos,f,count]:
                    layer[pos,f,count]=v
                    pred[i,pos,f,count]=delta*2+old
        origin=ready[i]
        costs=layer
    best=np.inf
    d0=s0=0
    for d in range(span):
        for s in range(allowance+1):
            value=costs[d,initial,s]+idle[initial]*(horizon-origin-d)*tick
            if value<best:
                best,d0,s0=value,d,s
    if not np.isfinite(best):
        return np.empty(0,np.int64),best
    route=np.empty(n,dtype=np.int64)
    mode=initial
    for i in range(n-1,-1,-1):
        route[i]=mode
        code=pred[i,d0,mode,s0]
        d0,prior=code//2,code%2
        s0-=int(prior!=mode)
        mode=prior
    return route,best


def run_closed(j, who, initial, cap, reserve=0):
    ready,latest,duration=ready_latest(j,who,reserve)
    return closed_dp(ready,latest,duration,j.horizon,initial,cap,R.GPU_IDLE,R.GPU_ACTIVE,
                     R.SWITCH,R.SWITCH_J,R.TICK)


def run_original(j,who,initial,reserve):
    ready,latest,duration=ready_latest(j,who,reserve)
    if np.any(latest-ready<0):
        return np.empty(0,dtype=int),np.inf
    integral=np.zeros(j.horizon+1)
    return frequency.optimize(ready,latest,duration,integral,np.zeros(2),j.horizon,initial)
