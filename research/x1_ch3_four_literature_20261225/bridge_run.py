"""Rerun the frozen Guard combination, isolated from literature imports."""
import sys,os,time,random
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import inputs as v
sys.path[:0]=[str(v.d.B),str(v.d.F)]
import batch as b,joiner,run
from method import s,e,cm
assert Path(joiner.__file__)==v.d.B/'joiner.py'
assert Path(s.__file__)==v.d.O/'solver.py'
assert Path(e.__file__)==v.d.S/'support/engine.py'
assert Path(e.st.__file__)==v.d.S/'support/exact/localstudy/src/standalone.py'
assert b.OLD==v.d.O and b.origin.UP==v.d.S
k=int(sys.argv[1])
v.W.mkdir(parents=True,exist_ok=True)
run.warm(k)
tags=sorted(t for t,c in v.cases.items() if len(c['counts'][0])==k and not v.path('Bridge',t).exists())
random.Random(1314+k).shuffle(tags)
for i,t in enumerate(tags,1):
    c=v.cases[t]
    r,p,z=joiner.solve(c,'Guard')
    assert len(r['initial'])==len(r['after'])<=4 and len(z)<=8 and r['checks']<=384
    rec=dict(arm='Bridge',trial=0,tag=t,row=r,**{x:r[x]for x in ['jobs','winner','status','inlet','cpu','wall']},
             plans=p,cert=z,proof=r.get('proof'))
    v.save('Bridge',t,rec,cm.serial)
    print(i,t,r['status'],round(r['cpu'],4),flush=True)
