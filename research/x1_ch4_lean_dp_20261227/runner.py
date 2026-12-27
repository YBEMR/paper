"""Run under python -I -S -B. Uses the D285 second-batch Lean interfaces."""
import os,sys,json,hashlib,time,inspect,random,types,textwrap,itertools,gzip
from pathlib import Path
from collections import namedtuple
k,lane,n,core,limit=map(int,sys.argv[1:])
os.sched_setaffinity(0,{core})
R=Path(os.environ['LEAN_ROOT']).resolve()/'research'
E=Path(os.environ['EXACT_ROOT']).resolve()/'research/x1_ch3_simplified_candidate_20261217'
D=R/'x1_ch3_exact_plus_slim_20261226'
os.environ.update(FRESH50=str(R/'x1_ch3_fresh50_20261225'),THREE_DIR=str(R/'x1_ch3_three_module_20261226'),SIX_U=str(R/'x1_ch3_unified_menu_20261226'))
sys.path[:0]=list(map(str,[E/'localstudy/src',os.environ['X1_LIBS'],D,R/'x1_ch3_exact_plus_20261226',R/'x1_ch3_exact_unified_menu_20261226']))
assert os.environ['OPENBLAS_CORETYPE']=='SkylakeX'
sys.path.insert(0,str(Path(__file__).resolve().parent))
import standalone as st
import reduced
import numpy as np,numba,scipy,llvmlite,candidate as block,variants as vr
assert [p.__version__ for p in (np,scipy,numba,llvmlite)]==['1.26.4','1.13.1','0.61.2','0.44.0']
C=namedtuple('Choice','menu front select width dp diverse independent')
lean=C(*json.loads((D/'follow.json').read_text())['extra']['Lean'])
assert lean==('Quota','R','First',4,'Init',True,False)
src=(R/'x1_ch3_exact_five_20261226/manifest.json').read_bytes()
assert hashlib.sha256(src).hexdigest()=='cab0973ab81b977b5011860040b907109b8f1665f181abdcb3a9a40d48d12bc6'
m=json.loads(src); cases=m['cases']
tags=sorted({x['tag'] for x in m['thermal']+m['layout']})
assert len(tags)==1850
tags=[t for t in tags if len(cases[t]['counts'][0])==k]
random.Random(271227+k).shuffle(tags)
tags=tags[lane::n][:limit or None]
print('ready',k,lane,len(tags),flush=True)
# Fixed F1..4 use the unmodified D285 engine. For other arms, stream the
# exact same sequence instead of recomputing the first two from scratch.
def stream_function():
    s=textwrap.dedent(inspect.getsource(vr.Select.map_candidates))
    s=s[:s.index('    self.config=')]
    s=s.replace('    if not cfg.independent', '    self.checks=0\n    if not cfg.independent')
    s=s.replace('        checks+=1','        checks+=1;self.checks=checks')
    s=s.replace('            used.add(sig)','            used.add(sig)\n            yield p')
    ns=vars(vr);exec(s,ns)
    return ns['map_candidates']
stream=stream_function()

def stop(rule,values):
    return len(values)>=2 and any(v is not None for v in values)

# Keep the original setup, metadata, local menus, timing validation, continuous
# evaluator, winner, 600 s clock and delivery. Only replace mapping traversal.
def extension():
    s=inspect.getsource(vr.original)
    start=s.index('        if direct:')
    end=s.index('        elapsed=time.perf_counter()-start',start)
    body="""
        assert direct
        plans=[];values=[];after=[];picks=[]
        rule,selective=controls()
        def apply(p,kind,origin):
            key=submit(p,kind,origin)
            return key, (memo[key]['J'] if memo[key]['safe'] else None)
        for p in stream(active_policy,ms,modes,j,H,entry,plant,ini,case,limit,start+600.):
            plans.append(p)
            h=x.schedule_hash(p);picks.append(h)
            init=None
            if not selective:
                _,init=apply(p,'construct',len(plans))
            t0=time.perf_counter()
            z=x.retime(j,p,H,entry,None,ini[None,:]*plant.beta)
            assert np.array_equal(z[:,0]>=8,p[:,0]>=8)
            refine_time+=time.perf_counter()-t0
            hz,opt=apply(z,'joint',h);after.append(hz)
            values.append(min((v for v in (init,opt) if v is not None),default=None))
            if stop(rule,values) or done():break
        if selective and best() is None:
            for ii,p in enumerate(plans):apply(p,'construct',ii+1)
        stats.update(seeds_for_joint=picks,joint_results=after,screen_attempts=active_policy.checks)
        candidate_time=time.perf_counter()-tick-refine_time-cert_time
        construct_time=0.
"""
    ns=dict(vr.original.__globals__,stream=stream,stop=stop,controls=lambda:('A',True))
    exec(compile(s[:start]+body+s[end:],'<streaming>','exec'),ns)
    return ns['solve_case']

