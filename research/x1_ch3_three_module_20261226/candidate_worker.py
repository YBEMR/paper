"""Slim and Three run serially on their paired Exact worker's CPU."""
import sys,os
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from protocol_three import SLIM,ROOT,d,cases,dim,save,order
sys.path.insert(0,str(ROOT))
# Preload the intended warm-up driver before batch prepends another run.py.
sys.path.insert(0,str(d.F))
import run
assert Path(run.__file__)==d.F/"run.py"
sys.path[:0]=[str(ROOT),str(SLIM)]
import timed
from timed import slim,cm,warm
import three
assert Path(timed.__file__)==SLIM/'timed.py' and Path(three.__file__)==ROOT/'three.py'
assert three.cm is slim.cm is cm
k,cpu=map(int,sys.argv[1:3])
assert os.sched_getaffinity(0)=={cpu}
warm(k)
w=next(t for t in cases if dim(t)==k and len(cases[t]['counts'])==2)
for fn in [three.solve,lambda c:slim.solve(c,'Guard')]:
    fn(cases[w])
print('ready',flush=True)
for line in sys.stdin:
    t,r,a=line.split();r=int(r)
    assert dim(t)==k and a in ('Slim','Three')
    row,plans,cert=three.solve(cases[t]) if a=='Three' else slim.solve(cases[t],'Guard')
    save(t,a,r,cpu,row,plans,cert,cm.serial)
    print('ok',t,a,flush=True)
assert not save.cache
