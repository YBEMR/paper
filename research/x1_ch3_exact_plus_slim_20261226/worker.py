"""Feed extra X1 case IDs into the registered standalone.main; capture records before pruning."""
import sys,os,shutil,json,gzip,time
from pathlib import Path
sys.path[:0]=[str(Path(__file__).resolve().parent),os.environ['PAIR']]
from spec import S,cases,dim,paired as arms,queue as tags,C,dispatch,root
assert (root/"grid.json").read_text()==dispatch()
import pairdata as d
k,core,lane,n=map(int,sys.argv[1:5])
os.sched_setaffinity(0,{core})
tasks=[t for t in tags if dim(t)==k][lane::n]
if len(sys.argv)>5:tasks=sys.argv[5:]
todo=[(t,a)for t in tasks for a in arms(t) if not (S/'obs'/(t+'-'+a+'.gz')).exists()]
if not todo:sys.exit()
sys.path[:0]=[str(d.entry.parent),os.environ['X1_LIBS']]
import standalone as st
import numpy as np,scipy,numba,llvmlite,additive,policy
assert [p.__version__ for p in (np,scipy,numba,llvmlite)]==['1.26.4','1.13.1','0.61.2','0.44.0']
assert Path(st.__file__)==d.entry
assert Path(st.formal.__file__)==d.entry.parents[2]/'pilot/algorithm/engine/formal.py'
assert st.original is st.formal.solve_case and st.local.CAPS==(8500,9000,9500,9800,10000)
assert st.routing.PROFILE['max_checks']==384 and st.routing.PROFILE['search_limit_s']==600
import candidate as block
import variants as vr
assert block.local is st.local and vr.original is st.original
root=S/'native'/f'{core}-{k}'
root.mkdir(parents=True,exist_ok=True)
warm='EFwarm'+str(k)
extra={warm:json.loads((d.S/'support/cases.json').read_bytes())[f'L{k}_120_01']}
names={}
for ix,(t,a) in enumerate(todo):
    label='EF_'+t+'_'+a
    names[label]=(t,a);extra[label]=cases[t]
existing=st.registered_cases
assert not set(existing()).intersection(extra)
st.registered_cases=lambda:existing()|extra
for f in ['extra.json','novel.json','probes.json']:
    assert not set(json.loads((st.R/f).read_bytes())).intersection(extra)
    shutil.copyfile(st.R/f,root/f)
st.R=root
observe0=st.e.records;original=st.original;capture={};pending={}
def tap(*args,**kw):
    assert kw['assign']is st.local.modes and args[2] is st.menu
    if capture['arm']=='ExactPlus':
        assert vr.run is original and st.local.exact_menu is vr.xp.menu
        assert st.routing.select is st.select and st.x.retime is st.compact
    out=vr.run(*args,**kw);capture['plans']=out['plans']
    return out
queue=iter([warm,*names])
def observe(items):
    stream=observe0(items)
    for c in items:
        label=next(queue);assert c==extra[label] and len(c['counts'][0])==k
        t,a=names.get(label,(warm,'ExactPlus'))
        capture.clear();capture['arm']=a
        st.menu.cache_clear();vr.enable(C[a])
        assert st.formal.solve_case is st.solve
        tc=time.process_time();tw=time.perf_counter()
        try:r=next(stream)
        except RuntimeError as e:
            if k!=2 or 'infeasible' not in str(e).lower():raise
            proof=st.e.witness(c,st.x.px.dur)
            if not proof:raise
            cpu=time.process_time()-tc;wall=time.perf_counter()-tw
            _,_,_,h,j,_=st.formal.setup(c)
            row=dict(status='proof',jobs=st.x.schedule_hash(j),past=h['peak'],inlet=h['entry_peak'],
                     checks=0,initial=[],picks=[],after=[],winner=None,proof=proof,exception=str(e),cpu=cpu,wall=wall)
            pending[label]=dict(tag=t,arm=a,core=core,row=row,plans={},cert={})
            raise
        cpu=time.process_time()-tc;wall=time.perf_counter()-tw
        if label==warm:
            block.warm(c)
            for choice in set(C.values()):vr.engine(choice.select,choice.dp)
            vr.enable(C['Quota'])
            vr.quota_menu(tuple(c['counts'][0]),c['deadline_ms']*10,c['tail_ms']*10)
            vr.enable(C['Direct'])
            vr.prefix_menu(tuple(c['counts'][0]),c['deadline_ms']*10,c['tail_ms']*10)
            assert r['methods']['Proposed']['winner'] and len(st.x.px.dur)==k
            yield r
            continue
        m=r['methods']['Proposed'];h=r['history'];cert=r['certificates']
        assert st.x.retime is (st.compact if C[a].dp=='Exact' else vr.retime)
        assert r['case']==c and m['route']=='G-table'and not m['timeout']
        seeds=[e['id']for e in m['events']if e['stage']=='construct']
        picks=m['seeds_for_joint'];after=m.get('joint_results',[]);checks=m['screen_attempts']
        assert len(seeds)<=20 and len(picks)==len(after)<=4 and checks<=384
        assert len(picks)<=C[a].width
        if C[a].select=='First':assert seeds==picks
        assert set(capture['plans'])==set(cert)==set(seeds+after)
        status='ok'if m['winner']else 'temperature' if cert else 'timing' if checks else 'empty'
        row=dict(status=status,jobs=r['jobs_hash'],past=h['peak'],inlet=h['entry_peak'],checks=checks,initial=seeds,
            picks=picks,after=after,winner=m['winner'],route=m['route'],menu_hash=m['local_hash'],layers=m['layer_sizes'],
            cpu=cpu,wall=wall,stage_s=m['stage_s'],diagnosis=r.get('deadline_diagnosis',{}),choice=m.get('local_choice'))
        row.update(menu=[block.menus[tuple(n)]for n in c['counts']],prefix=block.log)
        pending[label]=dict(tag=t,arm=a,core=core,row=row,plans=capture['plans'],cert=cert)
        yield r
def emit(label):
    out=pending.pop(label);t,a=names[label];r=out['row']
    if r['status']!='proof':
        receipt=json.loads(gzip.decompress((root/'standalone'/(label+'.json.gz')).read_bytes()))
        for x,y in [('winner','winner'),('seeds','initial'),('picks','picks'),('tuned','after'),('jobs_hash','jobs'),('local_hash','menu_hash')]:
            assert receipt[x]==r[y]
        assert receipt['tag']==label and (receipt['status']=='safe')==bool(r['winner'])
        out['receipt']=receipt
    b=json.dumps(out,separators=(',',':'),default=st.x.cm.serial,allow_nan=False).encode()
    dest=S/'obs'/(t+'-'+a+'.gz')
    tmp=dest.with_suffix('.part');tmp.write_bytes(gzip.compress(b,compresslevel=1,mtime=0));tmp.replace(dest)
    print('saved',t,a,r['status'],round(r['cpu'],3),flush=True)
st.original=tap;st.e.records=observe
# A four-class electrical profile is activated once. Stream receipts without accumulating all plans.
if k==4:
    def draining(items):
        for i,r in enumerate(observe(items)):
            yield r
            if i:emit(labels[i-1])
    labels=list(names)
    st.e.records=draining
    st.main([warm,*names])
    for label in list(pending):emit(label)
else:
    st.main([warm])
    for label in names:
        try:st.main([label])
        except RuntimeError:
            if pending.get(label,{}).get('row',{}).get('status')!='proof':raise
        emit(label)
assert not pending and next(queue,None)is None
print('PASS',k,core,len(tasks),flush=True)
