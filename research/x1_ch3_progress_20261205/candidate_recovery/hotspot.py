"""Fixed-mapping timing DP with an additive peak-temperature price."""
from runtime import np,px,x
from numba import njit


@njit(cache=True)
def device_dp(kinds,ready,dead,entry,H,lo,hi,forbidden,W,I,dur,idle,act,ib,bs):
    # W and I integrate the device's priced reference and temperature-dependent power.
    n=len(kinds)
    nf=hi-lo
    first=np.empty(n,np.int64)
    width=np.empty(n,np.int64)
    for i in range(n):
        first[i]=ready[i]+np.min(dur[kinds[i],lo:hi])
        width[i]=min(dead[i]-2,H-2)-first[i]+1
        assert width[i]>0
    B=width.max()
    parent_t=np.full((n,B,nf),-1,np.int32)
    parent_f=np.full((n,B,nf),-1,np.int16)
    last=np.full((B,nf),np.inf)
    for i in range(n):
        pref=np.full((B,nf),np.inf)
        arg=np.full((B,nf),-1,np.int32)
        if i:
            for o in range(nf):
                f=o+lo
                best=np.inf
                index=-1
                for z in range(width[i-1]):
                    t=first[i-1]+z
                    cost=last[z,o]-idle[f]*W[t]-ib[f]*I[t]
                    if cost<best:
                        best=cost
                        index=z
                    pref[z,o]=best
                    arg[z,o]=index
        current=np.full((B,nf),np.inf)
        k=kinds[i]
        for z in range(width[i]):
            end=first[i]+z
            if forbidden[end]:
                continue
            for f in range(lo,hi):
                start=end-dur[k,f]
                if start<ready[i]:
                    continue
                score=np.inf
                parent=-1
                previous=-1
                for o in range(nf):
                    old=o+lo
                    sw=5*int(old!=f)
                    if start<sw:
                        continue
                    if i:
                        up=min(width[i-1]-1,start-sw-first[i-1])
                        if up<0:
                            continue
                        base=pref[up,o]
                        idx=arg[up,o]
                    else:
                        if old!=entry:
                            continue
                        base=0.
                        idx=-1
                    cost=base+idle[old]*W[start]+ib[old]*I[start]+.75*(W[start]-W[start-sw])
                    if cost<score:
                        score=cost
                        previous=o
                        parent=idx
                current[z,f-lo]=score+(idle[f]+act[k,f])*(W[end]-W[start])+bs[k,f]*(I[end]-I[start])
                parent_t[i,z,f-lo]=parent
                parent_f[i,z,f-lo]=previous
        last=current
    score=np.inf
    pick=-1
    mode=-1
    for z in range(width[-1]):
        end=first[-1]+z
        for o in range(nf):
            f=o+lo
            cost=last[z,o]+idle[f]*(W[H]-W[end])+ib[f]*(I[H]-I[end])
            if cost<score:
                score=cost
                pick=z
                mode=o
    assert np.isfinite(score)
    out=np.empty((n,2),np.int64)
    for i in range(n-1,-1,-1):
        out[i]=[mode+lo,first[i]+pick]
        p=parent_t[i,pick,mode]
        mode=parent_f[i,pick,mode]
        pick=p
    return out


def priced_plan(j,p,H,entry,L,tr,plant,price):
    tt=L[0]
    obs=np.asarray(px.obs)
    ti,ui=np.unravel_index(np.argmax(tr[:,obs]),(len(tr),len(obs)))
    peak_tick=int(tt[ti])
    node=int(obs[ui])
    # Local linearization of the frozen thermal network about the seed's mean slopes.
    slope=np.average(L[1][:,8:],axis=0,weights=np.diff(tt))*plant.beta
    root=np.sqrt(plant.C)
    eig,U=np.linalg.eigh((-plant.K+np.diag(slope))/np.outer(root,root))
    grid=np.arange(H+1)
    q=p.copy()
    for u,(lo,hi) in enumerate(((0,8),(8,12))):
        ids=np.flatnonzero((q[:,0]>=8)==bool(u))
        if not len(ids):
            continue
        ids=ids[np.argsort(q[ids,1])]
        blocked=np.zeros(H+1,np.bool_)
        other=q[(q[:,0]>=8)!=bool(u),2]
        for dx in (-1,0,1):
            blocked[other+dx]=True
        lag=(peak_tick-grid[:peak_tick+1])/10000
        response=np.exp(lag[:,None]*eig)@(U[node]*U[u+1]/(root[node]*root[u+1]))
        weight=np.ones(H+1)
        weight[:peak_tick+1]+=price*np.maximum(0.,response)
        temp=plant.beta*np.interp(grid,tt,tr[:,u+1])
        W=np.r_[0,np.cumsum((weight[1:]+weight[:-1])/20000)]
        b=weight*temp
        I=np.r_[0,np.cumsum((b[1:]+b[:-1])/20000)]
        z=device_dp(j[ids,1],j[ids,4],j[ids,2],entry[u],H,lo,hi,blocked,W,I,
                    px.dur,px.idle,px.act,px.ib,px.bs)
        q[ids,0]=z[:,0]
        q[ids,2]=z[:,1]
        q[ids,1]=z[:,1]-px.dur[j[ids,1],z[:,0]]
        x.cm.validate(j,q,H,entry)
    return q,dict(node=node,tick=peak_tick,price_J_K=price)
