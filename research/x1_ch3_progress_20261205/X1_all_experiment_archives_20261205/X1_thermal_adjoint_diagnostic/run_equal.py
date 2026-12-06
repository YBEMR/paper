"""Matched candidate-budget diagnostic; physical inputs unchanged."""
from run_adapt import *
from time import perf_counter
from statistics import median
CAPS=(10000,9800,9500,9000,8500)
RATES=(80,100,120,140,150,160)
def quota_pool(n,g,d,analytic):
    if not analytic:
        x,y=np.meshgrid(np.arange(n+1),np.arange(n+1),indexing='ij');x=x.ravel();y=y.ravel()
        G=(n-x)*dur[0,g]+(n-y)*dur[1,g];D=x*dur[0,d]+y*dur[1,d];load=np.maximum(G,D)
        E=(n-x)*inc[0,g]+(n-y)*inc[1,g]+x*inc[0,d]+y*inc[1,d]+idle[g]+idle[d]
        pool=set()
        for cap in CAPS:
            ix=np.flatnonzero(load<=cap)
            if len(ix):pool.update((int(x[k]),int(y[k])) for k in np.r_[ix[np.lexsort((load[ix],E[ix]))[:3]],ix[np.lexsort((E[ix],load[ix]))[:2]]])
        return pool
    x=np.arange(n+1,dtype=np.int64);a,b,c,e=map(int,(dur[0,g],dur[1,g],dur[0,d],dur[1,d]));pool=set()
    for cap in CAPS:
        lo=np.maximum(0,((n-x)*a+n*b-cap+b-1)//b);hi=np.minimum(n,(cap-x*c)//e);valid=lo<=hi
        X=x[valid];L=lo[valid];U=hi[valid]
        if not len(X):continue
        slope=inc[1,d]-inc[1,g];origin=L if slope>=0 else U;sign=1 if slope>=0 else -1
        y=np.clip(origin[:,None]+sign*np.arange(3)[None,:],L[:,None],U[:,None]);bal=((n-X)*a+n*b-X*c)//(b+e)
        z=np.clip(bal[:,None]+np.arange(-1,3)[None,:],L[:,None],U[:,None]);xx=np.repeat(X,7);yy=np.c_[y,z].ravel();xy=np.unique(np.c_[xx,yy],axis=0);xx,yy=xy.T
        load=np.maximum((n-xx)*a+(n-yy)*b,xx*c+yy*e);E=(n-xx)*inc[0,g]+(n-yy)*inc[1,g]+xx*inc[0,d]+yy*inc[1,d]+idle[g]+idle[d]
        ids=np.r_[np.lexsort((yy,xx,load,E))[:3],np.lexsort((yy,xx,E,load))[:2]];pool.update((int(xx[k]),int(yy[k])) for k in ids)
    return pool

def build(rate,analytic):
    j,H=make_jobs([rate],.5,10000);j=np.array(j);n=rate//2;out=[];attempts=0
    for g,d in itertools.product(range(8),range(8,12)):
        for x,y in sorted(quota_pool(n,g,d,analytic)):
            for a,b in [(0,0),(n//2,n//2),(0,n//2),(n//2,0)]:
                q=(g,d,x,y,a,b,n);attempts+=1;p,ok=replay(j,assignment(j,[q],10000),H,np.array([0,8]))
                if ok:out.append((check(j,p,H,(0,8))[2],q))
    out.sort();by=defaultdict(list)
    for e,q in out:
        if len(by[q[:2]])<3:by[q[:2]].append(q)
    return [q for a in by.values() for q in a],attempts,len(out)

def reference_select(menus):
    a,b=menus;cost={z:avg(z)[0].sum()+.3 for z in a+b}
    rows=sorted((cost[x]+cost[y],x,y) for x in a for y in b)
    return [(x,y) for _,x,y in rows[:12]]

def main():
    hp=tuple(old['pair']);hj=np.array(old['history_jobs']);p=np.zeros((len(hj),3),np.int64)
    for i,u,f,s,e,*rest in old['history_plan']:p[i]=[f,s,e]
    L=check(hj,p,2350,hp);hist={};history={}
    for m in models:
        seg=[(int(t),tuple(x[:8]),tuple(x[8:])) for t,x in zip(np.diff(L[0]),L[1])];ini=steady_idle(m,hp);ss,z=cycle_state(m,seg,old['cycles'],ini);v,tr=evaluate(m,L,ss);assert v['safe'] and np.all(ini<=ss+1e-8) and np.max(np.abs(z+35-np.array(old['initial_state_C'][m])))<1e-6;hist[m]=z;history[m]=v
    optimize(hj,p,2350,np.array(hp),L);replay(hj,p[:,0],2350,np.array(hp));checks=[];menus={};mismatch=[]
    for r in RATES:
        n=r//2;times={False:[],True:[]};pairs=list(itertools.product(range(8),range(8,12)))
        for rep in range(5):
            for mode in ([False,True] if rep%2==0 else [True,False]):
                t=perf_counter();results=[quota_pool(n,g,d,mode) for g,d in pairs];times[mode].append(perf_counter()-t)
                if not mode:ref=results
                elif rep%2==0:
                    for (g,d),a,b in zip(pairs,ref,results):
                        if a!=b:mismatch.append((r,g,d,sorted(a-b),sorted(b-a)))
        t=perf_counter();m0,a0,l0=build(r,False);tb=perf_counter()-t;t=perf_counter();m1,a1,l1=build(r,True);ta=perf_counter()-t;assert m0==m1 and a0==a1 and l0==l1,(r,a0,a1,mismatch)
        menus[r]=m1;checks.append(dict(rate=r,quota_equal=not any(v[0]==r for v in mismatch),numerical_ms=1000*median(times[False]),analytical_ms=1000*median(times[True]),build_num_s=tb,build_ana_s=ta,attempts=a1,legal=l1,menu=len(m1)));print('MENU',checks[-1],flush=True)
    assert not mismatch,mismatch
    oldr=json.loads((R/'adapt_results.json').read_text())['records'];oldmap={(tuple(r['rates']),r['history'],r['model']):r['methods'] for r in oldr}
    flows=FLOWS+[[100,150],[150,100]];records=[];plans={};width=40000
    for rates in flows:
        j,H=make_jobs(rates,.5,width);j=np.array(j);men=[menus[r] for r in rates];rq=reference_select(men)
        for label,entry0 in [('cold',(0,8)),('hot',hp)]:
            entry=np.array(entry0);pool={}
            def get(qs):
                if qs not in pool:
                    p,ok=replay(j,assignment(j,qs,width),H,entry);pool[qs]=(p,check(j,p,H,entry)) if ok else None
                return pool[qs]
            for m in models:
                ini=steady_idle(m,entry) if label=='cold' else hist[m];rec=dict(rates=rates,history=label,model=m,requests=len(j),methods={});cache={}
                for arm in ['Ref-ranked','Thermal-ranked']:
                    t0=perf_counter();qs=reference_select(men) if arm=='Ref-ranked' else predict_select(m,men,ini)[0];rank_s=perf_counter()-t0
                    legal=[];cnt=0;seen=set();cert_s=0.;refine_s=0.;replay_s=0.
                    def evaluate_one(p,L):
                        k=hashlib.sha256(p.tobytes()).hexdigest()
                        if k not in cache:
                            v,tr=evaluate(m,L,ini);cache[k]=(v,tr,L,p)
                        return k,cache[k]
                    for q in qs:
                        a=perf_counter();z=get(q);replay_s+=perf_counter()-a
                        if z is None:continue
                        p,L=z;k=hashlib.sha256(p.tobytes()).hexdigest()
                        if k in seen:continue
                        seen.add(k);a=perf_counter();k,(v,tr,L,p)=evaluate_one(p,L);cert_s+=perf_counter()-a;cnt+=1
                        if v['safe']:legal.append((v['J'],k))
                    seed=sorted(legal)[:2];out=list(legal);initial_best=min(legal)[0] if legal else None
                    for _,k in seed:
                        v,tr,L,p=cache[k]
                        for thermal_trace in (None,tr):
                            a=perf_counter();q=optimize(j,p,H,entry,L,thermal_trace);QL=check(j,q,H,entry);refine_s+=perf_counter()-a;kq=hashlib.sha256(q.tobytes()).hexdigest()
                            if kq in seen:continue
                            seen.add(kq);a=perf_counter();kq,(w,_,_,_)=evaluate_one(q,QL);cert_s+=perf_counter()-a;cnt+=1
                            if w['safe']:out.append((w['J'],kq))
                    data=dict(safe=bool(out),attempts=len(qs),safe_initial=len(legal),unique_evaluations=cnt,seed_best=initial_best,ranking_s=rank_s,replay_s=replay_s,cert_s=cert_s,refine_s=refine_s)
                    if out:
                        _,k=min(out);v,tr,L,p=cache[k];data.update(v,id=k,ref=L[2],switches=L[3],slack_ms=float(np.min(j[:,2]-p[:,2]-2)/10),cross=int(np.sum((j[:,0]<width)&(p[:,2]+2>width))));plans[k]={'rates':rates,'entry':entry,'plan':p}
                    rec['methods'][arm]=data
                a=oldmap.get((tuple(rates),label,m));rec['old']=None if a is None else {k:v.get('J') for k,v in a.items() if v['safe']};records.append(rec)
                print('CASE',rates,label,m,{k:round(v['J'],6) if v['safe'] else None for k,v in rec['methods'].items()},flush=True)
                write('results.json',dict(history=history,menu_checks=checks,records=records));write('plans.json',plans)
    print('DONE',len(records),flush=True)
if __name__=='__main__':main()
