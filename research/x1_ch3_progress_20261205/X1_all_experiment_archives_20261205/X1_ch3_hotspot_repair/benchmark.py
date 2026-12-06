"""Frozen X1 candidate comparison. See registration.json before running."""
from retime import *
from fast_quota import pool as compiled_pool
from time import perf_counter
import os, platform, csv, traceback
REG=json.loads((R/'registration.json').read_text()); ARMS=REG['arms']; BUDGET=REG['wall_budget_seconds']; WIDTH=40000
FLOWS=REG['regression']+REG['new_rates']; PAIRS=list(itertools.product(range(8),range(8,12)))

@njit
def ref_fast(j,p,H,entry):
    # fixed CPU stages; each device uses previous idle power until the next execution starts.
    total=2.05*H/10000+len(j)*(.0003*1.3+.0002*.85)
    for u in range(2):
        ix=np.where((p[:,0]>=8)==bool(u))[0];ix=ix[np.argsort(p[ix,1])];last=0;f0=entry[u]
        for i in ix:
            f,s,e=p[i];k=j[i,1]
            total+=(idle[f0]*(s-last)+.75*5*(f!=f0)+(idle[f]+act[k,f])*(e-s))/10000
            last=e;f0=f
        total+=idle[f0]*(H-last)/10000
    return total

class Cutoff(Exception):pass

