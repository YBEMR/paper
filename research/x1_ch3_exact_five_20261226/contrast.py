"""Paired comparison of existing versions, no parameter search."""
import sys,os,gzip,json
from pathlib import Path
sys.path[:0]=[str(Path(__file__).resolve().parent),os.environ['STATE'],os.environ['SIX']]
import runpy,types
p=types.SimpleNamespace(**runpy.run_path(str(Path(__file__).with_name("protocol.py"))))
import tail_budget
from state_search import old,cm,u
k,core,lane,n=map(int,sys.argv[1:5])
os.sched_setaffinity(0,{core})
tasks=[t for t in p.tags if p.dim(t)==k][lane::n]
if len(sys.argv)>5:tasks=sys.argv[5:]
old.warm(k)
for t in tasks:
    for a in sorted(['Unified','End1'],key=lambda a:p.rank([t,a])):
        dest=p.S/'comp'/(t+'-'+a+'.gz')
        if dest.exists():continue
        z=old.solve(p.cases[t],a)
        r=z['row'];r.pop('replay',None)
        assert r['checks']+r.get('partial',0)<=384
        assert all(u.x.schedule_hash(v)==h for h,v in z['plans'].items())
        z.update(tag=t,arm=a,core=core)
        b=json.dumps(z,separators=(',',':'),default=cm.serial,allow_nan=False).encode()
        tmp=dest.with_suffix('.part');tmp.write_bytes(gzip.compress(b,compresslevel=1,mtime=0));tmp.replace(dest)
        print('saved',t,a,r['status'],round(r['cpu'],3),flush=True)
print('PASS',k,core,len(tasks))
