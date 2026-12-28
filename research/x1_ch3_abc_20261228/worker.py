"""One profile, one core, all four methods with preheating and paired measurements."""
import os,sys,time,hashlib,json,gzip,random
from pathlib import Path
from collections import namedtuple
from itertools import permutations
k,core,lane,lanes=map(int,sys.argv[1:5])
os.sched_setaffinity(0,{core})
R=Path(os.environ['LEAN_ROOT']).resolve()/'research'
E=Path(os.environ['EXACT_ROOT']).resolve()/'research/x1_ch3_simplified_candidate_20261217'
D=R/'x1_ch3_exact_plus_slim_20261226'
os.environ.update(FRESH50=str(R/'x1_ch3_fresh50_20261225'),THREE_DIR=str(R/'x1_ch3_three_module_20261226'),SIX_U=str(R/'x1_ch3_unified_menu_20261226'))
sys.path[:0]=list(map(str,[Path(__file__).resolve().parent,E/'localstudy/src',os.environ['X1_LIBS'],D,R/'x1_ch3_exact_plus_20261226',R/'x1_ch3_exact_unified_menu_20261226']))
assert os.environ['OPENBLAS_CORETYPE'] in ('SkylakeX','Haswell')
assert all(os.environ[l+'_NUM_THREADS']=='1' for l in ('OMP','MKL','NUMBA','OPENBLAS','NUMEXPR','BLIS'))
import standalone as st
import numpy as np,numba,scipy,llvmlite,candidate as block,variants as vr
import changes
assert [p.__version__ for p in (np,scipy,numba,llvmlite)]==['1.26.4','1.13.1','0.61.2','0.44.0']
assert Path(st.__file__)==E/'localstudy/src/standalone.py'
assert st.original is vr.original and st.local is block.local
assert st.routing.PROFILE['max_checks']==384 and st.routing.PROFILE['search_limit_s']==600
C=namedtuple('Choice','menu front select width dp diverse independent')
lean=C(*json.loads((D/'follow.json').read_text())['extra']['Lean'])
assert lean==('Quota','R','First',4,'Init',True,False)
src=(Path(os.environ['HOLD'])/'manifest.json').read_bytes()
assert hashlib.sha256(src).hexdigest()=='250a6d619f708d0307e917e5af36b2d6a4a258f5df90e485657c3595700a12a8'
m=json.loads(src);cases=m['cases'];arms=('MP','A','B','C')
tags=sorted({x['tag'] for x in m['thermal']+m['layout']})
assert len(tags)==1850
tags=[t for t in tags if len(cases[t]['counts'][0])==k]
random.Random(281228+k).shuffle(tags)
orders=list(permutations(arms))
random.Random(1228+k).shuffle(orders)
seq={t:orders[i%24] for i,t in enumerate(tags)}
out=Path(os.environ['OUT'])/'obs';out.mkdir(parents=True,exist_ok=True)
def path(t):return out/(t+'.gz')
tags=sys.argv[5:] or tags[lane::lanes]
tags=[t for t in tags if not path(t).exists()]
if not tags:sys.exit()
print('ready',k,core,len(tags),flush=True)
def tap(*a,**kw):
    assert kw['assign'] is st.local.modes and a[2] is st.menu
    return vr.run(*a,**kw)
st.original=tap;st.formal.solve_case=st.solve;st.routing.select=st.select
old=json.loads((R/'x1_ch3_exact_five_20261226/manifest.json').read_bytes())
warm=next(c for c in old['cases'].values() if len(c['counts'][0])==k and len(c['counts'])==2 and c['ambient_C']==35 and c['deadline_ms']==35 and sum(c['counts'][0])==128)
work=[(None,a,warm) for a in arms]+[(t,a,cases[t]) for t in tags for a in seq[t]]
if k==4:batch=st.e.records([c for t,a,c in work])
# Measure the same function for all arms. The registered solver also reports elapsed stage times.
native=vr.retime
def measured(*args):
    global dp
    start=time.process_time()
    q=native(*args)
    dp+=time.process_time()-start
    return q
def solve(c,arm):
    global dp
    dp=0.
    st.menu.cache_clear()
    changes.configure(arm,k,lean)
    st.x.retime=measured
    it=batch if k==4 else st.e.records([c])
    start=time.process_time();tick=time.perf_counter()
    try:r=next(it)
    except RuntimeError as exc:
        if k!=2 or 'infeasible' not in str(exc).lower():raise
        proof=st.e.witness(c,st.x.px.dur)
        assert proof
        return dict(status='proof',cpu=time.process_time()-start,wall=time.perf_counter()-tick,
                    dp=0.,proof=str(proof),winner=None,cert={},pairs=[],checks=0,stages={}),None
    cpu=time.process_time()-start;wall=time.perf_counter()-tick
    z=r['methods']['Proposed'];cert=r['certificates'];w=z['winner']
    assert z['route']=='G-table' and not z['timeout'] and r['case']==c and r['history']['safe']
    seeds=z['seeds_for_joint'];tuned=z.get('joint_results',[])
    assert seeds==[event['id'] for event in z['events'] if event['stage']=='construct']
    assert len(seeds)==len(tuned)<=4 and z['screen_attempts']<=384
    assert set(cert)==set(tuned+seeds)
    assert w==min((h for h,v in cert.items() if v['safe']),key=lambda h:(cert[h]['J'],h),default=None)
    assert not w or st.x.schedule_hash(r['plans'][w])==w
    assert all(not v['safe'] or max(v['peak'],v['upper'])<=80 for v in cert.values())
    return dict(status='ok' if w else 'temperature' if cert else 'timing' if z['screen_attempts'] else 'empty',
                cpu=cpu,wall=wall,dp=dp,checks=z['screen_attempts'],pairs=list(zip(seeds,tuned)),winner=w,
                cert={h:[bool(v['safe']),float(v['J']),float(v['peak']),float(v['upper']),v['mapping']] for h,v in cert.items()},
                stages=z['stage_s'],jobs=r['jobs_hash'],menu=z['local_hash'],fallback=len(block.log),
                inlet=r['history']['entry_peak']), (r['plans'][w] if w else None)
buf={};plans={};i=0
for t,arm,c in work:
    row,p=solve(c,arm)
    if t is None:
        assert row['winner']
        if arm=='MP':block.warm(c)
        print('warm',arm,row['cpu'],row['dp'],flush=True)
        continue
    buf[arm]=row
    if p is not None:plans[row['winner']]=p.T.tolist()
    if len(buf)<4:continue
    assert tuple(buf)==seq[t] and all(x['cpu']>0 and x['wall']>0 for x in buf.values())
    assert len({x.get('jobs') for x in buf.values()})==1
    payload=dict(tag=t,core=core,order=seq[t],rows=buf,plans=plans)
    f=path(t);tmp=f.with_suffix('.tmp')
    tmp.write_bytes(gzip.compress(json.dumps(payload,allow_nan=False,separators=(',',':')).encode(),compresslevel=1,mtime=0))
    tmp.replace(f)
    i+=1
    print('done',i,t,*[(a,buf[a]['status'],round(buf[a]['cpu'],4),round(buf[a]['dp'],4))for a in arms],flush=True)
    buf={};plans={}
assert i==len(tags)