def menu_build(rate,analytical,guard=lambda:None,check_ref=False):
    j,H=make_jobs([rate],.5,10000);j=np.array(j);n=rate//2;out=[];attempt=legal=0
    for g,d in PAIRS:
        guard()
        for x,y in sorted(compiled_pool(n,g,d,analytical)):
            for a,b in [(0,0),(n//2,n//2),(0,n//2),(n//2,0)]:
                q=(g,d,x,y,a,b,n);attempt+=1;p,ok=replay(j,assignment(j,[q],10000),H,np.array([0,8]))
                if ok:
                    legal+=1;energy=ref_fast(j,p,H,np.array([0,8]))
                    if check_ref:
                        L=check(j,p,H,(0,8));assert abs(L[2]-energy)<1e-8,(rate,q,L[2],energy)
                    out.append((round(energy,10),q))
    out.sort();by=defaultdict(list)
    for e,q in out:
        if len(by[q[:2]])<3:by[q[:2]].append(q)
    return [q for a in by.values() for q in a],attempt,legal

def history():
    hp=np.array(old['pair']);hj=np.array(old['history_jobs']);p=np.zeros((len(hj),3),np.int64)
    for i,u,f,s,e,*rest in old['history_plan']:p[i]=[f,s,e]
    L=check(hj,p,2350,hp);hist={};details={}
    seg=[(int(t),tuple(x[:8]),tuple(x[8:])) for t,x in zip(np.diff(L[0]),L[1])]
    for m in models:
        ini=steady_idle(m,hp);ss,z=cycle_state(m,seg,old['cycles'],ini);v,_=evaluate(m,L,ss)
        assert v['safe'] and np.all(ini<=ss+1e-8) and np.max(np.abs(z+35-np.array(old['initial_state_C'][m])))<1e-6
        hist[m]=z;details[m]=dict(v,entry_peak=float(35+max(z[obs])))
    return hp,hist,details,hj,p,L

def run_case(rates,label,m,arm,hp,hist):
    # per-run numerical caches reset; same warm JIT and initial history input
    matrices.cache_clear()
    entry=np.array((0,8) if label=='cold' else hp);ini=steady_idle(m,entry) if label=='cold' else hist[m];j,H=make_jobs(rates,.5,WIDTH);j=np.array(j)
    t0=perf_counter();best=None;cache={};events=[];stats=dict(attempts=0,certs=0,legal=0,safe=0,menu_s=0.,rank_s=0.,refine_s=0.,cert_s=0.,timing_s=0.);timeout=False
    def elapsed():return perf_counter()-t0
    def guard():
        if elapsed()>=BUDGET:raise Cutoff()
    def submit(p,stage):
        nonlocal best
        guard();stats['legal']+=1;k=hashlib.sha256(p.tobytes()).hexdigest()
        if k in cache:return cache[k]
        z=perf_counter();L=check(j,p,H,entry);stats['timing_s']+=perf_counter()-z
        z=perf_counter();v,tr=evaluate(m,L,ini);stats['cert_s']+=perf_counter()-z;stats['certs']+=1
        a=(v,tr,L,p,k);cache[k]=a;stats['safe']+=int(v['safe']);sec=elapsed()
        if sec<=BUDGET and v['safe'] and (best is None or v['J']<best[0]['J']-1e-10):
            best=a;events.append(dict(sec=sec,J=v['J'],stage=stage,id=k))
        guard();return a
    def try_recipe(q):
        guard();stats['attempts']+=1;z=perf_counter();p,ok=replay(j,assignment(j,q,WIDTH),H,entry);stats['timing_s']+=perf_counter()-z
        return submit(p,'construct') if ok else None
    try:
        if arm in ('EFT','Zhou-inspired','Li-inspired'):
            Rth=np.linalg.inv(thermal(m)[1]);cost=inc+(bs-ib[None,:])*dur/10000*np.repeat(ini[1:3],[8,4]);gm=lambda v,axis:np.exp(np.mean(np.log(v),axis=axis))
            factor=gm(inc/gm(inc,1)[:,None],0);score_z=np.tile(factor[None,:],(2,1));score_l=cost*np.repeat(np.diag(Rth)[1:3],[8,4]);stats['attempts']+=1
            p,ok=dispatch(j,H,entry,cost,0.)
            if ok:submit(p,'EFT-fallback' if arm!='EFT' else 'EFT')
            if arm=='Li-inspired' and ok:
                guard();submit(local_lft(j,p,entry,cost),'LFT')
            if arm!='EFT':
                for rho in (.25,.5,.75,1.):
                    guard();stats['attempts']+=1;z,legal=dispatch(j,H,entry,score_z if arm=='Zhou-inspired' else score_l,rho)
                    if legal:
                        submit(z,'dispatch')
                        if arm=='Li-inspired':guard();submit(local_lft(j,z,entry,cost),'LFT')
        else:
            start=perf_counter();men=[menu_build(r,arm in ('Proposed','Ref-retime-control'),guard)[0] for r in rates];stats['menu_s']=perf_counter()-start
            if all(men):
                if arm=='CAuWS-inspired':
                    # Same prior multiple-choice MILP and no-good cuts, but wall budget charged and checked each solve.
                    q=men[0]+men[1];N=len(q);N0=len(men[0]);A=np.zeros((2,N));A[0,:N0]=1;A[1,N0:]=1
                    cost=np.array([4*(avg(z)[0].sum()+.3) for z in q]);upper=np.array([max(np.linalg.solve(thermal(m)[1],avg(z)[0])[obs])<=45+1e-9 for z in q],float);statuses=[]
                    for it in range(6):
                        guard();start=perf_counter();res=milp(cost,integrality=np.ones(N),bounds=Bounds(np.zeros(N),upper),constraints=LinearConstraint(A,[1,1]+[-np.inf]*(len(A)-2),[1,1]+[1]*(len(A)-2)),options={'time_limit':max(.001,min(.5,BUDGET-elapsed())),'mip_rel_gap':0.});stats['rank_s']+=perf_counter()-start;statuses.append(int(res.status));guard()
                        if res.x is None:break
                        ids=np.flatnonzero(res.x>.5);assert len(ids)==2;try_recipe((q[ids[0]],q[ids[1]]));row=np.zeros(N);row[ids]=1;A=np.vstack([A,row])
                    stats['milp_status']=statuses
                else:
                    start=perf_counter();qs=predict_select(m,men,ini)[0] if arm=='Prediction-inspired' else reference_select(men);stats['rank_s']=perf_counter()-start;seeds=[]
                    for q in qs:
                        a=try_recipe(q)
                        if a is not None and a[0]['safe'] and all(a[4]!=x[4] for x in seeds):seeds.append(a)
                    if arm in ('Proposed','Enumerative-control','Ref-retime-control'):
                        for v,tr,L,p,k in sorted(seeds,key=lambda a:(a[0]['J'],a[4]))[:2]:
                            for trace in (None,tr):
                                guard();start=perf_counter();z=optimize(j,p,H,entry,L,trace);stats['refine_s']+=perf_counter()-start;submit(z,'fixed-time-DP')
                        if best is not None:
                            guard();v,tr,L,p,k=best;start=perf_counter();z=retime(j,p,H,entry,L,None if arm=='Ref-retime-control' else tr);stats['refine_s']+=perf_counter()-start;submit(z,'retime')
    except Cutoff:timeout=True
    finish=elapsed();data=dict(stats,wall_s=finish,cutoff=timeout,safe=best is not None,trace=events,arm=arm)
    if best is not None:
        v,tr,L,p,k=best;data.update(v,id=k,ref=L[2],switches=L[3],slack_ms=float(np.min(j[:,2]-p[:,2]-2)/10),cross=int(np.sum((j[:,0]<WIDTH)&(p[:,2]+2>WIDTH))),first_s=events[0]['sec']);return data,p
    return data,None

def main():
    hp,hist,details,hj,p,L=history();write('history_check.json',details)
    # Warm all compiled paths and optimizer before measuring any run.
    entry=hp;dispatch(hj,2350,entry,inc,0.5);local_lft(hj,p,entry,inc);replay(hj,p[:,0],2350,entry);ref_fast(hj,p,2350,entry)
    optimize(hj,p,2350,entry,L);retime(hj,p,2350,entry,L);compiled_pool(40,0,8,True);compiled_pool(40,0,8,False);milp(np.array([1.]),integrality=[1],bounds=Bounds([0.],[1.]))
    # Check same candidate identity and fast reference ledger for each predefined load, not part of solve time.
    pre=[]
    for r in sorted(set(sum(FLOWS,[]))):
        assert all(compiled_pool(r//2,g,d,True)==compiled_pool(r//2,g,d,False)==quota_pool(r//2,g,d,False) for g,d in PAIRS)
        a,n,l=menu_build(r,True,check_ref=True);b,n2,l2=menu_build(r,False);assert (a,n,l)==(b,n2,l2)
        pre.append(dict(rate=r,menu=len(a),attempts=n,legal=l));print('PRE',pre[-1],flush=True)
    write('preflight.json',pre);records=[];plans={}
    def persist():write('records.json',records);write('plans.json',plans)
    def one(rates,label,m,order,rep):
        rec=dict(rates=rates,history=label,model=m,split='regression' if rates in REG['regression'] else 'new-rate',repeat=rep,requests=len(make_jobs(rates,.5,WIDTH)[0]),methods={})
        for arm in order:
            d,p=run_case(rates,label,m,arm,hp,hist);rec['methods'][arm]=d
            if p is not None:plans[d['id']]=dict(rates=rates,entry=(0,8) if label=='cold' else hp,plan=p)
        records.append(rec);persist();print('CASE',rates,label,m,rep,{k:(round(v.get('J',0),4),round(v['wall_s'],3),v['cutoff']) for k,v in rec['methods'].items()},flush=True)
    c=0
    for rates in FLOWS:
        for label in ('cold','hot'):
            for m in models:
                order=ARMS[c%len(ARMS):]+ARMS[:c%len(ARMS)];one(rates,label,m,order,0);c+=1
    for i,rates in enumerate(FLOWS):
        for rep in (1,2,3):
            order=['Proposed','Enumerative-control'] if (i+rep)%2 else ['Enumerative-control','Proposed'];one(rates,'hot' if i%2 else 'cold','sym',order,rep)
    write('environment.json',dict(python=sys.version,platform=platform.platform(),numpy=np.__version__,numba=__import__('numba').__version__,scipy=__import__('scipy').__version__,budget=BUDGET,affinity=list(os.sched_getaffinity(0)),threads={k:os.environ.get(k) for k in ('OPENBLAS_NUM_THREADS','OMP_NUM_THREADS','MKL_NUM_THREADS','NUMBA_NUM_THREADS')}))
    print('DONE',len(records),flush=True)
if __name__=='__main__':main()
