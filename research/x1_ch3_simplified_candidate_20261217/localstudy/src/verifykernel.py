from pathlib import Path
import sys
R=Path(__file__).resolve().parents[1];P=R.parent/'pilot'
sys.path[:0]=list(map(str,[R/'src',P,P.parent/'.pythonlibs']))
from algorithm.algorithm import _worker,registered_cases
e=_worker()
import numpy as np,local,platform_four
from fastkernel import scan4
from joint_plant import set_electrical
set_electrical(e.x.VAR['P0-S-E0'])
platform_four.activate('central')
caps=np.array(local.CAPS)
def check(*args):
    x=local.scan(*args);y=scan4(*args)
    for i,(a,b) in enumerate(zip(x,y)):
        assert np.array_equal(a,b), (i,a,b,args)
rng=np.random.default_rng(221231)
for trial in range(2000):
    n=rng.integers(0,10,size=4)
    low=rng.integers(0,n+1);high=rng.integers(low,n+1)
    dur=rng.integers(1,4000,size=(4,2))
    inc=rng.random(size=(4,2)) if trial%2==0 else rng.integers(1,5,size=(4,2))/64
    check(n,0,1,low,high,dur,inc,caps,1,1)
print("2000 random complete",flush=True)
cases=registered_cases()
total=0
for name,k in [('balanced_idle',0),('balanced_idle',1),('four_mix_8',0),('four_mix_8',1),('peak',1)]:
    c=cases[name];n=tuple(c['counts'][k]);ctx=local.context(n,10*c['deadline_ms'],10*c['tail_ms'])
    for g,d in local.PAIRS:
        box=local.x.deadline_box(ctx[0],g,d,local.px.dur)
        if box is None:continue
        check(np.array(n),g,d,np.array(box[0]),np.array(box[1]),local.px.dur,local.px.inc,caps,1,1);total+=1
print("real vectors",total)
