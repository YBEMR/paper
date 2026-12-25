"""Reconstruct the documented scene-wise dispatch/LFT adaptation, with a fixed path per parameter."""
from numba import njit
import numpy as np,time
from common import ledger,validate
import platform_x1 as x
import certification

@njit
def schedule(j,H,entry,score,rho,dur,bounds,adjust,cost):
    free=np.zeros(2,np.int64);cl=entry.copy();post=np.zeros(H+3,np.uint8)
    p=np.zeros((len(j),3),np.int64)
    for scene in range(len(bounds)-1):
        start=bounds[scene];stop=bounds[scene+1]
        edge=j[start,0]
        prev_free=np.maximum(free,edge);prev_cl=cl.copy()
        free=prev_free.copy()
        for i in range(start,stop):
            k=j[i,1];starts=np.full(12,-1,np.int64);ends=np.full(12,10**9,np.int64);best=10**9
            for f in range(12):
                u=int(f>=8);s=max(j[i,4],free[u]+5*(cl[u]!=f));dd=dur[k,f]
                while s+dd+2<=j[i,2] and (post[s+dd] or post[s+dd+1]):s+=1
                if s+dd+2<=j[i,2]:starts[f]=s;ends[f]=s+dd;best=min(best,s+dd)
            if best==10**9:return p,i
            lim=best+rho*(j[i,2]-2-best);f=-1;v=np.inf;e=10**9
            for a in range(12):
                if starts[a]<0 or ends[a]>lim+1e-8:continue
                z=score[scene,k,a]
                if z<v-1e-12 or (abs(z-v)<=1e-12 and ends[a]<e):v=z;f=a;e=ends[a]
            u=int(f>=8);s=starts[f];p[i,0]=f;p[i,1]=s;p[i,2]=e;post[e:e+2]=1;free[u]=e;cl[u]=f
        if adjust:
            for u in range(2):
                ids=np.where((p[start:stop,0]>=8)==(u==1))[0]+start
                for ii in range(len(ids)-1,-1,-1):
                    i=ids[ii];old=p[i,0];k=j[i,1];e=p[i,2]
                    prev=prev_free[u] if ii==0 else p[ids[ii-1],2]
                    pf=prev_cl[u] if ii==0 else p[ids[ii-1],0]
                    nxt=10**9 if ii==len(ids)-1 else p[ids[ii+1],1]
                    nf=old if ii==len(ids)-1 else p[ids[ii+1],0]
                    best=old;cur=cost[scene,k,old]+.000375*(int(pf!=old)+int(nf!=old and ii<len(ids)-1))
                    for f in range(0 if u==0 else 8,old):
                        s=e-dur[k,f];val=cost[scene,k,f]+.000375*(int(pf!=f)+int(nf!=f and ii<len(ids)-1))
                        if s>=max(j[i,4],prev+5*(pf!=f)) and e+5*(f!=nf and ii<len(ids)-1)<=nxt and val<cur-1e-12:
                            best=f;cur=val
                    p[i,0]=best;p[i,1]=e-dur[k,best]
                if len(ids):cl[u]=p[ids[-1],0]
    return p,-1
def candidates(arm,c,j,H,cl,plant,ini,px):
    # In the two-scene design the first scene depends only on the common inlet.
    assert len(c['counts'])==2
    edge=c['scene_s']*10000;mid=np.searchsorted(j[:,0],edge)
    assert j[mid,0]==edge
    ns=np.array([0,mid,len(j)]);first=ns[:2]
    zscore=np.exp(np.mean(np.log(px.inc/np.exp(np.mean(np.log(px.inc),axis=1))[:,None]),axis=0))
    R=np.repeat(np.diag(np.linalg.inv(plant.K))[1:3],[8,4])
    def cost(t):
        return px.inc+plant.beta*(px.bs-px.ib)*px.dur/10000*np.repeat(t[1:3],[8,4])
    base=cost(ini)
    seen={};start=time.perf_counter()
    for rho in x.REG['rho_'+arm.lower()]:
        for adj in ([False,True] if arm=='Li' else [False]):
            if time.perf_counter()-start>=600:
                yield None,dict(why='budget');return
            def arrays(temp):
                costs=np.stack([base,cost(temp)])
                scores=(np.broadcast_to(zscore,costs.shape).copy() if arm=='Zhou' else costs*R)
                return (scores if rho else costs),costs
            scores,costs=arrays(ini)
            if arm=='Li':
                a,fail=schedule(j,H,cl,scores,float(rho),px.dur,first,adj,costs)
                if fail>=0:
                    yield None,dict(why='deadline',index=fail,rho=rho,adjust=adj);continue
                a=a[:mid]
                key=a.tobytes()
                if key not in seen:
                    t,p,en,sw=ledger(j[:mid],a,H,cl)
                    i=np.searchsorted(t,edge)
                    L=(np.r_[t[:i],edge],p[:i],en,sw)
                    _,trace=certification.evaluate(c['plant'],L,ini,c['limit_C'])
                    seen[key]=trace[-1]
                scores,costs=arrays(seen[key])
            p,fail=schedule(j,H,cl,scores,float(rho),px.dur,ns,adj,costs)
            if arm=='Li':assert np.array_equal(a,p[:mid])
            yield (p if fail<0 else None),dict(why='deadline' if fail>=0 else None,index=fail,rho=rho,adjust=adj)
