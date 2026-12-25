"""Isolated Bridge process, stays on the same CPU as its paired Exact worker."""
import sys,os,time
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import pairdata as d
sys.path[:0]=[str(d.B),str(d.F)]
import batch as b,joiner,run
from method import s,e,cm
assert Path(joiner.__file__)==d.B/'joiner.py'
assert Path(s.__file__)==d.O/'solver.py'
assert Path(e.__file__)==d.S/'support/engine.py'
assert Path(e.st.__file__)==d.S/'support/exact/localstudy/src/standalone.py'
assert b.OLD==d.O and b.origin.UP==d.S
k=int(sys.argv[1])
run.warm(k)
print('ready',flush=True)
for line in sys.stdin:
    t,i=line.split()
    c=d.cases[t]
    assert len(c['counts'][0])==k
    r,p,z=joiner.solve(c,'Guard')
    assert len(r['initial'])==len(r['after'])<=4 and len(z)<=8 and r['checks']<=384
    d.save(t,int(i),'Bridge',r,p,z,cm.serial)
    print('ok '+t,flush=True)
