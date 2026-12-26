"""Test prefix kernel against a slow full-sequence implementation and the old backend."""
from pathlib import Path
import random,sys,inspect
sys.path.insert(0,str(Path(__file__).resolve().parent))
from protocol_menu import ROOT,d,THREE,SLIM
sys.path.insert(0,str(d.F))
import run
sys.path[:0]=[str(ROOT),str(THREE),str(SLIM)]
import timed,three,unified
from method import np

def slow(j,dur,cl):
    state={(5*int(cl[0]!=7),5*int(cl[1]!=11)):[]}
    edges=0
    for i,(_,k,due,_,ready) in enumerate(j.tolist(),1):
        choices={}
        for pair,path in state.items():
            for dev,f in enumerate((7,11)):
                edge=list(pair)
                edges+=1
                edge[dev]=max(ready,edge[dev])+dur[k][f]
                if edge[dev]+2<=due:choices.setdefault(tuple(edge),path+[f])
        front=[x for x in choices if not any(x!=y and x[0]>=y[0] and x[1]>=y[1] for y in choices)]
        state={x:choices[x] for x in sorted(front,key=lambda a:(max(a),a))[:2]}
        if not state:break
    return list(state.values()),edges,i

def check():
    # The only changes to solve() must be the generation and lookup of the
    # explicit assignments. Check the backend against the frozen source.
    x=inspect.getsource(three.solve)
    x=x.replace("    @lru_cache(None)","    extra={}\n    row['prefix']=[]\n    @lru_cache(None)")
    x=x.replace('return build_menu(n,dl,tail)',"return generate(n,dl,tail,extra,row['prefix'])")
    x=x.replace('q:local.modes(z,ix,q)','q:extra[q] if q in extra else local.modes(z,ix,q)')
    assert inspect.getsource(unified.solve)==x
    assert unified.screen is three.screen and unified.ScoreOnly is three.ScoreOnly
    rng=random.Random(20261226)
    for k in (2,4):
        for t in range(512):
            dur=np.array([[rng.randint(2,65) for _ in range(12)] for _ in range(k)],dtype=np.int64)
            if t%5==0:dur[:,11]=dur[:,7]
            cl=np.array([rng.choice([0,7]),rng.choice([8,11])])
            ready=0
            jobs=[]
            for _ in range(rng.randint(1,90)):
                ready+=rng.randint(3,45)
                jobs.append((ready-3,rng.randrange(k),ready+rng.randint(24,180),ready-3,ready))
            j=np.array(jobs,dtype=np.int64)
            expected=slow(j,dur.tolist(),cl)
            result,n,depth=unified.prefixes(j,dur,cl)
            assert expected==(result.tolist(),n,depth) and n<=4*len(j)
    print('PASS fixed backend and 1024 synthetic prefix checks')
if __name__=='__main__':check()
