"""Forward-only energy ranking. No certificates, readback or inter-device DP."""
import numpy as np
from numba import njit

# 0.1 ms ticks. The coarse clock is one existing frequency transition (0.5 ms).
SWITCH=5
DELTA=SWITCH
PENALTY=0.000375

@njit
def estimate_device(j,p,ids,initial,H,lo,hi,dur,idle,inc,step):
    """Min. estimated device Joules on per-job grids anchored at original finish.
    Only admission by ready time, same-device order/switching, job deadline & horizon.
    DP arrays hold prefix minima of cost through completion t minus idle_f * t.
    """
    if not len(ids):
        return idle[initial]*H/10000.,0
    width=1
    for ix in ids:
        width=max(width,(min(H,j[ix,2])-2-j[ix,4])//step+1)
    prev=np.empty((width,12),np.float64)
    curr=np.empty_like(prev)
    first0=0; count0=0; low0=0; high0=0
    total=0
    for i in range(len(ids)):
        ix=ids[i]; kind=j[ix,1]
        low=max(lo,p[ix,0]-2)
        high=min(hi,p[ix,0]+3)
        # Earliest possible completion in the local frequency set.
        fastest=dur[kind,low]
        for f in range(low+1,high):
            fastest=min(fastest,dur[kind,f])
        left=j[ix,4]+fastest
        first=left+(p[ix,2]-left)%step
        last=min(H,j[ix,2])-2
        count=(last-first)//step+1
        assert first<=p[ix,2]<=last and count<=width
        total+=count*(high-low)
        for f in range(low,high):
            duration=dur[kind,f]
            active=inc[kind,f]*duration/10000.
            best=np.inf
            for k in range(count):
                t=first+k*step
                s=t-duration
                if s>=j[ix,4]:
                    fee=np.inf
                    if i==0:
                        changed=f!=initial
                        if s>=SWITCH*changed:
                            fee=idle[initial]*s/10000.+PENALTY*changed
                    else:
                        same=min(count0-1,(s-first0)//step)
                        diff=min(count0-1,(s-first0-SWITCH)//step)
                        for g in range(low0,high0):
                            b=same if g==f else diff
                            if b>=0:
                                fee=min(fee,prev[b,g]+idle[g]*s/10000.+PENALTY*(g!=f))
                    best=min(best,fee-idle[f]*s/10000.+active)
                curr[k,f]=best
        prev,curr=curr,prev
        first0,count0,low0,high0=first,count,low,high
    best=np.inf
    for f in range(low0,high0):
        best=min(best,prev[count0-1,f]+idle[f]*H/10000.)
    assert np.isfinite(best)
    return best,total

def scores(rt,j,plans,H,entry,theta,step=DELTA):
    """This proxy never calls retime or the electrothermal evaluator."""
    val=[0.]*len(plans)
    states=0
    for u,(lo,hi) in enumerate(((0,8),(8,12))):
        idle=rt.idle+rt.ib*theta[u+1]
        inc=rt.act+(rt.bs-rt.ib)*theta[u+1]
        for k,p in enumerate(plans):
            ids=np.flatnonzero((p[:,0]>=8)==u)
            ids=ids[np.argsort(p[ids,1])]
            energy,n=estimate_device(j,p,ids,entry[u],H,lo,hi,rt.dur,idle,inc,step)
            val[k]+=energy
            states+=n
    return val,states

def choose(values):
    # Resolve numerical ties in the original QLDP order.
    return sorted(sorted(range(len(values)),key=lambda k:(round(values[k],10),k))[:2])
