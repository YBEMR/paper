"""Run the original and unified local menus under the same joint search."""
from pathlib import Path
import os,sys,json,gzip,time,hashlib
R=Path(__file__).resolve().parents[1]; P=R.parent/'pilot'
sys.path[:0]=list(map(str,[R/'src',P,P.parent/'.pythonlibs']))
from algorithm.algorithm import _worker,registered_cases
e=_worker()
import numpy as np,scipy,numba
from synthesis import routing
from additive import Additive
from compact import compact
x=e.x
def digest(menus,modes):
    h=hashlib.sha256()
    for m,stage in zip(menus,modes):
        h.update(len(m).to_bytes(4,'little'))
        for q in m:
            for v in (q,stage[q]):h.update(np.asarray(v,dtype='<i8').tobytes())
    return h.hexdigest()
import formal,four,local
from table_policy import TablePolicy
from menus import ARMS,build
original=formal.solve_case
def write(path,data):
    tmp=path.with_suffix('.tmp')
    tmp.write_bytes(gzip.compress(json.dumps(data,default=x.cm.serial,allow_nan=False,separators=(',',':')).encode(),compresslevel=3,mtime=0))
    tmp.replace(path)
def select(rule,prior,menus,modes,counts):
    return TablePolicy(),dict(route='G-table',local_hash=digest(menus,modes))
def solve(tag,case,stream,old,out):
    cache={};st=time.perf_counter();ref=None;stats=[]
    def wrapper(c,methods,menu_builder,**kwargs):
        nonlocal reused
        keys=[(tuple(n),c['deadline_ms']*10,c['tail_ms']*10,c['plant'].split('-')[-1]) for n in c['counts']]
        if arm=='Base':
            r=original(c,methods,menu_builder,**kwargs)
            stats.extend(build(*k)[1] for k in keys)
        raw=tuple(build(*k)[0][arm] for k in keys)
        if arm not in ('Base','Exact') and raw in cache:
            reused,r=cache[raw]
            return r
        if arm!='Base':
            def menu(n,dl,t,analytic,el):
                return build(n,dl,t,el)[0][arm]
            kwargs['assign']=local.modes
            r=original(c,methods,menu,**kwargs)
        cache[raw]=(arm,r)
        return r
    formal.solve_case=wrapper
    for arm in ARMS:
        reused=None
        r=next(stream);d=e.delivery(r);s=d['search'] or {};cert=d['certificate'] or {}
        assert d['case']==case
        seeds=[v['id'] for v in s.get('events',[]) if v['stage']=='construct']
        q=dict(status=d['status'],winner=d['winner'],J=cert.get('J'),seeds=seeds,
               picks=s.get('seeds_for_joint',[]),tuned=s.get('joint_results',[]),jobs_hash=d['jobs_hash'],local_hash=s.get('local_hash'))
        assert len(seeds)<=20 and len(q['picks'])<=4 and s.get('screen_attempts',0)<=384 and not s.get('timeout') and len(r['certificates'])<=24
        if arm=='Base':
            if old:
                for k,v in q.items():assert v==old[k],(tag,k,str(v)[:100],str(old[k])[:100])
            ref=q
        if arm=='Exact':assert q==ref
        if d['winner']:
            assert x.schedule_hash(d['plan'])==d['winner'] and cert['safe']
        sm=dict(arm=arm,tag=tag,group=old['group'] if old else 'probe',K=len(case['counts'][0]),limit_C=case['limit_C'],
                checks=s.get('screen_attempts',0),certs=len(r['certificates']),upper_C=cert.get('upper'),reused=reused,**q)
        write(out/f'{arm}--{tag}.json.gz',dict(summary=sm,delivery={k:v for k,v in d.items() if k!='jobs'},
               certificates=r['certificates'],templates=stats if arm=='Exact' else []))
    print(tag,ref['status'],len(cache),round(time.perf_counter()-st,3),flush=True)
def main(tags):
    ref=json.load(gzip.open(R/'refs/previous.json.gz'))
    cases=registered_cases()
    for f in ('extra','novel','probes'):cases.update(json.loads((R/(f+'.json')).read_text()))
    out=R/os.environ.get('TRIAL','.')/'out';out.mkdir(exist_ok=True,parents=True)
    tags=[t for t in tags if not all((out/f'{a}--{t}.json.gz').exists() for a in ARMS)]
    if not tags:return
    k4=len(cases[tags[0]]['counts'][0])==4
    x.retime=compact;routing.select=select
    if k4:stream=e.records([cases[t] for t in tags for a in ARMS])
    for t in tags:
        if not k4:stream=e.records([cases[t]]*len(ARMS))
        solve(t,cases[t],stream,ref.get(t),out)
if __name__=='__main__':main(sys.argv[1:])
