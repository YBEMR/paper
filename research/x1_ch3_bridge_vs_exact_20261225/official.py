"""Feed extra tags into registered standalone.main; observe before plan pruning.
The unmodified receipt is checked against captured results outside timed calls.
"""
import sys,os,time,json,gzip,shutil,subprocess
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import pairdata as d
lane,core=map(int,sys.argv[1:3])
os.sched_setaffinity(0,{core})
k=2 if lane<4 else 4
todo=d.schedule()[lane]
if '--smoke' in sys.argv:
    tests=['N2_120_19_25','F2_120_19_01','L8_01','F2_160_35_01'] if k==2 else ['N4_120_19_01','N4_160_35_01']
    todo=[(t,1,'Exact' if n%2 else 'Bridge') for n,t in enumerate(tests)]
child=subprocess.Popen([sys.executable,'-ISB',d.P/'candidate.py',str(k)],stdin=subprocess.PIPE,
                       stdout=subprocess.PIPE,text=True,bufsize=1)
sys.path[:0]=[str(d.entry.parent),os.environ['X1_LIBS']]
import standalone as st
import numpy,scipy,numba,llvmlite
assert [p.__version__ for p in (numpy,scipy,numba,llvmlite)]==['1.26.4','1.13.1','0.61.2','0.44.0']
assert Path(st.__file__)==d.entry
source=d.entry.parents[2]
assert Path(st.formal.__file__)==source/'pilot/algorithm/engine/formal.py'
assert Path(st.e.__file__)==source/'pilot/algorithm/engine/entry.py'
assert Path(st.local.__file__)==d.entry.parent/'local.py'
assert st.original is st.formal.solve_case
assert st.local.CAPS==(8500,9000,9500,9800,10000)
assert st.routing.PROFILE['max_checks']==384 and st.routing.PROFILE['search_limit_s']==600
warm='warm'+str(k)
extra={warm:json.loads((d.S/'support/cases.json').read_bytes())[f'L{k}_120_01'],**d.cases}
existing=st.registered_cases
assert not set(existing()).intersection(extra)
st.registered_cases=lambda:existing()|extra
# Keep the three registered case files identical, and route output to scratch.
root=d.W/f'native-{lane}'
root.mkdir(exist_ok=False)
for n in ['extra.json','novel.json','probes.json']:
    assert not set(json.loads((st.R/n).read_bytes())).intersection(extra)
    shutil.copyfile(st.R/n,root/n)
st.R=root
jobs=iter(todo)
original=st.original
records=st.e.records
capture={}
def tap(*a,**kw):
    # No search changes. Retain a reference before entry.records drops non-winners.
    assert kw['assign'] is st.local.modes and a[2] is st.menu
    assert st.routing.select is st.select and st.x.retime is st.compact
    t=time.process_time()
    try:
        result=original(*a,**kw)
    finally:
        capture['inside']=time.process_time()-t
    capture['plans']=result['plans']
    return result

def paired(t,i):
    child.stdin.write(f'{t} {i}\n')
    child.stdin.flush()
    assert child.stdout.readline().strip()=='ok '+t,t

def emit(rec,c,t,i,cpu,wall):
    s=rec['methods']['Proposed']
    assert rec['case']==c and not s['timeout'] and s['route']=='G-table'
    initial=[e['id'] for e in s['events'] if e['stage']=='construct']
    picks=s['seeds_for_joint']
    after=s.get('joint_results',[])
    z=rec['certificates']; plans=capture['plans']
    assert len(initial)<=20 and len(picks)==len(after)<=4 and len(z)<=24
    assert set(plans)==set(z)==set(initial+after) and s['screen_attempts']<=384
    assert all(v in initial for v in picks)
    why=rec.get('deadline_diagnosis',{})
    status='ok' if s['winner'] else ('temperature' if z else ('timing' if s['screen_attempts'] else 'empty'))
    a=dict(status=status,jobs=rec['jobs_hash'],past=rec['history']['peak'],inlet=rec['history']['entry_peak'],
           checks=s['screen_attempts'],initial=initial,picks=picks,after=after,winner=s['winner'],
           menu_hash=s['local_hash'],layers=s['layer_sizes'],route=s['route'],diagnosis=why,
           cpu=cpu,wall=wall,core_cpu=capture['inside'],stage_s=s['stage_s'])
    d.save(t,i,'Exact',a,plans,z,st.x.cm.serial)

def observe(items):
    stream=records(items)
    for c in items:
        assert st.formal.solve_case is st.solve
        capture.clear()
        st.menu.cache_clear()
        if c is extra[warm]:
            r=next(stream)
            assert r['methods']['Proposed']['winner'] and len(st.x.px.dur)==k
            yield r
            continue
        t,i,first=next(jobs)
        assert c==d.cases[t] and len(c['counts'][0])==k
        if first=='Bridge':paired(t,i)
        begin=time.process_time()
        wall=time.perf_counter()
        try:
            rec=next(stream)
        except RuntimeError as exc:
            # standalone.main propagates the LP-infeasible exception for these
            # two-class inputs. Preserve it and separately check weighted demand.
            if k!=2 or 'infeasible' not in str(exc).lower():raise
            proof=st.e.witness(c,st.x.px.dur)
            if not proof:raise
            elapsed=time.process_time()-begin
            elapsed_wall=time.perf_counter()-wall
            _,_,_,h,j,_=st.formal.setup(c)
            a=dict(status='proof',exception=str(exc),proof=proof,jobs=st.x.schedule_hash(j),
                   past=h['peak'],inlet=h['entry_peak'],winner=None,checks=0,initial=[],after=[],picks=[],
                   cpu=elapsed,wall=elapsed_wall,core_cpu=capture['inside'])
            d.save(t,i,'Exact',a,{},{},st.x.cm.serial)
            if first=='Exact':paired(t,i)
            raise
        elapsed=time.process_time()-begin
        elapsed_wall=time.perf_counter()-wall
        emit(rec,c,t,i,elapsed,elapsed_wall)
        if first=='Exact':paired(t,i)
        yield rec

def check_receipt(t,i):
    a=d.load(t,i,'Exact')['row']
    if a['status']=='proof':return
    info=json.loads(gzip.decompress((root/'standalone'/f'{t}.json.gz').read_bytes()))
    assert [info[v] for v in ('tag','winner','seeds','picks','tuned','jobs_hash','local_hash')]==[
        t,a['winner'],a['initial'],a['picks'],a['after'],a['jobs'],a['menu_hash']]
    assert info['certs']==len(set(a['initial']+a['after']))
    assert (info['status']=='safe')==bool(a['winner'])

try:
    st.original=tap
    st.e.records=observe
    assert child.stdout.readline().strip()==f'warm {k}'
    assert child.stdout.readline().strip()=='ready'
    if k==4:
        st.main([warm]+[t for t,_,_ in todo])
        for t,i,_ in todo:check_receipt(t,i)
    else:
        st.main([warm])
        for t,i,_ in todo:
            try:st.main([t])
            except RuntimeError as exc:
                if 'infeasible' not in str(exc).lower() or d.load(t,i,'Exact')['row']['status']!='proof':raise
            check_receipt(t,i)
    assert next(jobs,None) is None
finally:
    child.stdin.close()
    assert child.wait()==0
print('PASS',lane,len(todo),flush=True)
