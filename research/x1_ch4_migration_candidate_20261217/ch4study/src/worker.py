"""One electrical profile per isolated worker, one call per measured case."""
from pathlib import Path
import sys,gzip,json,time,os,gc
from functools import partial
R=Path(__file__).resolve().parents[1]
sys.path[:0]=list(map(str,[R/'src',R.parent/'localstudy/src',R.parent/'pilot',R.parent/'.pythonlibs']))
from algorithm.algorithm import _worker,registered_cases
e=_worker()
import numpy as np, formal, budget4
x=e.x
def write(path,obj):
    tmp=path.with_suffix('.tmp')
    tmp.write_bytes(gzip.compress(json.dumps(obj,default=x.cm.serial,allow_nan=False,separators=(',',':')).encode(),compresslevel=3,mtime=0))
    tmp.replace(path)

def run(items,out):
    cases=registered_cases()
    batch=[cases[t] for arm,t,b,rep in items]
    k4=len(batch[0]['counts'][0])==4
    assert len({(len(c['counts'][0]),c.get('profile',c['plant'].split('-')[-1])) for c in batch})==1
    if k4:stream=e.records(batch)
    for i,((arm,tag,ms,rep),case) in enumerate(zip(items,batch)):
        if not k4:stream=e.records([case])
        gc.collect()
        st=time.perf_counter()
        formal.solve_case=partial(budget4.solve,arm=arm,budget_ms=ms,started=st)
        r=next(stream)
        d=e.delivery(r)
        elapsed=time.perf_counter()-st
        assert d['case']==case
        s=d["search"] or {}; cert=d["certificate"] or {}
        seeds=[v['id'] for v in s.get('events',[]) if v['stage']=='complete_seed']
        first=next((a['t'] for a in s.get('events',[]) if r['certificates'][a['id']]['safe']),None)
        sm=dict(arm=arm,tag=tag,budget_ms=ms,rep=rep,sequence=i,K=len(case['counts'][0]),limit_C=case['limit_C'],
                checks=s.get('screen_attempts',0),certs=len(r['certificates']),upper_C=cert.get('upper'),
                status=d['status'],winner=d['winner'],J=cert.get('J'),seeds=seeds,picks=s.get('seeds_for_joint',[]),
                tuned=s.get('joint_results',[]),jobs_hash=d['jobs_hash'],local_hash=s.get('local_hash'),
                elapsed_s=elapsed,first_safe_s=first,ontime=not ms or elapsed<=ms/1000)
        assert len(seeds)<=20 and len(sm["picks"])<=4 and sm["checks"]<=384 and sm["certs"]<=24
        if d['winner']:assert cert['safe'] and x.schedule_hash(d['plan'])==d['winner']
        if rep:
            write(out/f'{arm}--{tag}--{ms}--{rep}.json.gz',dict(summary=sm,delivery={k:v for k,v in d.items() if k!='jobs'},certificates=r['certificates']))
        print(arm,tag,ms,rep,sm['status'],round(elapsed,4),len(seeds),len(sm['picks']),sm['J'],int(sm['ontime']),flush=True)
        del d,r,s
if __name__=='__main__':
    out=R/os.environ.get("OUT4","out")
    out.mkdir(exist_ok=True,parents=True)
    run(json.loads(sys.argv[1]),out)
