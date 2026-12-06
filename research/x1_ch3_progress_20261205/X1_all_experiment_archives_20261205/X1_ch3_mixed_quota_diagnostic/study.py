from benchmark import *
from bisect import bisect_left
from functools import lru_cache
S=json.loads((R/'study.json').read_text());width=S['scene_ticks'];N=S['terminal_cert_cap']
def choose(states,arm,w):
    ordered=sorted(states,key=lambda s:(round(s['energy'],11),s['q']))
    if arm in ('Energy4','WideRef'):return ordered[:w]
    out=[];risk='risk' if arm=='Thermal4' else 'load';keys=['energy','drain',risk];goal=min(w,len(ordered))
    while len(out)<goal:
        vals={k:sorted(round(s[k],11) for s in ordered) for k in keys}
        def key(s,k):return (round(s[k],11),round(s['energy'],11),s['q'])
        for metric in keys+['combo']:
            if len(out)>=goal or not ordered:break
            f=(lambda s:(sum(bisect_left(vals[k],round(s[k],11)) for k in keys),*key(s,'energy'))) if metric=='combo' else (lambda s:key(s,metric))
            x=min(ordered,key=f);out.append(x);ordered=[z for z in ordered if z['q']!=x['q']]
    return out
@lru_cache(None)
def prediction(m,q):
    p,b=avg(q);C,K=thermal(m);A=(-K+np.diag(b))/C[:,None];ss=np.linalg.solve(-A,p/C);M=expm(A*4);U=expm(A);return M,ss-M@ss,U,ss-U@ss

def next_state(m,q,parent,energy,drain):
    M,a,U,b=prediction(m,q);T=M@parent['T']+a;pk=max(parent['pk'],float(max(T[obs])));risk=max(pk,float(max((U@T+b)[obs])));g,d,x,y,_,_,n=q;load=max((n-x)*dur[0,g]+(n-y)*dur[1,g],x*dur[0,d]+y*dur[1,d])/10000
    return dict(q=parent['q']+(q,),energy=energy,drain=drain,T=T,pk=pk,risk=risk,load=load)

