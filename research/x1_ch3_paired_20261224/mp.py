"""Run the pinned standalone components; intercept the candidate records before e.records drops them."""
import sys,os,json,gzip,time,hashlib,collections
from pathlib import Path
from functools import lru_cache
X=Path(os.environ['X'])
R=Path(__file__).resolve().parent
P=R.parent/'results'
sys.path.insert(0,str(X/'localstudy/src'))
import standalone as st
from standalone import x,np,e,local,routing,formal
import additive
from capacity import witness
from failure_certificate import explain
from review import calendar
assert st.np.__version__=='1.26.4'
CASES=json.loads((R/'cases.json').read_bytes())
PANELS=json.loads((R/'panels.json').read_bytes())
abl={t for g,v,i,t in PANELS if g=='E4'}
for sub in ('MP','S','Narrow','Scale'):(P/sub).mkdir(exist_ok=True,parents=True)
def path(arm,t):return P/arm/(t+'.gz')
def store(arm,t,z):
    p=path(arm,t)
    tmp=p.with_suffix('.part')
    tmp.write_bytes(gzip.compress(json.dumps(z,allow_nan=False,default=x.cm.serial,separators=(',',':')).encode(),mtime=0))
    tmp.replace(p)
    print(t,arm,z['status'],(z.get('certificate') or {}).get('J'),round(z['wall'],3),flush=True)
class Sequential(st.TablePolicy):
    """Take the cheapest prefix-feasible recipe for each scene, with no revision."""
    def map_candidates(self,menus,modes,j,H,entry,plant,ini,case,limit,deadline):
        m=np.empty(0,dtype=np.int64);qpath=[];score=0.;checks=0
        for choices,stage in zip(menus,modes):
            ok=False
            bycost=sorted((round(additive.unit_score('G',q,stage[q],case,plant,ini),10),i) for i,q in enumerate(choices))
            for cost,i in bycost:
                if checks>=384:break
                checks+=1
                new=np.concatenate([m,stage[choices[i]]])
                plan,ok=x.cm.replay(j[:len(new)],new,H,entry)
                if ok:
                    score+=cost;m=new;qpath.append(i)
                    break
            if not bycost or not ok: return [],dict(screened=0,screen_attempts=checks)
        if len(qpath)!=len(menus):return [],dict(screened=0,screen_attempts=checks)
        self.config={id(plan):tuple(m[i] for m,i in zip(menus,qpath))}
        self.tab=None
        return [dict(path=tuple(qpath),score=score,plan=plan)],dict(screened=1,screen_attempts=checks)
@lru_cache(None)
def narrow(count,dl,tail,analytic,electrical):
    ctx=local.context(count,dl,tail);K=len(count)
    re,rl=(3,2) if K==2 else (1,1)
    out=[]
    for g,d in local.PAIRS:
        box=x.deadline_box(ctx[0],g,d,x.px.dur)
        if box is None:continue
        pool=local.selected(local.buckets(count,g,d,*box[:2],re,rl),re,rl,[max(local.CAPS)])
        cand=(local.recipe(q,count,g,d,p) for q in pool for p in local.PHASES)
        valid=[v for v in (local.replay(c,ctx,box[2]) for c in cand) if v is not None]
        out.extend(local.retain(valid,K==4,3))
    return tuple(sorted(out))
def classify(c,j):
    return witness(c,x.px.dur) or explain(j,x.px.dur)
def record(r,arm,elapsed):
    t=r['case']['id'];s=r['methods'].get('Proposed',{})
    win=s.get('winner');initial=s.get('seed_best');joint=s.get('joint_results',[])
    cert=r['certificates'];plans=r['plans']
    assert len(cert)<=24 and s.get('screen_attempts',0)<=384 and len(joint)<=4
    status='safe' if win else 'no_safe_schedule_found'
    proof={}
    if not r['history']['safe']:status='invalid_history'
    elif not win:
        proof=classify(r['case'],r['jobs'])
        if 'scene' in proof or proof.get('status')=='proven_infeasible':status='proven_infeasible'
    first=min([k for k in [initial,*joint[:1]] if k and cert[k]['safe']],key=lambda q:(cert[q]['J'],q),default=None)
    assert win==min([k for k in cert if cert[k]['safe']],key=lambda q:(cert[q]['J'],q),default=None) or s.get('timeout')
    row=dict(tag=t,arm=arm,status=status,jobs_hash=r['jobs_hash'],winner=win,certificate=cert.get(win),plan=plans.get(win),history=r['history'],initial=r['initial_rise_K'],entry=r['entry'],
        wall=elapsed,proof=proof,search=s,certs=cert)
    if t in abl and arm in ('S','MP'):
        row['counterfactuals']={a:dict(winner=w,certificate=cert.get(w),plan=plans.get(w)) for a,w in [('before',initial),('first',first)]}
    return row
def wrapped(c,methods,builder,**opts):
    t=c['id']
    if MODE=='scale':st.menu.cache_clear()
    def apply(arm):
        routing.select=st.select
        if arm=='S':
            def seq(*args):
                p,meta=st.select(*args)
                return Sequential(),dict(meta,route='Sequential')
            routing.select=seq
        t0=time.perf_counter()
        try:
            if arm=='Narrow':
                r=st.original(c,methods,narrow,**dict(opts,assign=local.modes))
            else:r=st.solve(c,methods,builder,**opts)
        except RuntimeError as err:
            if 'infeasible' not in str(err).lower():raise
            pr=witness(c,x.px.dur)
            if not pr:raise
            plant,cl,ini,h,j,H=opts.get('prepare',formal.setup)(c)
            r=dict(case=c,entry=cl,initial_rise_K=ini,history=h,jobs=j,jobs_hash=x.schedule_hash(j),H_ticks=H,methods={},certificates={},plans={})
        elapsed=time.perf_counter()-t0
        return r,elapsed
    records={}
    for arm in (['Scale'] if MODE=='scale' else ['MP','S','Narrow'] if t in abl else ['MP']):
        t0=time.perf_counter()
        r,elapsed=apply(arm)
        if arm in ('MP','Scale'):
            main=r; menu_hash=r['methods'].get('Proposed',{}).get('local_hash')
        if arm=='S':assert r['methods'].get('Proposed',{}).get('local_hash')==menu_hash
        row=record(r,arm,elapsed)
        if t!='warm':store(arm,t,row)
        else:print('timing warm-up',round(elapsed,3),flush=True)
    return main
def solve(tags):
    formal.solve_case=wrapped
    x.retime=st.compact
    routing.select=st.select
    if MODE=='scale':
        warm=dict(st.registered_cases()['PLLI'],id='warm')
        next(e.records([warm]))
    if MODE=='thermal':
        tags=[t for t in CASES if t[0] in 'ABH']
    if MODE=='scale':
        tags=[t for _,t in sorted([((i,(int(v[1:])-i)%7),t) for g,v,i,t in PANELS if g=='E5'])]
    tags=[t for t in tags if not all(path(a,t).exists() for a in (['Scale'] if MODE=='scale' else ['MP','S','Narrow'] if t in abl else ['MP']))]
    if not tags:return
    for t in tags:
        if t.startswith('dev'):CASES[t]=dict(st.registered_cases()[t[3:]],id=t)
    if len(CASES[tags[0]]['counts'][0])==4:
        for r in e.records([CASES[t] for t in tags]):pass
    else:
        for t in tags:next(e.records([CASES[t]]))
if __name__=='__main__':
    MODE,k,*tags=sys.argv[1:]
    solve(tags)
