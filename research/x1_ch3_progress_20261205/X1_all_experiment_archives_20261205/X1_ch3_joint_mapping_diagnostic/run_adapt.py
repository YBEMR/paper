"""Literature-inspired X1 pilot, not reproduction. All inputs fixed from longflow archive."""
from common import *
from collections import defaultdict
from scipy.linalg import expm
WIDTH=40000
FLOWS=[[80,120],[120,80],[120,140],[140,120],[140,160],[160,140]]
ARMS=['EFT','Zhou-inspired','Li-inspired','CAuWS-inspired','Prediction-inspired','Proposed-pilot']
@njit
def dispatch(j,H,entry,score,rho):
    free=np.zeros(2,np.int64);cl=entry.copy();post=np.zeros(H+3,np.uint8);p=np.zeros((len(j),3),np.int64)
    for i in range(len(j)):
        k=j[i,1];starts=np.full(12,-1,np.int64);ends=np.full(12,10**9,np.int64);best=10**9
        for f in range(12):
            u=int(f>=8);s=max(j[i,4],free[u]+5*(cl[u]!=f));dd=dur[k,f]
            while s+dd+2<=j[i,2] and (post[s+dd] or post[s+dd+1]):s+=1
            if s+dd+2<=j[i,2]:starts[f]=s;ends[f]=s+dd;best=min(best,s+dd)
        if best==10**9:return p,False
        lim=best+rho*(j[i,2]-2-best);f=-1;v=np.inf;e=10**9
        for a in range(12):
            if starts[a]<0 or ends[a]>lim+1e-8:continue
            z=score[k,a]
            if z<v-1e-12 or (abs(z-v)<=1e-12 and ends[a]<e):v=z;f=a;e=ends[a]
        u=int(f>=8);s=starts[f];p[i,0]=f;p[i,1]=s;p[i,2]=e;post[e:e+2]=1;free[u]=e;cl[u]=f
    return p,True
@njit
def local_lft(j,p,entry,cost):
    q=p.copy()
    for u in range(2):
        ids=np.where((p[:,0]>=8)==(u==1))[0];ids=ids[np.argsort(p[ids,1])]
        for ii in range(len(ids)-1,-1,-1):
            i=ids[ii];old=q[i,0];k=j[i,1];e=q[i,2];prev=0 if ii==0 else q[ids[ii-1],2];pf=entry[u] if ii==0 else q[ids[ii-1],0]
            nxt=10**9 if ii==len(ids)-1 else q[ids[ii+1],1];nf=old if ii==len(ids)-1 else q[ids[ii+1],0]
            best=old;cur=cost[k,old]+.000375*(int(pf!=old)+int(nf!=old and ii<len(ids)-1))
            for f in range(0 if u==0 else 8,old):
                s=e-dur[k,f];val=cost[k,f]+.000375*(int(pf!=f)+int(nf!=f and ii<len(ids)-1))
                if s>=max(j[i,4],prev+5*(pf!=f)) and e+5*(f!=nf and ii<len(ids)-1)<=nxt and val<cur-1e-12:best=f;cur=val
            q[i,0]=best;q[i,1]=e-dur[k,best]
    return q

def check(j,p,H,entry):validate(j,p,H,entry);return ledger(j,p,H,entry)

