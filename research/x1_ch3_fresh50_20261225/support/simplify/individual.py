"""Direct independent menus for the timed runs and for verifying the sweep."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from rule_sets import *
def menu_once(n,dl,tail,op):
    jobs,H,ix,entry=local.context(n,dl,tail);two=len(n)==2
    count=single_class_counts(jobs,px.dur) if two else None
    forced=two and count[0,8:].max()==0
    window=min(int(jobs[-1,2]),H)-2-int(jobs[0,4])
    caps=op.levels
    if not op.e:caps=(10000,)
    if caps[-1]<10000:caps=caps+(10000,)
    if op.extended and window>10000:caps=(*caps,window)
    size=len(caps)
    impl=local.scan if two else scan4
    # scan4 uses a 5-slot array; unused upper slots never receive quotas.
    arr=np.array(caps if two else caps+(10000,)*(5-size))
    result=[]
    for g,d in local.PAIRS:
        box=x.deadline_box(jobs,g,d,px.dur)
        if box is None:continue
        if op.bounds:
            lo=np.maximum(box[0],np.asarray(n)-count[:,g]);hi=np.minimum(box[1],count[:,d])
            if np.any(lo>hi):continue
        else:lo,hi=np.asarray(box[0]),np.asarray(box[1])
        A,B,key,_,_=impl(np.asarray(n),g,d,lo,hi,px.dur,px.inc,arr,max(op.e,1),op.b if two else 1)
        pool={v[2]for v in local.rows(A[-1],B[-1],key[-1])[:op.b]} if op.b else set()
        if op.e:
            top=[]
            for i in range(len(op.levels)):
                top=sorted(top+local.rows(A[i],B[i],key[i]))[:op.e]
                pool.update(v[2]for v in top)
        if not pool:continue
        pool=sorted(pool)
        if forced:cases=recommended.phased(pool,n,g,d,lo,hi,caps[-1])
        else:cases=(local.recipe(q,n,g,d,p)for q in pool for p in local.PHASES)
        legal=[]
        for conf in cases:
            mode=recommended.assignment(jobs,ix,conf)
            if np.any(px.dur[jobs[:,1],mode]>box[2]):continue
            plan,ok=cm.replay(jobs,mode,H,entry)
            if ok:
                if op.keep:legal.append((round(x.ref_fast(jobs,plan,H,entry),10),conf,mode.tobytes()))
                else:result.append(conf)
        if op.keep:result.extend(local.retain(legal,op.unique,op.keep))
    return tuple(sorted(result))
@lru_cache(None)
def factory(k,a):
    op=rules[mapname(k,a)].active(k)
    @lru_cache(None)
    def f(n,dl,tail,analytic,electrical):return menu_once(n,dl,tail,op)
    return f
def direct_run(c,a,eng):
    k=len(c['counts'][0]);q=mapname(k,a)
    local.modes=recommended.assignment
    st.menu=tunedfn('Global')if rules[q].active(k)==Rule().active(k) else factory(k,a)
    return eng(c,'R8x4',True)
def compare_saved(t,a,v,skipmenu=False):
    k=len(allw[t]['counts'][0]);u=mapname(k,a)
    if t in prev or t in thermal:
        path=P/('out' if u in mainarms else 'follow')/(t+'.gz')
        if path.exists():
            b=rd(path)[u]
            dr.compare(v,b);assert v.get('energies')==b.get('energies')
            if not skipmenu:assert v.get('menu')==b.get('menu')
            return True
    return False
if __name__=='__main__':
    k=int(sys.argv[1]);init(k)
    opts=mainarms+list(extra_rules)
    rows=[]
    src=json.load(open(P/'inputs_s.json'))
    pool=sorted({(tuple(n),c['deadline_ms']*10,c['tail_ms']*10)for rr in src.values()for c in (rr['c'],)for n in c['counts']if len(n)==k and ('main'in rr['groups'] or 'edge'in rr['groups']or 'hot'in rr['groups'])})
    for i,(n,dl,tail) in enumerate(pool):
        m,d=allmenus(n,dl,tail,opts,True)
        for a in opts:
            check=i%12==0 or a in ('Drop98','U2','U24','Tri','Small','T90')
            if check:assert m[a]==menu_once(n,dl,tail,rules[a].active(k)),(a,n,dl)
            rows.append(dict(n=n,D=dl/10,tail=tail/10,arm=a,check=int(check),**dict(zip(('quotas','configs','legal','kept','distinct'),d[a]))))
        if i%10==0:print(k,i,len(pool),flush=True)
    savecsv(P/'tables'/f'templates{k}.csv',rows)
