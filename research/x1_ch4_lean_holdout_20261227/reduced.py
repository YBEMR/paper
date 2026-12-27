"""Lean Init DP with optional pruning. All clocks stay on the 0.1 ms grid."""
import numpy as np
from numba import njit
import retime as rt

# (frequency radius, sampling stride in ticks, two-sided bounds)
grid={'Control':(8,1,False),'Freq1':(1,1,False),'Freq2':(2,1,False),
      'Time2':(8,2,False),'Time5':(8,5,False),'Window':(8,1,True),
      'WinTime2':(8,2,True)}
stats=[]

@njit
def solve(kinds,ready,dead,entry,H,lo,hi,forbidden,dur,idle,act,plan,radius,stride,bounds):
    n,m=len(kinds),hi-lo
    short=np.array([np.min(dur[k,lo:hi]) for k in kinds])
    first=ready+short
    last=np.minimum(dead,H)-2
    dense=(last-first+1).sum()*m
    if bounds:
        for i in range(1,n):
            first[i]=max(first[i],first[i-1]+short[i])
        for i in range(n-2,-1,-1):
            last[i]=min(last[i],last[i+1]-short[i+1])
    # Each request has its own grid residue, keeping its original completion.
    for i in range(n):
        assert first[i]<=plan[i,2]<=last[i]
        first[i]+=(plan[i,2]-first[i])%stride
    widths=(last-first)//stride+1
    left=np.maximum(0,plan[:,0]-lo-radius)
    right=np.minimum(m,plan[:,0]-lo+radius+1)
    slots=(widths*(right-left)).sum()
    W=np.max(widths)
    assert np.min(widths)>0 and W*m<32767
    parent=np.full((n,W,m),-1,np.int16)
    prev=np.full((W,m),np.inf)
    curr=np.empty_like(prev)
    arg=np.full((W,m),-1,np.int16)
    pos=np.empty_like(arg)
    best,back=np.inf,-1
    for i in range(n):
        k=kinds[i]
        for z in range(widths[i]):
            t=first[i]+z*stride
            for a in range(left[i],right[i]):
                curr[z,a]=curr[z-1,a] if z else np.inf
                pos[z,a]=pos[z-1,a] if z else -1
                if forbidden[t]:continue
                f=lo+a
                s=t-dur[k,f]
                if s<ready[i]:continue
                fee=np.inf
                pred=-1
                if i==0:
                    if s<5*(entry!=f):continue
                    fee=idle[entry]*s/10000
                    fee+=.000375*(entry!=f)
                else:
                    # Prefix minima up to the latest retained feasible predecessor.
                    same=(s-first[i-1])//stride
                    switch=(s-5-first[i-1])//stride
                    for b in range(left[i-1],right[i-1]):
                        g=lo+b
                        j=min(widths[i-1]-1,same if g==f else switch)
                        if j<0:continue
                        v=prev[j,b]+idle[g]*s/10000
                        v+=.000375*(g!=f)
                        if v<fee:fee,pred=v,arg[j,b]
                if not np.isfinite(fee):continue
                v=fee+(idle[f]+act[k,f])*(t-s)/10000
                parent[i,z,a]=pred
                if i==n-1:
                    final=v+idle[f]*(H-t)/10000
                    if final<best:best,back=final,z*m+a
                else:
                    adj=v-idle[f]*t/10000
                    if adj<curr[z,a]:curr[z,a],pos[z,a]=adj,z*m+a
        prev,curr=curr,prev
        arg,pos=pos,arg
    assert np.isfinite(best)
    out=np.empty((n,3),np.int64)
    for i in range(n-1,-1,-1):
        assert back>=0
        z,a=back//m,back%m
        t,f=first[i]+z*stride,lo+a
        out[i,0],out[i,1],out[i,2]=f,t-dur[kinds[i],f],t
        back=parent[i,z,a]
    return out,dense,slots

def retime(j,p,H,entry,L,tr):
    q=p.copy()
    for u,(lo,hi) in enumerate(((0,8),(8,12))):
        ids=np.flatnonzero((q[:,0]>=8)==u)
        if not len(ids):continue
        ids=ids[np.argsort(q[ids,1])]
        other=q[(q[:,0]>=8)!=u,2]
        forbidden=np.zeros(H+1,np.bool_)
        for shift in (-1,0,1):forbidden[other+shift]=True
        theta=tr[0,u+1]
        base=rt.idle+rt.ib*theta
        inc=rt.act+(rt.bs-rt.ib)*theta
        q[ids],full,used=solve(j[ids,1],j[ids,4],j[ids,2],entry[u],H,lo,hi,forbidden,
                               rt.dur,base,inc,q[ids],*params)
        stats.append((u,full,used))
        rt.validate(j,q,H,entry)
    return q
