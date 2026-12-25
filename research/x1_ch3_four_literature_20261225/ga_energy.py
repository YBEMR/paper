"""Fast, case-local event propagation for the supplementary seeded GA.
Reuse the platform's exact segment matrices. Near the bound use full certification.
"""
from harness import np,px,cm,cert
from numba import njit,types
from numba.typed import Dict

@njit
def events(j,p,H,cl):
    # Delta representation of CPU activity and per-device states. Preserve a
    # boundary even when the net code change is zero.
    delta=np.zeros(H+1,np.int32)
    edge=np.zeros(H+1,np.bool_)
    edge[H]=True
    clock=cl.copy()
    for i in range(len(j)):
        f,s,e=p[i]
        u=int(f>=8)
        scale=4 if not u else 512
        a,b=j[i,3],j[i,4]
        edge[a]=edge[b]=edge[s]=edge[e]=edge[e+2]=True
        delta[a]+=1
        delta[b]-=1
        delta[e]+=2
        delta[e+2]-=2
        if clock[u]!=f:
            edge[s-5]=True
            delta[s-5]+=12*scale
            delta[s]+=(f-clock[u]-12)*scale
            clock[u]=f
        active=(2+j[i,1])*12*scale
        delta[s]+=active
        delta[e]-=active
    keys=np.empty(6*len(j)+1,np.int64)
    code=4*cl[0]+512*cl[1]+delta[0]
    start=0
    n=0
    for t in range(1,H+1):
        if edge[t]:
            keys[n]=65536*(t-start)+code
            n+=1
            start=t
            code+=delta[t]
    return keys[:n]

@njit
def lookup(keys,table):
    new=np.empty(len(keys),np.int64)
    ids=np.empty(len(keys),np.int64)
    n=0
    for i,q in enumerate(keys):
        if q not in table:
            table[q]=len(table)
            new[n]=q
            n+=1
        ids[i]=table[q]
    return ids,new[:n]

@njit
def energy(idx,mats,ini):
    a=np.zeros(10)
    a[:8]=ini
    a[8]=1.
    b=a.copy()
    peak=0.
    upper=0.
    for i in idx:
        for r in range(10):
            val=0.
            for l in range(10):val+=mats[i,r,l]*a[l]
            b[r]=val
        temp=0.
        for k in (0,1,2,3,4,6):temp=max(temp,35.+max(a[k],b[k]))
        peak=max(peak,temp)
        change=0.
        for r in range(10,18):
            val=0.
            for l in range(9):val+=mats[i,r,l]*a[l]
            change=max(change,abs(val))
        upper=max(upper,temp+change)
        a,b=b,a
    return a[9],peak,upper

class Scorer:
    def __init__(self,c,j,H,cl,pl,ini):
        self.c,self.j,self.H,self.cl,self.pl,self.ini=c,j,H,cl,pl,ini
        self.ids=Dict.empty(types.int64,types.int64)
        self.mats=np.empty((4096,18,10))
        self.filled=0
    def add(self,q):
        dt,code=divmod(q,65536)
        p=[.6+1.3*(code&1)+.85*((code>>1)&1),0.,0.,.3,.85,0.,0.,0.]
        b=[.004,0.,0.,0.,0.,0.,0.,0.]
        for u,k in [(1,2),(2,9)]:
            action,f=divmod((code>>k)&127,12)
            p[u],b[u]=px.idle[f],px.ib[f]
            if action==1:p[u]+=.75
            if action>=2:
                p[u]+=px.act[action-2,f]
                b[u]=px.bs[action-2,f]
        M,A,rhs,_=self.pl.mat(self.c['plant'],tuple(p),tuple(b),dt)
        h=dt/10000.
        scale=.5*h*np.exp(h*np.linalg.norm(A,np.inf))
        if self.filled==len(self.mats):
            self.mats=np.concatenate([self.mats,np.empty_like(self.mats)])
        slot=self.mats[self.filled]
        slot[:10]=M
        slot[10:,:8]=scale*A
        slot[10:,8]=scale*rhs
        self.filled+=1
    def score(self,u):
        p,ok=cm.replay(self.j,u.astype(np.int64),self.H,self.cl)
        assert ok
        keys=events(self.j,p,self.H,self.cl)
        idx,miss=lookup(keys,self.ids)
        for q in miss:self.add(int(q))
        J,pk,up=energy(idx,self.mats,self.ini)
        limit=self.c['limit_C']
        if up>=limit-1e-6 and pk<limit+1e-6:
            return cert(self.c,p,self.j,self.H,self.cl,self.ini)
        return dict(J=J,peak=pk,upper=up,safe=up<limit-1e-6)
