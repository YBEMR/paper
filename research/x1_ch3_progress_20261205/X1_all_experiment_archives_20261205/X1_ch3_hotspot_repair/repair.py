"""Hotspot-targeted repair diagnostic, same frozen X1 physical contract.
Both controls have same local placement moves and number of sweeps. No claims of global optimality."""
from joint_plant import JointPlant,set_electrical,cm,px,hp
from adjoint import weighted_dp
from numba import njit
import numpy as np, json, sys, hashlib, time
from pathlib import Path
from scipy.linalg import expm
D=Path(__file__).resolve().parent
from profile_x1 import dur,idle,ib,act,bs,obs
from common import validate,ledger,evaluate,serial

@njit
def adj_peaks(ids,Ms,imp):
    n=len(ids);la=np.zeros((n+1,8));la[n]=imp[n]
    for i in range(n-1,-1,-1):la[i]=Ms[ids[i],:8,:8].T@la[i+1]+imp[i]
    return la

def integrals(plant,L,tr,H,arm,eps=.16):
    tt,P,*_=L;grid=np.arange(H+1);th=np.array([np.interp(grid,tt,tr[:,i]) for i in range(3)]).T
    if arm=='energy':w=np.ones_like(th);targets=[]
    else:
        # Select a peak of each node in each 250ms bin, then a smooth maximum near the largest.
        by={};pick=[]
        for b in np.unique(tt//2500):
            ix=np.flatnonzero(tt//2500==b)
            for u in obs:
                i=ix[np.argmax(tr[ix,u])];pick.append((i,u,float(tr[i,u])))
        mx=max(x[2] for x in pick);pick=[x for x in pick if x[2]>=mx-3*eps]
        weight=np.exp([(x[2]-mx)/eps for x in pick]);weight/=weight.sum();imp=np.zeros_like(tr)
        for (i,u,t),a in zip(pick,weight):imp[i,u]+=a
        rows,ids=np.unique(np.c_[np.diff(tt),P],axis=0,return_inverse=True);M=np.array([plant.mat('repair',tuple(x[1:9]),tuple(x[9:]),int(x[0]))[0] for x in rows]);la=adj_peaks(ids,M,imp)
        w=np.array([np.interp(grid,tt,la[:,u])/plant.C[u] for u in range(3)]).T
        # Numerical approximation only: exact replay and full heat certificate for acceptance.
        if arm=='blend':w+=.025
        targets=[dict(tick=int(tt[i]),node=int(u),T_C=t+35,weight=float(a)) for (i,u,t),a in zip(pick,weight)]
    W=np.zeros_like(w);V=np.zeros_like(w);v=w*th*plant.beta
    W[1:]=np.cumsum((w[1:]+w[:-1])*.5/10000,axis=0);V[1:]=np.cumsum((v[1:]+v[:-1])*.5/10000,axis=0)
    return W,V,targets

@njit
def inscost(k,f,s,e,prev,nextf,nstart,W,V,Wcpu):
    c=(idle[f]+act[k,f]-idle[prev])*(W[e]-W[s])+(bs[k,f]-ib[prev])*(V[e]-V[s])
    c+=(idle[f]-idle[prev])*(W[nstart]-W[e])+(ib[f]-ib[prev])*(V[nstart]-V[e])
    if prev!=f:c+=.75*(W[s]-W[s-5])
    if nextf>=0:
        c+=.75*((f!=nextf)-(prev!=nextf))*(W[nstart]-W[nstart-5])
    c+=.85*(Wcpu[e+2]-Wcpu[e]);return c

@njit
def local_sweep(j,p,H,entry,W,V,order,allow_map):
    n=len(j);q=p.copy();seq=np.full((2,n),-1,np.int64);cnt=np.zeros(2,np.int64);post=np.zeros(H+2,np.uint8)
    for i in np.argsort(q[:,1]):
        u=int(q[i,0]>=8);seq[u,cnt[u]]=i;cnt[u]+=1;e=q[i,2];post[e:e+2]=1
    moves=0;maps=0;freqs=0
    for i in order:
        k=j[i,1];oldf,s0,e0=q[i];u0=int(oldf>=8);pos=0
        while seq[u0,pos]!=i:pos+=1
        prev=entry[u0] if pos==0 else q[seq[u0,pos-1],0]
        nextf=-1 if pos+1==cnt[u0] else q[seq[u0,pos+1],0]
        ns=H if nextf<0 else q[seq[u0,pos+1],1]
        best=inscost(k,oldf,s0,e0,prev,nextf,ns,W[:,u0+1],V[:,u0+1],W[:,0]);bf=oldf;bst=s0;be=e0;bp=pos
        post[e0:e0+2]=0
        for z in range(pos,cnt[u0]-1):seq[u0,z]=seq[u0,z+1]
        cnt[u0]-=1
        for u in range(2):
            if not allow_map and u!=u0:continue
            lo=0 if u==0 else 8;hi=8 if u==0 else 12
            for g in range(cnt[u]+1):
                l=0 if g==0 else q[seq[u,g-1],2];r=H if g==cnt[u] else q[seq[u,g],1]
                if r<j[i,4]:continue
                if l>=j[i,2]-2:break
                pf=entry[u] if g==0 else q[seq[u,g-1],0];nf=-1 if g==cnt[u] else q[seq[u,g],0]
                for f in range(lo,hi):
                    dd=dur[k,f];a=max(j[i,4],l+5*(f!=pf));b=min(j[i,2]-2-dd,H-2-dd,r-dd-5*(nf>=0 and nf!=f))
                    for s in range(a,b+1):
                        e=s+dd
                        if post[e] or post[e+1]:continue
                        z=inscost(k,f,s,e,pf,nf,r,W[:,u+1],V[:,u+1],W[:,0])
                        if z<best-1e-12:best=z;bf=f;bst=s;be=e;bp=g
        u=int(bf>=8)
        for z in range(cnt[u],bp,-1):seq[u,z]=seq[u,z-1]
        seq[u,bp]=i;cnt[u]+=1;post[be:be+2]=1;q[i]=np.array([bf,bst,be]);moves+=int(bf!=oldf or bst!=s0);maps+=int(u!=u0);freqs+=int(bf!=oldf)
    return q,np.array([moves,maps,freqs])

def weighted_sweep(j,p,H,entry,W,V,order):
    q=p.copy()
    for u in order:
        lo,hi=((0,8),(8,12))[u];ids=np.flatnonzero((q[:,0]>=8)==bool(u));ids=ids[np.argsort(q[ids,1])];other=q[(q[:,0]>=8)!=bool(u),2];forbid=np.zeros(H+1,bool)
        for delta in (-1,0,1):forbid[other+delta]=True
        if not len(ids):continue
        z,c=weighted_dp(j[ids,1],j[ids,4],j[ids,2],entry[u],H,lo,hi,forbid,W[:,u+1].copy(),V[:,u+1].copy(),W[:,0].copy());q[ids,0]=z[:,0];q[ids,2]=z[:,1];q[ids,1]=z[:,1]-dur[j[ids,1],z[:,0]];validate(j,q,H,entry)
    return q

def main(name,label):
    v=next(x for x in json.load(open(D/'variants.json')) if x['name']==name);set_electrical(v);plant=JointPlant(v);cm.matrices=px.matrices=plant.mat
    raw=json.load(open(D/'parent'/(name+'.json')));rec=next(x for x in raw['records'] if x['history']==label and x['rates']==[140,160]);j,H=px.make_jobs(rec['rates'],.5,40000);j=np.array(j);ini=np.array(rec['entry']);records=[];plans={};cache={};t0=time.perf_counter()
    def submit(p,tag):
        k=hashlib.sha256(p.tobytes()).hexdigest();validate(j,p,H,hp)
        if k not in cache:
            L=ledger(j,p,H,hp);r,tr=evaluate(name,L,ini);r.update(id=k,ref=L[2],switches=L[3],slack_ms=float(np.min(j[:,2]-p[:,2]-2)/10),hotnode=int(np.array(obs)[np.argmax(tr[:,obs].max(0))]),hot_tick=int(L[0][np.argmax(tr[:,obs].max(1))]));cache[k]=(r,tr,L,p);plans[k]=p
        a=cache[k];records.append(dict(a[0],tag=tag));return a
    def rank(a):
        v=a[0];return (not v['safe'],v['J'] if v['safe'] else v['peak'],v['J'])
    seedrows=[min(rec['certificates'],key=lambda x:x['peak']),min(rec['certificates'],key=lambda x:x['J'])];seeds=[]
    for row in seedrows:
        a=submit(np.array(raw['plans'][row['id']]['plan'],np.int64),'original-seed');assert abs(a[0]['J']-row['J'])<1e-7;seeds.append(a)
    print('SEEDS',name,label,[(a[0]['J'],a[0]['peak'],a[0]['upper'],a[0]['hotnode'],a[0]['hot_tick']) for a in seeds],flush=True)
    results={};target_log=[]
    for ix,seed in enumerate(seeds):
        for arm in ['energy','peak-fixed','peak-joint']:
            cur=seed;best=seed;armres=[]
            # Same three full sweeps and same exact evaluation count per arm. For peak-fixed no migration; for energy and peak-joint same moves.
            for it in range(3):
                r,tr,L,p=cur;wtype='energy' if arm=='energy' else 'peak';W,V,targets=integrals(plant,L,tr,H,wtype);target_log.append(dict(seed=ix,arm=arm,it=it,targets=targets));order=np.arange(len(j),dtype=np.int64);order=order[::-1].copy() if it%2==0 else order
                q,changes=local_sweep(j,p,H,hp,W,V,order,arm!='peak-fixed');a=submit(q,f'{ix}/{arm}/{it}/local');
                # Both arms get the same fixed-mapping re-timing DP after local moves, relinearized at proposal.
                btr=a[1];bl=a[2];W2,V2,t2=integrals(plant,bl,btr,H,wtype);z=weighted_sweep(j,q,H,hp,W2,V2,[(0,1),(1,0)][it%2]);b=submit(z,f'{ix}/{arm}/{it}/dp');
                # Energy control follows full energy on hot intermediates, peak methods follow heat; after safety, all keep lowest safe energy.
                if arm=='energy' and not cur[0]['safe']:
                    cur=min([cur,a,b],key=lambda x:(not x[0]['safe'],x[0]['J'],x[0]['peak']))
                else:cur=min([cur,a,b],key=rank)
                best=min([best,a,b],key=rank);armres.append(dict(it=it,local=a[0],dp=b[0],accepted=cur[0]['id'],best=best[0],changes=changes.tolist()))
                print(name,ix,arm,it,changes.tolist(),[(round(x[0]['J'],4),round(x[0]['peak'],4),x[0]['safe']) for x in (a,b,best)],flush=True)
            results[f'{ix}/{arm}']=armres
    out=dict(variant=name,history=label,rates=rec['rates'],entry=ini.tolist(),seed_ids=[x[0]['id'] for x in seeds],results=results,records=records,targets=target_log,plans=plans,elapsed=time.perf_counter()-t0)
    (D/f'{name}_{label}.json').write_text(json.dumps(out,default=serial,separators=(',',':'),allow_nan=False));print('DONE',name,label,'elapsed',out['elapsed'],'unique',len(cache),flush=True)
if __name__=='__main__':main(sys.argv[1],sys.argv[2])
