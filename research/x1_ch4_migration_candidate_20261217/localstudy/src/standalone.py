"""Only the simplified algorithm, no use of ablation results or the old local menu."""
from pathlib import Path
import gzip,hashlib,json,sys,time
from functools import lru_cache
R=Path(__file__).resolve().parents[1]; P=R.parent/'pilot'
sys.path[:0]=list(map(str,[R/'src',P,P.parent/'.pythonlibs']))
from algorithm.algorithm import _worker,registered_cases
e=_worker()
import numpy as np,formal,local
from compact import compact
from table_policy import TablePolicy
from synthesis import routing
x=e.x; original=formal.solve_case
@lru_cache(None)
def menu(count,dl,tail,analytic,electrical):
    return local.exact_menu(count,dl,tail)
def solve(c,methods,menu_builder,**opts):
    opts['assign']=local.modes
    return original(c,methods,menu,**opts)
def select(rule,prior,menus,modes,counts):
    h=hashlib.sha256()
    for m,stage in zip(menus,modes):
        h.update(len(m).to_bytes(4,'little'))
        for q in m:
            for v in (q,stage[q]):h.update(np.asarray(v,dtype='<i8').tobytes())
    return TablePolicy(),dict(route='G-table',local_hash=h.hexdigest())
def main(tags):
    cases=registered_cases()
    for f in ('extra','novel','probes'):cases.update(json.loads((R/(f+'.json')).read_text()))
    formal.solve_case=solve
    x.retime=compact;routing.select=select
    k4=len(cases[tags[0]]['counts'][0])==4
    if k4:stream=e.records([cases[t] for t in tags])
    out=R/'standalone';out.mkdir(exist_ok=True)
    for t in tags:
        if not k4:stream=e.records([cases[t]])
        st=time.perf_counter()
        r=next(stream);d=e.delivery(r);s=d['search'] or {};cert=d['certificate'] or {}
        elapsed=time.perf_counter()-st
        assert not s.get('timeout') and len(r['certificates'])<=24
        seeds=[v['id'] for v in s.get('events',[]) if v['stage']=='construct']
        q=dict(tag=t,status=d['status'],winner=d['winner'],J=cert.get('J'),seeds=seeds,
               picks=s.get('seeds_for_joint',[]),tuned=s.get('joint_results',[]),jobs_hash=d['jobs_hash'],
               local_hash=s.get('local_hash'),certs=len(r['certificates']),wall_s=elapsed)
        if q['winner']:assert x.schedule_hash(d['plan'])==q['winner']
        (out/f'{t}.json.gz').write_bytes(gzip.compress(json.dumps(q,default=x.cm.serial,allow_nan=False).encode(),mtime=0))
        print(t,d['status'],q['J'],round(elapsed,3),flush=True)
if __name__=='__main__':main(sys.argv[1:])
