"""Regenerate variant-specific menus and compare finite-domain mapping/thermal search."""
from benchmark import *
from study import choose
from joint_plant import JointPlant,set_electrical
import common as cm,profile_x1 as px
import sys,os,statistics
from functools import lru_cache
D=R; cfg=json.loads((D/'experiment.json').read_text()); variants={v['name']:v for v in json.loads((D/'variants.json').read_text())}

def dump(path,x):path.write_text(json.dumps(x,default=serial,separators=(',',':'),allow_nan=False))
def mapping(a):return (a[3][:,0]>=8).tobytes()

def run(name):
    v=variants[name];set_electrical(v);plant=JointPlant(v);cm.matrices=px.matrices=plant.mat
    out=D/'out'/name;out.mkdir(parents=True,exist_ok=True)
    hp=np.array(old['pair'],np.int64);hj=np.array(old['history_jobs']);histplan=np.zeros((len(hj),3),np.int64)
    for i,u,f,s,e,*rest in old['history_plan']:histplan[i]=[f,s,e]
    hist={}
    for label,period in cfg['histories']:
        if period is None:
            entry=plant.idle(np.array([0,8]));hist[label]=dict(safe=True,entry=entry,entry_peak=35+max(entry[obs]))
        else:
            cm.validate(hj,histplan,period,hp);hist[label]=plant.history(hj,histplan,period,6000000//period)
    dump(out/'histories.json',hist);dump(out/'physics.json',plant.info)
    print(name,'history',[(h,round(x['entry_peak'],3),x['safe']) for h,x in hist.items()],flush=True)
    rates_set=sorted(set(sum(cfg['flows'],[])));menus={};checks=[]
    for rate in rates_set:
        n=rate//2;assert all(compiled_pool(n,g,d,True)==compiled_pool(n,g,d,False) for g,d in PAIRS)
        a,attempt,legal=menu_build(rate,True,check_ref=True);menus[rate]=a;checks.append(dict(rate=rate,count=len(a),attempt=attempt,legal=legal));assert a
    dump(out/'menus.json',menus);dump(out/'menu_checks.json',checks)
    print(name,'menus',[(r,len(m)) for r,m in menus.items()],flush=True)
    width=cfg['scene_ticks'];beta=v['beta_factor'];records=[];plans={};maxT=0.
    # Resume only completed cells with both records and all candidate plan identities on disk.
    if (out/'records.json').exists() and (out/'plans.json').exists():
        records=json.loads((out/'records.json').read_text());plans=json.loads((out/'plans.json').read_text());records=[r for r in records if not r['history_safe'] or all(x['id'] in plans for x in r['candidates'])]
    completed={(tuple(r['rates']),r['history']) for r in records}
    @lru_cache(None)
    def predictor(q):
        p,b=avg(q);A=(-plant.K+np.diag(beta*b))/plant.C[:,None];ss=np.linalg.solve(-A,p/plant.C);M=expm(A*4);U=expm(A);return M,ss-M@ss,U,ss-U@ss
    def next_state(q,par,e,d):
        M,a,U,b=predictor(q);T=M@par['T']+a;pk=max(par['pk'],float(max(T[obs])));risk=max(pk,float(max((U@T+b)[obs])));g,npu,x,y,_,_,n=q;load=max((n-x)*dur[0,g]+(n-y)*dur[1,g],x*dur[0,npu]+y*dur[1,npu])/10000
        return dict(q=par['q']+(q,),energy=e,drain=d,T=T,pk=pk,risk=risk,load=load)
    for rates in cfg['flows']:
      js=[np.array(make_jobs(rates[:k+1],cfg['phase'],width)[0]) for k in range(len(rates))];Hs=[(k+1)*width+350 for k in range(len(rates))];j=js[-1];H=Hs[-1];idx=[0]+[int(np.searchsorted(j[:,0],(k+1)*width)) for k in range(len(rates))]
      modes=[{q:assignment(j[idx[k]:idx[k+1]],[q],width) for q in menus[r]} for k,r in enumerate(rates)]
      for label,period in cfg['histories']:
        if (tuple(rates),label) in completed:continue
        h=hist[label];rec=dict(variant=name,rates=rates,history=label,history_safe=h['safe'],entry_peak=h['entry_peak'],requests=len(j),methods={})
        if not h['safe']:records.append(rec);continue
        entry=np.array([0,8] if label=='cold' else hp);ini=np.array(h['entry']);replays={};cache={};refined={};retimed={};terminal={};tag={}
        def get(qs,return_plan=False):
            if return_plan or qs not in replays:
                k=len(qs)-1;mode=np.concatenate([modes[i][q] for i,q in enumerate(qs)]);p,ok=replay(js[k],mode,Hs[k],entry)
                if return_plan:return p if ok else None
                replays[qs]=(float(ref_fast(js[k],p,Hs[k],entry)),int(p[:,2].max()+2)) if ok else None
            return replays[qs]
        def cert(p):
            k=hashlib.sha256(p.tobytes()).hexdigest()
            if k not in cache:
                L=check(j,p,H,entry);vv,tr=cm.evaluate(name,L,ini);vv['hot']=bool(vv['peak']>80+1e-8);cache[k]=(vv,tr,L,p,k)
            return cache[k]
        def best(arr):
            a=[z for z in arr if z[0]['safe']];return min(a,key=lambda z:(z[0]['J'],z[4])) if a else None
        def refine(a):
            vv,tr,L,p,k=a
            if k not in refined:
                # ledger slopes unscaled; multiply frozen trace by global beta ONLY for cost. The evaluator scales physical slopes itself.
                b=cert(optimize(j,p,H,entry,L));c=cert(optimize(j,p,H,entry,L,tr*beta));assert mapping(a)==mapping(b)==mapping(c);refined[k]=[a,b,c]
            return refined[k]
        def rt(a):
            if a is None:return None
            vv,tr,L,p,k=a
            if k not in retimed:
                z=cert(retime(j,p,H,entry,L,tr*beta));assert mapping(a)==mapping(z);retimed[k]=z
            return best([a,retimed[k]])
        def distinct(arr,n):
            sel=[];seen=set()
            for a in sorted([a for a in arr if a[0]['safe']],key=lambda a:(a[0]['J'],a[4])):
                m=mapping(a)
                if m in seen:continue
                sel.append(a);seen.add(m)
                if len(sel)==n:break
            return sel
        def result(a,**kw):
            if a is None:return dict(safe=False,**kw)
            vv,tr,L,p,k=a;plans[k]=dict(rates=rates,entry=entry,plan=p);return dict(vv,id=k,ref=L[2],mapping=hashlib.sha256(mapping(a)).hexdigest(),slack_ms=float(np.min(j[:,2]-p[:,2]-2)/10),**kw)
        def beam(arm):
            parents=[dict(q=(),T=ini,pk=float(max(ini[obs])))];attempts=0;stages=[]
            for i,r in enumerate(rates):
                out=[]
                for par in parents:
                    for q in menus[r]:
                        qs=par['q']+(q,);attempts+=1;z=get(qs)
                        if z is None:continue
                        e,d=z;out.append(dict(q=qs,energy=e) if i==len(rates)-1 else next_state(q,par,e,d))
                stages.append(dict(parents=len(parents),legal=len(out)))
                parents=sorted(out,key=lambda a:(round(a['energy'],11),a['q']))[:cfg['terminal_cap']] if i==len(rates)-1 else choose(out,arm,cfg['beam'])
                if not parents:break
            arr=[];seen=set()
            if len(stages)==len(rates):
                for s in parents:
                    p=get(s['q'],True);assert p is not None;a=cert(p)
                    if a[4] not in seen:arr.append(a);seen.add(a[4])
            return arr,dict(attempts=attempts,stages=stages,terminal=len(arr),seed_safe=sum(a[0]['safe'] for a in arr),seed_hot=sum(a[0]['hot'] for a in arr),recipes=[s['q'] for s in parents] if len(stages)==len(rates) else [])
        for arm in cfg['arms']:
            arr,log=beam(arm);terminal[arm]=arr;selected=sorted([a for a in arr if a[0]['safe']],key=lambda a:(a[0]['J'],a[4]))[:2];a=rt(best(arr+[z for a in selected for z in refine(a)]));rec['methods'][arm]=result(a,**log)
        union={a[4]:a for arr in terminal.values() for a in arr};pool=list(union.values());chosen=distinct(pool,2)
        a=best(pool+[rt(best(refine(z))) for z in chosen]);rec['methods']['Select2']=result(a,seed_ids=[x[4] for x in chosen])
        # Evaluate all fixed-completion lookahead proposals, retain all safe candidates; same final retime count.
        expanded=[z for a in pool for z in refine(a)];pick=distinct(expanded,2)
        a=best(expanded+[rt(z) for z in pick]);rec['methods']['Lookahead2']=result(a,seed_ids=[x[4] for x in pick])
        # Common-domain safety/energy diagnostic before and after fixed-completion DP. Hot base recovery at same mapping.
        domain=list({a[4]:a for a in expanded}.values())
        for title,arr in [('terminal',pool),('expanded',domain)]:
            s=best(arr);u=min(arr,key=lambda z:(z[0]['J'],z[4])) if arr else None;refmin=min([a for a in arr if a[0]['safe']],key=lambda z:(z[2][2],z[4]),default=None)
            rec[title]=dict(n=len(arr),safe=sum(a[0]['safe'] for a in arr),hot=sum(a[0]['hot'] for a in arr),best_safe=result(s),min_full=result(u) if u is not None else None,reference_safe=result(refmin),unique_mappings=len(set(mapping(a) for a in arr)))
        rec['hot_recoveries']=sum(a[0]['hot'] and best(refine(a)) is not None for a in pool)
        rec['certifications']=len(cache);rec['retimings']=len(retimed);rec['fixed_refine_seeds']=len(refined)
        # Preserve every evaluated candidate including non-safe (complete legal schedule); provenance for terminal pool
        rec['candidates']=[dict(vv,id=k,ref=L[2],mapping=hashlib.sha256(mapping((vv,tr,L,p,k))).hexdigest(),terminal=k in union) for vv,tr,L,p,k in cache.values()]
        for vv,tr,L,p,k in cache.values():plans[k]=dict(rates=rates,entry=entry,plan=p)
        records.append(rec);dump(out/'records.json',records);dump(out/'plans.json',plans)
        print(name,rates,label,'methods',[(k,round(z.get('J',0),5),z['safe']) for k,z in rec['methods'].items()],'pool',rec['terminal']['safe'],rec['terminal']['n'],'expanded',rec['expanded']['safe'],rec['expanded']['n'],'recover',rec['hot_recoveries'],flush=True)
    dump(out/'records.json',records);dump(out/'plans.json',plans);print('DONE',name,len(records),flush=True)
if __name__=='__main__':run(sys.argv[1])
