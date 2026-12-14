from profile_x1 import *
from numba import njit
from pathlib import Path
import json,hashlib,sys
R=Path(__file__).resolve().parent
old=json.loads((R/'prior_history.json').read_text())
models=['sym','gpu','dla']
@njit
def replay(j,mode,H,entry):
    free=np.zeros(2,np.int64);cl=entry.copy();post=np.zeros(H+3,np.uint8);p=np.zeros((len(j),3),np.int64)
    for i in range(len(j)):
        f=mode[i];u=int(f>=8);k=j[i,1];s=max(j[i,4],free[u]+5*(cl[u]!=f));dd=dur[k,f]
        while s+dd+2<=j[i,2] and (post[s+dd] or post[s+dd+1]):s+=1
        if s+dd+2>j[i,2]:return p,False
        e=s+dd;p[i,0]=f;p[i,1]=s;p[i,2]=e;post[e:e+2]=1;free[u]=e;cl[u]=f
    return p,True

def validate(j,p,H,entry):
    assert len(j)==len(p) and np.all(p[:,1]>=j[:,4]) and np.all(p[:,2]==p[:,1]+dur[j[:,1],p[:,0]]) and np.all(p[:,2]+2<=j[:,2]) and p[:,2].max()+2<=H
    assert np.min(np.diff(np.sort(p[:,2])))>=2
    for u in range(2):
        ids=np.where((p[:,0]>=8)==bool(u))[0];ids=ids[np.argsort(p[ids,1])];e=0;f=entry[u]
        for i in ids:
            k,s,t=p[i];assert s>=e+5*(k!=f);f=k;e=t

def ledger(j,p,H,entry):
    rows=[]
    def ev(t,u,a,b=0.):rows.append((int(t),u,a,b))
    def pulse(s,e,u,a,b=0.):ev(s,u,a,b);ev(e,u,-a,-b)
    for i,(r,k,d,s,e) in enumerate(j):
        f,a,z=p[i];u=1+int(f>=8);pulse(s,e,0,1.3);pulse(a,z,u,act[k,f],bs[k,f]-ib[f]);pulse(z,z+2,0,.85)
    sw=0
    for u in range(2):
        ids=np.where((p[:,0]>=8)==bool(u))[0];ids=ids[np.argsort(p[ids,1])];prev=entry[u]
        for i in ids:
            f,s,e=p[i]
            if f!=prev:pulse(s-5,s,u+1,.75);ev(s,u+1,idle[f]-idle[prev],ib[f]-ib[prev]);sw+=1;prev=f
    ev(0,0,0.);ev(H,0,0.);a=np.array(rows);tt,idx=np.unique(a[:,0].astype(int),return_inverse=True);D=np.zeros((len(tt),16));u=a[:,1].astype(int);np.add.at(D,(idx,u),a[:,2]);np.add.at(D,(idx,u+8),a[:,3]);P=np.round(np.cumsum(D,axis=0)[:-1]+np.r_[[.6,idle[entry[0]],idle[entry[1]],.3,.85,0,0,0],[.004,ib[entry[0]],ib[entry[1]],0,0,0,0,0]],12);dt=np.diff(tt);assert dt.sum()==H and P.min()>=-1e-9
    return tt,P,float(np.dot(dt,P[:,:8].sum(axis=1)+.3)/10000),sw
def serial(x):
    if isinstance(x,np.generic):return x.item()
    if isinstance(x,np.ndarray):return x.tolist()
    raise TypeError(type(x))

limit=80.
def evaluate(model,ledger,initial):
    from certification import evaluate as certify
    return certify(model,ledger,initial,limit)
