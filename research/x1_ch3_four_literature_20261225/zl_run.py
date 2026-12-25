"""Use the archived driver on two scenes. Repeat its prefix logic on eight."""
import os,sys,random,time
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from harness import v,m,np,cm,px,setup,solve,rv
import zl

def expanded(arm,c,j,H,cl,plant,ini,px):
    S=len(c['counts'])
    edges=np.arange(1,S)*c['scene_s']*10000
    ns=np.r_[0,np.searchsorted(j[:,0],edges),len(j)]
    assert np.array_equal(j[ns[1:-1],0],edges)
    zscore=np.exp(np.mean(np.log(px.inc/np.exp(np.mean(np.log(px.inc),axis=1))[:,None]),axis=0))
    R=np.repeat(np.diag(np.linalg.inv(plant.K))[1:3],[8,4])
    def cost(t):
        return px.inc+plant.beta*(px.bs-px.ib)*px.dur/10000*np.repeat(t[1:3],[8,4])
    base=cost(ini)
    seen={}
    start=time.perf_counter()
    for rho in zl.x.REG['rho_'+arm.lower()]:
        for adj in ([False,True] if arm=='Li' else [False]):
            if time.perf_counter()-start>=600:
                yield None,dict(why='budget')
                return
            costs=np.stack([base]*S)
            prev=None
            for s in (range(1,S+1) if arm=='Li' else [S]):
                scores=np.broadcast_to(zscore,costs.shape).copy() if arm=='Zhou' else costs*R
                p,fail=zl.schedule(j,H,cl,scores if rho else costs,float(rho),px.dur,ns[:s+1],adj,costs)
                if prev is not None:assert np.array_equal(prev,p[:len(prev)])
                if fail>=0 or s==S:break
                prev=p[:ns[s]]
                key=prev.tobytes()
                if key not in seen:
                    t,u,en,sw=zl.ledger(j[:ns[s]],prev,H,cl)
                    edge=edges[s-1]
                    i=np.searchsorted(t,edge)
                    L=(np.r_[t[:i],edge],u[:i],en,sw)
                    _,trace=zl.certification.evaluate(c['plant'],L,ini,c['limit_C'])
                    seen[key]=trace[-1]
                costs[s]=cost(seen[key])
            yield (p if fail<0 else None),dict(why='deadline' if fail>=0 else None,index=fail,rho=rho,adjust=adj)

def generate(t,c,j,H,cl,pl,ini,trial):
    f=zl.candidates if len(c['counts'])==2 else expanded
    yield from f(arm,c,j,H,cl,pl,ini,px)

def compare(k):
    for i in (1,2,3):
        c=v.cases[f'N{k}_120_35_{i:02d}']
        pl,cl,ini,j,H=m.prepare(c)
        for a in ('Zhou','Li'):
            args=(a,c,j,H,cl,pl,ini,px)
            golden=list(zl.candidates(*args))
            expanded_rows=list(expanded(*args))
            assert golden and len(golden)==len(expanded_rows)
            for (p,x),(q,y) in zip(golden,expanded_rows):
                assert x==y and np.array_equal(p,q)
            print('dual scene parity',c['id'],a,len(golden),flush=True)

if __name__=='__main__':
    k=int(sys.argv[1])
    setup(k)
    compare(k)
    tags=sorted(t for t,c in v.cases.items()if len(c['counts'][0])==k)
    rng=random.Random(9471+k)
    rng.shuffle(tags)
    for i,t in enumerate(tags,1):
        for arm in rng.sample(['Li','Zhou'],2):
            if v.path(arm,t).exists():continue
            print(i,t,arm,*solve(t,arm,generate),flush=True)
