"""Adapter for the official standalone.main, based on the fixed 450-case driver.
Only the case source, output directory, observer and interleaved run order change.
"""
import sys,os,time,json,gzip,shutil,subprocess,contextlib
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from protocol_three import ROOT,W,ARMS,cases,dim,order,save,path,jobs,d,lane
i,k,core=map(int,sys.argv[1:4])
os.sched_setaffinity(0,{core})
tags=[t for t in jobs(i,k) if not (W/(t+'.done')).exists()]
if '--smoke' in sys.argv:
    tags=(['L8_01','F2_120_19_01','N2_120_19_25','C2_160_35_31','B_36_64','B_36_75','F2_160_35_01'] if k==2 else ['N4_120_19_01','C4_128_19_H01'])
if not tags:sys.exit()
assert all(dim(t)==k for t in tags)
todo=[(t,r) for t in tags for r in range(3)]
child=subprocess.Popen([sys.executable,'-ISB',ROOT/'candidate_worker.py',str(k),str(core)],
             stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True,bufsize=1)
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
extra={warm:json.loads((d.S/'support/cases.json').read_bytes())[f'L{k}_120_01'],**cases}
existing=st.registered_cases
assert not set(existing()).intersection(extra)
st.registered_cases=lambda:existing()|extra
# Keep the three registered case files identical, and route output to scratch.
root=W/f'native-{i}-{k}'
root.mkdir(exist_ok=True)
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

def paired(t,r,names):
    for a in names:
        child.stdin.write(f'{t} {r} {a}\n')
        child.stdin.flush()
        assert child.stdout.readline().strip()==f'ok {t} {a}',(t,r,a)
def finish(t,r):
    if r==2:
        assert all(path(t,a).is_file() for a in ARMS)
        (W/(t+'.done')).write_text(str(core))
        print('done',t,flush=True,file=sys.stderr)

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
    for v in z.values():
        v['ref']=v.pop('reference_J')
        v['sw']=v.pop('switches')
    save(t,'Exact',i,core,a,plans,z,st.x.cm.serial)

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
        t,i=next(jobs)
        assert c==cases[t] and len(c['counts'][0])==k
        seq=order(t,i);slot=seq.index('Exact')
        paired(t,i,seq[:slot])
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
            save(t,'Exact',i,core,a,{},{},st.x.cm.serial)
            capture['proof']=True
            paired(t,i,seq[slot+1:])
            finish(t,i)
            raise
        elapsed=time.process_time()-begin
        elapsed_wall=time.perf_counter()-wall
        emit(rec,c,t,i,elapsed,elapsed_wall)
        paired(t,i,seq[slot+1:])
        finish(t,i)
        yield rec

def check_receipt(t):
    a=json.loads(gzip.decompress(path(t,'Exact').read_bytes()))['data']['row']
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
    print('ready',i,k,core,flush=True,file=sys.stderr)
    if k==4:
        st.main([warm]+[t for t,r in todo])
        for t in tags:check_receipt(t)
    else:
        st.main([warm])
        for t,r in todo:
            try:st.main([t])
            except RuntimeError as exc:
                if 'infeasible' not in str(exc).lower() or not capture.get('proof'):raise
            if r==2:check_receipt(t)
    assert next(jobs,None) is None and not save.cache
finally:
    child.stdin.close()
    assert child.wait()==0
print('PASS',i,k,len(tags),flush=True,file=sys.stderr)