extended=extension()
arms=['F4','AS2',*reduced.grid]
def tap(*args,**kw):
    return (vr.run if arm=='F4' else extended)(*args,**kw)
st.original=tap;st.formal.solve_case=st.solve;st.routing.select=st.select
def order(t):
    a=arms.copy();random.Random('DP-Dec27:'+t).shuffle(a);return a
warm=next(c for c in cases.values() if len(c['counts'][0])==k and len(c['counts'])==2 and c['ambient_C']==35 and c['deadline_ms']==35 and sum(c['counts'][0])==128)
work=[(None,a,warm) for a in arms]+[(t,a,cases[t]) for t in tags for a in order(t)]
if k==4:batch=st.e.records([c for t,a,c in work])
def solve(c):
    st.menu.cache_clear()
    vr.enable(lean)
    reduced.stats.clear()
    if arm in reduced.grid:
        reduced.params=reduced.grid[arm]
        st.x.retime=reduced.retime
    it=batch if k==4 else st.e.records([c])
    tc=time.process_time();tw=time.perf_counter()
    try:r=next(it)
    except RuntimeError as e:
        if k!=2 or 'infeasible' not in str(e).lower():raise
        assert st.e.witness(c,st.x.px.dur)
        return dict(status='proof',cpu=time.process_time()-tc,wall=time.perf_counter()-tw,checks=0,pairs=[],cert={},winner=None,ct=0.,dp=0.)
    cpu=time.process_time()-tc;wall=time.perf_counter()-tw
    z=r['methods']['Proposed'];cert=r['certificates'];w=z['winner']
    assert not z['timeout'] and r['case']==c and r['history']['safe']
    seeds=z['seeds_for_joint'];tuned=z.get('joint_results',[])
    assert len(seeds)==len(tuned)<=4 and z['screen_attempts']<=384
    assert set(cert)==set(tuned+([*seeds] if arm=='F4' or not w else []))
    assert w==min((h for h,v in cert.items() if v['safe']),key=lambda h:(cert[h]['J'],h),default=None)
    assert not w or st.x.schedule_hash(r['plans'][w])==w
    return dict(status='ok' if w else 'temperature' if cert else 'timing' if z['screen_attempts'] else 'empty',
                cpu=cpu,wall=wall,checks=z['screen_attempts'],pairs=list(zip(seeds,tuned)),winner=w,
                cert={h:[bool(v['safe']),float(v['J']),float(v['peak']),float(v['upper']),v['mapping']] for h,v in cert.items()},
                ct=z['stage_s']['certificate'],dp=z['stage_s']['refine'],jobs=r['jobs_hash'],menu=z['local_hash'])
out=Path(os.environ['OUT']);out.mkdir(exist_ok=True,parents=True)
buf={};i=0
for t,arm,c in work:
    row=solve(c)
    row['slots']=reduced.stats.copy()
    if t is None:
        assert row['winner']
        if arm=='F4':block.warm(c)
        continue
    buf[arm]=row
    if len(buf)==len(arms):
        ref=buf['F4']
        for name,v in buf.items():
            assert [p for p,q in v['pairs']]==[p for p,q in ref['pairs'][:len(v['pairs'])]],(t,name)
            assert v.get('menu')==ref.get('menu') and v.get('jobs')==ref.get('jobs')
            for h,z in v['cert'].items():
                if z[0]:assert max(z[2:4])<=80
                if h in ref['cert']:assert z==ref['cert'][h]
            if name in ('Control','Window','AS2'):
                assert v['pairs']==buf['AS2']['pairs']==ref['pairs'][:len(v['pairs'])],(t,name)
                assert v['winner']==buf['AS2']['winner']
            if name=='WinTime2':
                assert v['pairs']==buf['Time2']['pairs'] and v['winner']==buf['Time2']['winner']
            if name in reduced.grid:
                assert all(0<u<=d for _,d,u in v['slots'])
        p=out/(t+'.gz')
        p.with_suffix('.tmp').write_bytes(gzip.compress(json.dumps(buf,allow_nan=False,separators=(',',':')).encode(),mtime=0))
        p.with_suffix('.tmp').replace(p)
        buf={};i+=1
        if i%10==0 or i<3 or i==len(tags):print(k,lane,i,t,ref['status'],ref['cpu'],flush=True)
assert i==len(tags)
