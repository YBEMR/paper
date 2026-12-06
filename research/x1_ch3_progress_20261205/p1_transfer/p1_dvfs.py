"""Direct P1 completion/frequency recurrence using only clocks and idle actions legal in X1."""
from transfer import np, px, x, njit

@njit
def device(kinds,ready,latest,initial,lo,hi,H,I,dur,idle,ib,act,bs):
    n=len(ready)
    low=ready+np.array([dur[k,lo:hi].min() for k in kinds])
    widths=latest-low+1
    if widths.min()<=0:return np.empty(0,np.int64)
    width=widths.max()
    count=hi-lo
    back=np.full((n,width,count),-1,np.int32)
    prev=np.full((width,count),np.inf)
    prev[0,initial-lo]=0.
    for j in range(n):
        cur=np.full_like(prev,np.inf)
        for idx in range(1 if j==0 else widths[j-1]):
            t=0 if j==0 else low[j-1]+idx
            for old in range(lo,hi):
                val=prev[idx,old-lo]
                if not np.isfinite(val):continue
                for f in range(lo,hi):
                    switch=old!=f
                    s=max(ready[j],t+5*switch)
                    e=s+dur[kinds[j],f]
                    if e>latest[j]:continue
                    cost=(val+(idle[old]*(s-t)+(idle[f]+act[kinds[j],f])*(e-s))/10000
                          +.000375*switch+ib[old]*(I[s]-I[t])+bs[kinds[j],f]*(I[e]-I[s]))
                    z=e-low[j]
                    if cost<cur[z,f-lo]:
                        cur[z,f-lo]=cost
                        back[j,z,f-lo]=idx*count+old-lo
        prev=cur
    best=np.inf
    state=-1
    for idx in range(widths[-1]):
        t=low[-1]+idx
        for f in range(lo,hi):
            cost=prev[idx,f-lo]+idle[f]*(H-t)/10000+ib[f]*(I[H]-I[t])
            if cost<best:
                best=cost
                state=idx*count+f-lo
    if state<0:return np.empty(0,np.int64)
    answer=np.empty(n,np.int64)
    for j in range(n-1,-1,-1):
        idx,off=divmod(state,count)
        answer[j]=lo+off
        state=back[j,idx,off]
    return answer

def optimize(study,plan):
    L=x.cm.ledger(study.j,plan,study.H,study.entry)
    _,tr=x.cm.evaluate(study.case["plant"],L,study.ini)
    integrals=[]
    for u in (1,2):
        temp=np.interp(np.arange(study.H+1),L[0],study.plant.beta*tr[:,u])
        integrals.append(np.r_[0.,np.cumsum((temp[1:]+temp[:-1])/20000)])
    for reserve in (0,13):
        mode=plan[:,0].copy()
        for u,(lo,hi) in enumerate(((0,8),(8,12))):
            ids=np.flatnonzero((mode>=8)==bool(u))
            if not len(ids):continue
            j=study.j[ids]
            f=device(j[:,1],j[:,4],j[:,2]-2-reserve,study.entry[u],lo,hi,study.H,
                     integrals[u],px.dur,px.idle,px.ib,px.act,px.bs)
            if not len(f):return None,reserve
            mode[ids]=f
        out,ok=x.cm.replay(study.j,mode,study.H,study.entry)
        if ok:return out,reserve
    return None,13