def main():
    hp,hist,details,hj,p,L=history();write('history_check.json',details)
    optimize(hj,p,2350,hp,L);retime(hj,p,2350,hp,L);compiled_pool(40,0,8,True);replay(hj,p[:,0],2350,hp);ref_fast(hj,p,2350,hp)
    menus={r:menu_build(r,True,check_ref=True)[0] for r in sorted(set(sum(S['flows'],[])))};write('menus.json',menus);print('MENUS',[(k,len(v)) for k,v in menus.items()],flush=True)
    records=[];plans={};tc=0
    for rates in S['flows']:
      js=[np.array(make_jobs(rates[:k+1],S['phase'],width)[0]) for k in range(len(rates))];Hs=[(k+1)*width+350 for k in range(len(rates))];j=js[-1];H=Hs[-1]
      idx=[0]+[int(np.searchsorted(j[:,0],(k+1)*width)) for k in range(len(rates))];modes=[{q:assignment(j[idx[k]:idx[k+1]],[q],width) for q in menus[r]} for k,r in enumerate(rates)]
      qq=tuple(menus[r][0] for r in rates);assert np.array_equal(np.concatenate([modes[k][q] for k,q in enumerate(qq)]),assignment(j,qq,width))
      for label in S['histories']:
       entry=np.array((0,8) if label=='cold' else hp);replays={}
       def get(qs,return_plan=False):
        if return_plan or qs not in replays:
            k=len(qs)-1;mode=np.concatenate([modes[i][q] for i,q in enumerate(qs)]);p,ok=replay(js[k],mode,Hs[k],entry)
            z=(float(ref_fast(js[k],p,Hs[k],entry)),int(p[:,2].max()+2)) if ok else None
            replays[qs]=z
            if return_plan:return p if ok else None
        return replays[qs]
       for m in models:
        matrices.cache_clear();ini=steady_idle(m,entry) if label=='cold' else hist[m];cache={};refined={};retimed={};rec=dict(rates=rates,history=label,model=m,requests=len(j),methods={})
        def cert(p):
            k=hashlib.sha256(p.tobytes()).hexdigest()
            if k not in cache:
                L=check(j,p,H,entry);v,tr=evaluate(m,L,ini);cache[k]=(v,tr,L,p,k)
            return cache[k]
        def refine(a):
            v,tr,L,p,k=a
            if k not in refined:refined[k]=[a,cert(optimize(j,p,H,entry,L)),cert(optimize(j,p,H,entry,L,tr))]
            return refined[k]
        def bestsafe(arr):
            safe=[a for a in arr if a[0]['safe']];return min(safe,key=lambda a:(a[0]['J'],a[4])) if safe else None
        def endpoint(arr,K=2,distinct=False):
            safe=sorted([a for a in arr if a[0]['safe']],key=lambda a:(a[0]['J'],a[4]));selected=[];seen=set()
            for a in safe:
                key=(a[3][:,0]>=8).tobytes() if distinct else a[4]
                if key in seen:continue
                selected.append(a);seen.add(key)
                if len(selected)>=K:break
            base=bestsafe(arr+[a for s in selected for a in refine(s)])
            if base is None:return None,len(selected)
            v,tr,L,p,k=base
            if k not in retimed:retimed[k]=cert(retime(j,p,H,entry,L,tr))
            return bestsafe([base,retimed[k]]),len(selected)
        def result(a,**kw):
            if a is None:return dict(safe=False,**kw)
            v,tr,L,p,k=a;plans[k]=dict(rates=rates,entry=entry,plan=p);return dict(v,id=k,ref=L[2],slack_ms=float(np.min(j[:,2]-p[:,2]-2)/10),**kw)
        def beam(arm,w):
            parents=[dict(q=(),T=ini,pk=float(max(ini[obs])))];attempts=legal=0;stage=[]
            for k,r in enumerate(rates):
                out=[]
                for par in parents:
                    for q in menus[r]:
                        qs=par['q']+(q,);attempts+=1;z=get(qs)
                        if z is None:continue
                        legal+=1;e,d=z
                        if k==len(rates)-1:out.append(dict(q=qs,energy=e))
                        else:out.append(next_state(m,q,par,e,d))
                stage.append(dict(parents=len(parents),legal=len(out)))
                if k==len(rates)-1:parents=sorted(out,key=lambda a:(round(a['energy'],11),a['q']))[:N]
                else:parents=choose(out,arm,w)
                if not parents:break
            arr=[];seen=set()
            if len(stage)==len(rates):
                for s in parents:
                    z=cert(get(s['q'],True))
                    if z[4] not in seen:arr.append(z);seen.add(z[4])
            a,n=endpoint(arr)
            return a,arr,dict(width=w,attempts=attempts,legal=legal,terminal=len(arr),seed_safe=sum(x[0]['safe'] for x in arr),refine_seeds=n,stages=stage,terminal_recipes=[s['q'] for s in parents] if len(stage)==len(rates) else [])
        for arm in S['arms']:
            w=4 if arm!='WideRef' else (len(menus[rates[0]]) if len(rates)==2 else 16)
            a,arr,log=beam(arm,w);rec['methods'][arm]=result(a,**log)
            if arm=='Thermal4':
                logs=[log]
                if a is None:
                    for w2 in (8,16,32):
                        a,arr,log=beam(arm,w2);logs.append(log)
                        if a is not None:break
                rec['methods']['AdaptiveThermal']=result(a,expansions=logs)
                a2,n2=endpoint(arr,2,True);a4,n4=endpoint(arr,4,True);rec['methods']['Map2']=result(a2,distinct_seeds=n2);rr=[x for x in (a2,a4) if x is not None];rec['methods']['Map4']=result(bestsafe(rr),distinct_seeds=n4)
        rec['unique_certificates']=len(cache);tc+=len(cache);records.append(rec);write('records.json',records);write('plans.json',plans)
        print('CASE',rates,label,m,{k:(round(v.get('J',0),5),v.get('seed_safe'),v.get('terminal')) for k,v in rec['methods'].items()},'certs',len(cache),flush=True)
    print('DONE',len(records),tc,flush=True)
if __name__=='__main__':main()
