"""One-pass prefix DP with fixed-order completion bounds. Times in 0.1 ms ticks.
The exact arm preserves the engine's addition order, ties and terminal scan.
Static arms substitute fixed effective powers for the trajectory integral.
"""
import numpy as np
from numba import njit
import retime as rt

@njit
def solve(kinds, ready, dead, entry, H, lo, hi, forbidden, I, dur, idle, act, ib, bs):
    n, m = len(kinds), hi - lo
    minimum = np.array([np.min(dur[k,lo:hi]) for k in kinds])
    first = ready + minimum
    last_allowed = np.minimum(dead, H) - 2
    # Relax switch times and forbidden ticks only for these bounds. Every
    # feasible prefix must be finishable by the fastest possible suffix.
    for i in range(1,n):
        first[i] = max(first[i], first[i-1]+minimum[i])
    for i in range(n-2,-1,-1):
        last_allowed[i] = min(last_allowed[i], last_allowed[i+1]-minimum[i+1])
    widths = last_allowed - first + 1
    W = np.max(widths)
    assert np.min(widths)>0 and W*m<32767
    # A back reference encodes (completion offset, frequency) in one number.
    parent = np.full((n,W,m), -1, np.int16)
    prev = np.full((W,m), np.inf)
    curr = np.empty_like(prev)
    arg = np.full((W,m), -1, np.int16)
    pos = np.empty_like(arg)
    best, last = np.inf, -1
    dynamic = len(I)>0
    for i in range(n):
        k = kinds[i]
        for z in range(widths[i]):
            t = first[i]+z
            # If completion here is forbidden, earlier valid prefixes persist.
            for a in range(m):
                curr[z,a] = curr[z-1,a] if z else np.inf
                pos[z,a] = pos[z-1,a] if z else -1
                if forbidden[t]: continue
                f = lo+a
                s = t-dur[k,f]
                if s<ready[i]: continue
                fee = np.inf
                pred = -1
                if i==0:
                    if s<5*(entry!=f):continue
                    fee = idle[entry]*s/10000
                    if dynamic: fee += ib[entry]*I[s]
                    fee += .000375*(entry!=f)
                else:
                    for b in range(m):
                        g = lo+b
                        j = min(widths[i-1]-1,s-5*(g!=f)-first[i-1])
                        if j<0:continue
                        v = prev[j,b]+idle[g]*s/10000
                        if dynamic: v += ib[g]*I[s]
                        v += .000375*(g!=f)
                        if v<fee: fee,pred = v,arg[j,b]
                if not np.isfinite(fee):continue
                v = fee+(idle[f]+act[k,f])*(t-s)/10000
                if dynamic:v += bs[k,f]*(I[t]-I[s])
                parent[i,z,a] = pred
                if i==n-1:
                    final = v+idle[f]*(H-t)/10000
                    if dynamic:final += ib[f]*(I[H]-I[t])
                    if final<best: best,last=final,z*m+a
                else:
                    adj = v-idle[f]*t/10000
                    if dynamic:adj -= ib[f]*I[t]
                    if adj<curr[z,a]: curr[z,a],pos[z,a] = adj,z*m+a
        prev,curr = curr,prev
        arg,pos = pos,arg
    assert np.isfinite(best)
    out = np.empty((n,3),np.int64)
    for i in range(n-1,-1,-1):
        assert last>=0
        z,a = last//m,last%m
        t,f = first[i]+z,lo+a
        out[i,0],out[i,1],out[i,2] = f,t-dur[kinds[i],f],t
        last = parent[i,z,a]
    return out,best

def compact(j, p, H, entry, L, tr, rule='Exact'):
    q=p.copy()
    for u,(lo,hi) in enumerate(((0,8),(8,12))):
        ids=np.flatnonzero((q[:,0]>=8)==u)
        if not len(ids):continue
        ids=ids[np.argsort(q[ids,1])]
        other=q[(q[:,0]>=8)!=u,2]
        forbidden=np.zeros(H+1,np.bool_)
        for shift in (-1,0,1): forbidden[other+shift]=True
        if rule=='Exact':
            y=np.interp(np.arange(H+1),L[0],tr[:,u+1])
            I=np.empty(H+1);I[0]=0
            I[1:]=np.cumsum(.5*(y[:-1]+y[1:])/10000)
            base,inc=rt.idle,rt.act
        else:
            if rule=='Ref':theta=0.
            elif rule=='Init':theta=tr[0,u+1]
            elif rule=='Mean':
                y=tr[:,u+1]
                theta=np.dot(np.diff(L[0]),.5*(y[:-1]+y[1:]))/H
            else:raise ValueError(rule)
            I=np.empty(0)
            base=rt.idle+rt.ib*theta
            inc=rt.act+(rt.bs-rt.ib)*theta
        q[ids],_=solve(j[ids,1],j[ids,4],j[ids,2],entry[u],H,lo,hi,forbidden,I,
                       rt.dur,base,inc,rt.ib,rt.bs)
        rt.validate(j,q,H,entry)
    return q
