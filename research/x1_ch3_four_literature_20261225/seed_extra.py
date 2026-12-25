"""Accelerate additional seeded controls. Use a tighter safe derivative bound.
The GA, fitness function, search trace format and final X1 evaluation are unchanged.
"""
from pathlib import Path
import sys,random
sys.path.insert(0,str(Path(__file__).resolve().parent))
import yao as y,ga_energy as g
from harness import v,solve,setup,np
class Tight(g.Scorer):
    def add(self,q):
        super().add(q)
        # For z' = A z + b, z'(t) = exp(tA) z'(0). The logarithmic
        # infinity norm bounds this expression. A is Metzler and its maximum
        # row sum is bounded by max(beta_i / C_i) on these X1 profiles.
        dt=q//65536
        slot=self.mats[self.filled-1]
        code=q%65536
        slope=[.004,0.,0.,0.,0.,0.,0.,0.]
        for u,k in [(1,2),(2,9)]:
            action,f=divmod((code>>k)&127,12)
            slope[u]=g.px.bs[action-2,f] if action>=2 else g.px.ib[f]
        A=(np.diag(self.pl.beta*np.array(slope))-self.pl.K)/self.pl.C[:,None]
        assert np.min(A-np.diag(np.diag(A)))>=0
        slot[10:,:9]*=np.exp(dt/10000.*(max(0.,max(A.sum(axis=1)))+1e-10-np.linalg.norm(A,np.inf)))

def generate(*args):
    for p,r in y.generate(*args):
        yield p,dict(r,envelope='lognorm')

def main(k):
    g.Scorer=Tight
    y.use_seed=True
    setup(k)
    y.warm(k)
    tags=sorted(t for t,c in v.cases.items() if len(c['counts'][0])==k)
    random.Random(3174+k).shuffle(tags)
    for i in range(len(tags)-1,-1,-1):
        t=tags[i]
        if v.path('YaoSeed',t).exists():continue
        if '--back' in sys.argv and sum(not v.path('YaoSeed',q).exists() for q in tags[:i])<4:break
        print(i+1,t,*solve(t,'YaoSeed',generate),flush=True)
if __name__=='__main__':main(int(sys.argv[1]))