def independent(rate):
    """Ordinary numerical quota enumeration; shortlist by energy/load, independent of analytical constructor."""
    j,H=make_jobs([rate],.5,10000);j=np.array(j);n=rate//2;x,y=np.meshgrid(np.arange(n+1),np.arange(n+1),indexing='ij');x=x.ravel();y=y.ravel();out=[];attempts=0
    for g,d in itertools.product(range(8),range(8,12)):
        G=(n-x)*dur[0,g]+(n-y)*dur[1,g];D=x*dur[0,d]+y*dur[1,d];load=np.maximum(G,D);energy=(n-x)*inc[0,g]+(n-y)*inc[1,g]+x*inc[0,d]+y*inc[1,d]+idle[g]+idle[d];pool=set()
        for cap in (10000,9800,9500,9000,8500):
            ix=np.flatnonzero(load<=cap)
            if len(ix):pool.update(np.r_[ix[np.lexsort((load[ix],energy[ix]))[:3]],ix[np.lexsort((energy[ix],load[ix]))[:2]]].tolist())
        for v in sorted(pool):
            for a,b in [(0,0),(n//2,n//2),(0,n//2),(n//2,0)]:
                q=(g,d,int(x[v]),int(y[v]),a,b,n);attempts+=1;p,ok=replay(j,assignment(j,[q],10000),H,np.array([0,8]));
                if ok:out.append((check(j,p,H,(0,8))[2],q))
    out.sort();by=defaultdict(list)
    for e,q in out:
        if len(by[q[:2]])<3:by[q[:2]].append(q)
    return [q for a in by.values() for q in a],attempts,len(out)

def avg(q):
    g,d,x,y,a,b,n=q;counts=np.array([[n-x,x],[n-y,y]]);p=np.array([.6+n*2*(.0003*1.3+.0002*.85),idle[g],idle[d],.3,.85,0,0,0]);b=np.array([.004,ib[g],ib[d],0,0,0,0,0]);
    for i in range(2):
        for u,f in enumerate((g,d)):
            frac=counts[i,u]*dur[i,f]/10000;p[u+1]+=frac*act[i,f];b[u+1]+=frac*(bs[i,f]-ib[f])
    return p,b

def ca_select(m,menus):
    # Multiple-choice MILP, steady mean-temperature constraint and 35C energy cost.
    q=menus[0]+menus[1];N=len(q);N0=len(menus[0]);A=np.zeros((2,N));A[0,:N0]=1;A[1,N0:]=1
    cost=np.array([4*(avg(z)[0].sum()+.3) for z in q]);upper=np.array([max(np.linalg.solve(thermal(m)[1],avg(z)[0])[obs])<=45+1e-9 for z in q],float);choices=[];status=[]
    for it in range(6):
        res=milp(cost,integrality=np.ones(N),bounds=Bounds(np.zeros(N),upper),constraints=LinearConstraint(A,[1,1]+[-np.inf]*(len(A)-2),[1,1]+[1]*(len(A)-2)),options={'time_limit':.5,'mip_rel_gap':0.0});status.append(int(res.status))
        if res.x is None:break
        ids=np.flatnonzero(res.x>.5);assert len(ids)==2;choices.append((q[ids[0]],q[ids[1]]));row=np.zeros(N);row[ids]=1;A=np.vstack([A,row])
    return choices,status

def coeff(m,z):
    p,b=avg(z);C,K=thermal(m);A=(-K+np.diag(b))/C[:,None];M=expm(A*4);v=np.linalg.solve(-A,p/C);B=np.linalg.solve(A,M-np.eye(8));row=b@B;return M,v-M@v,row,4*(p.sum()+.3+b@v)-row@v

def predict_select(m,menus,ini):
    # Perfect workload forecast, average-power temperature/energy prediction over both scenes.
    first=[(z,*coeff(m,z)) for z in menus[0]];second=[(z,*coeff(m,z)) for z in menus[1]];ranked=[]
    for z,M,a,c,e in first:
        T=M@ini+a;E=c@ini+e
        if max(T[obs])>45:continue
        for w,N,b,d,f in second:
            end=N@T+b
            if max(end[obs])<=45:ranked.append((E+d@T+f,z,w))
    ranked.sort();return [(z,w) for _,z,w in ranked[:12]],len(ranked)

def main():
    hp=tuple(old['pair']);hj=np.array(old['history_jobs']);p=np.zeros((len(hj),3),np.int64)
    for i,u,f,s,e,*rest in old['history_plan']:p[i]=[f,s,e]
    L=check(hj,p,2350,hp);hist={};history={}
    for m in models:
        seg=[(int(t),tuple(x[:8]),tuple(x[8:])) for t,x in zip(np.diff(L[0]),L[1])];ini=steady_idle(m,hp);ss,z=cycle_state(m,seg,old['cycles'],ini);v,tr=evaluate(m,L,ss);assert v['safe'] and np.all(ini<=ss+1e-8) and np.max(np.abs(z+35-np.array(old['initial_state_C'][m])))<1e-6;hist[m]=z;history[m]=v
    print('history verified',flush=True);analytic={};lib={};mlog={}
    for r in (80,120,140,160):
        analytic[r],a=menu(r);lib[r],n,l=independent(r);mlog[r]={'analytic':a,'independent_attempted':n,'independent_legal':l,'menu':len(lib[r])};print('independent',r,n,l,len(lib[r]),flush=True)
    gm=lambda v,axis:np.exp(np.mean(np.log(v),axis=axis));factor=gm(inc/gm(inc,1)[:,None],0);score_z=np.tile(factor[None,:],(2,1));records=[];plans={}
    def persist():write('adapt_results.json',{'history':history,'menus':mlog,'records':records});write('adapt_plans.json',plans)
    for rates in FLOWS:
        j,H=make_jobs(rates,.5,WIDTH);j=np.array(j);pmenus=[]
        for r in rates:
            a=[];seen=set()
            for e,q in analytic[r]:
                if q[:4] not in seen:a.append(q);seen.add(q[:4])
                if len(a)==4:break
            pmenus.append(a)
        for label,entry0 in [('cold',(0,8)),('hot',hp)]:
            entry=np.array(entry0);base_pool={}
            for qs in itertools.product(*pmenus):
                p,ok=replay(j,assignment(j,qs,WIDTH),H,entry)
                if ok:base_pool[qs]=(p,check(j,p,H,entry))
            seeds=sorted(base_pool,key=lambda q:base_pool[q][1][2])[:2]
            for m in models:
                ini=steady_idle(m,entry) if label=='cold' else hist[m];Rth=np.linalg.inv(thermal(m)[1]);cost=inc+(bs-ib[None,:])*dur/10000*np.repeat(ini[1:3],[8,4]);score_l=cost*np.repeat(np.diag(Rth)[1:3],[8,4]);rec={'rates':rates,'history':label,'model':m,'requests':len(j),'methods':{}};cache={}
                def record(arm,ps,meta=None):
                    safe=[];seen=set();ct=0
                    for p in ps:
                        k=hashlib.sha256(p.tobytes()).hexdigest()
                        if k in seen:continue
                        seen.add(k)
                        if k not in cache:
                            L=check(j,p,H,entry);v,tr=evaluate(m,L,ini);cache[k]=(v,tr,L,p);ct+=1
                        v,tr,L,p=cache[k]
                        if v['safe']:safe.append((v['J'],k))
                    q={'unique_legal':len(seen),'safe_candidates':len(safe),'new_certifications':ct,'meta':meta,'safe':bool(safe)}
                    if safe:
                        _,k=min(safe);v,tr,L,p=cache[k];q.update(v,id=k,ref=L[2],switches=L[3],slack_ms=float(np.min(j[:,2]-p[:,2]-2)/10),cross=int(np.sum((j[:,0]<WIDTH)&(p[:,2]+2>WIDTH))));plans[k]={'rates':rates,'entry':entry,'plan':p}
                    rec['methods'][arm]=q
                eft,ok=dispatch(j,H,entry,cost,0.);record('EFT',[eft] if ok else [])
                for name,score in [('Zhou-inspired',score_z),('Li-inspired',score_l)]:
                    ps=[eft] if ok else [];success=0
                    for rho in [.25,.5,.75,1.]:
                        p,legal=dispatch(j,H,entry,score,rho)
                        if legal:
                            success+=1;ps.append(p)
                            if name=='Li-inspired':ps.append(local_lft(j,p,entry,cost))
                    if name=='Li-inspired' and ok:ps.append(local_lft(j,eft,entry,cost))
                    record(name,ps,{'nonfallback_legal_dispatches':success})
                menus=[lib[r] for r in rates]
                for name in ['CAuWS-inspired','Prediction-inspired']:
                    if name=='CAuWS-inspired':qs,status=ca_select(m,menus);meta={'milp_status':status}
                    else:qs,n=predict_select(m,menus,ini);meta={'forecast_pairs':n}
                    ps=[]
                    for z in qs:
                        p,legal=replay(j,assignment(j,z,WIDTH),H,entry)
                        if legal:ps.append(p)
                    meta['attempted']=len(qs);record(name,ps,meta)
                ps=[]
                for z in seeds:
                    p,L=base_pool[z];v,tr=evaluate(m,L,ini);ps.extend([p,optimize(j,p,H,entry,L),optimize(j,p,H,entry,L,tr)])
                record('Proposed-pilot',ps,{'analytical_legal_seeds':len(base_pool),'refinement_seeds':len(seeds)})
                records.append(rec);print(rates,label,m,{k:(round(q['J'],4) if q['safe'] else None,q['safe_candidates']) for k,q in rec['methods'].items()},flush=True);persist()
    print('done',len(records),flush=True)
if __name__=='__main__':main()
