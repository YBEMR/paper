"""Small, synthetic unit tests of per-device radius clipping and transition costs.
The utility function is the device cost estimate, not the final electrothermal objective.
"""
import os,sys,ast,hashlib,itertools,random,math
from pathlib import Path
sys.path[:0]=[str(Path(__file__).resolve().parent),os.environ['X1_LIBS']]
import numpy as np
from numba import njit
from protocol import RADII

def kernel():
    p=Path(os.environ["FAST_ROOT"])/"research/x1_ch4_lean_holdout_20261227/reduced.py"
    assert hashlib.sha256(p.read_bytes()).hexdigest()=="a1a5f07ed466a5c26709c8e6b0fdc4225f77f6525c8bea9ded6cd905f02f7020"
    module=ast.parse(p.read_text())
    module.body=[n for n in module.body if isinstance(n,ast.FunctionDef) and n.name=="solve"]
    assert len(module.body)==1
    scope=dict(np=np,njit=njit)
    exec(compile(module,str(p),"exec"),scope)
    return scope["solve"]

def test():
    dp=kernel()
    rng=random.Random(2812026)
    count=0
    for lo,hi in ((0,8),(8,12)):
        for idx in range(16):
            n=1 if idx<2 else 2 if idx<14 else 3
            kinds=np.arange(n,dtype=np.int64)
            dur=np.array([[2+rng.randrange(3) for _ in range(12)] for k in kinds],np.int64)
            idle=np.array([rng.uniform(.5,1.4) for _ in range(12)])
            act=np.array([[rng.uniform(2.,6.) for _ in range(12)] for k in kinds])
            entry=rng.randrange(lo,hi)
            ini=[(lo,hi-1,rng.randrange(lo,hi))[(idx+i)%3] for i in range(n)]
            plan=np.array([(f,6+9*i,6+9*i+dur[i,f]) for i,f in enumerate(ini)],np.int64)
            ready=plan[:,1].copy()-1
            dead=plan[:,2].copy()+3
            H=int(dead[-1])+2
            forbidden=np.zeros(H+1,np.bool_)
            for k in kinds:
                if (k+idx)%2: forbidden[plan[k,2]-1]=True
            def price(seq):
                finish=0;freq=entry;cost=0.
                for i,(f,s,t) in enumerate(seq):
                    if s<finish+5*(f!=freq):return math.inf
                    cost+=(s-finish)*idle[freq]/10000+.000375*(f!=freq)
                    cost+=(t-s)*(idle[f]+act[i,f])/10000
                    freq=f;finish=t
                return cost+(H-finish)*idle[freq]/10000
            prev=math.inf
            for radius in RADII.values():
                cand=[[(f,s,s+int(dur[i,f])) for f in range(lo,hi) if abs(f-ini[i])<=radius
                       for s in range(int(ready[i]),int(dead[i])-int(dur[i,f])-1)
                       if not forbidden[s+int(dur[i,f])]] for i in kinds]
                best=min(map(price,itertools.product(*cand)))
                plan_out,full,slots=dp(kinds,ready,dead,entry,H,lo,hi,forbidden,dur,idle,act,plan,radius,1,False)
                chosen=plan_out.tolist()
                assert all(tuple(chosen[i]) in cand[i] for i in kinds)
                assert abs(price(chosen)-best)<1e-12 and best<=prev+1e-12
                assert 0<slots<=full and (radius<hi-lo-1 or slots==full)
                count+=1;prev=best
    print("PASS",count,"device problems against direct enumeration")
if __name__=="__main__":test()
