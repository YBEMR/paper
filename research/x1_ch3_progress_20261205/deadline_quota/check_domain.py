"""Exhaustive checks of the individual eligibility projection and the analytic optima."""
import itertools
import json
from run import HERE,four,x,formal
from platform_four import np,px,activate

def individual():
    # Exact fit, a CPU queuing delay, GPU-only, DLA-only, and neither engine.
    dur=np.array([[5,7],[8,5]])
    for n in itertools.product(range(3,10),repeat=3):
        kinds=np.array([0,1,0]);rel=np.array([0,0,3]);ready=np.array([3,6,9])
        j=np.c_[rel,kinds,ready+2+n,ready-3,ready]
        box=x.deadline_box(j,0,1,dur)
        valid=set()
        for dev in itertools.product((0,1),repeat=3):
            route=np.asarray(dev)
            if np.all(ready+dur[kinds,route]+2<=j[:,2]):
                valid.add(tuple(np.bincount(kinds[route==1],minlength=2)))
        if box is None:assert not valid
        else:
            low,high,_=box
            assert valid==set(itertools.product(*(range(l,h+1) for l,h in zip(low,high))))
    return 7**3

def two():
    checks=0
    for count,dl in itertools.product(((49,41),(73,67),(52,43)),(180,250,350)):
        j,_=formal.workload([count],1,dl,400)
        for g,d in itertools.product(range(8),range(8,12)):
            b=x.deadline_box(j,g,d,px.dur)
            if b is None:continue
            assert x.quotas(count,g,d,True,b[:2])==x.quotas(count,g,d,False,b[:2])
            checks+=1
    return checks

def four_dim():
    activate("central")
    n=np.array([4,3,5,2],np.int64)
    box=np.array(list(itertools.product(*(range(k+1) for k in n))))
    checks=0
    for g,d,cap in itertools.product(range(8),range(8,12),(450,750,1100,1500)):
        G=(n-box)@px.dur[:,g];D=box@px.dur[:,d]
        load=np.maximum(G,D)
        energy=(n-box)@px.inc[:,g]+box@px.inc[:,d]
        for lo,hi in [(0*n,n),(np.array([2,0,1,0]),np.array([4,0,4,1])),(n,n)]:
            good=((box>=lo)&(box<=hi)).all(axis=1)&(load<=cap)
            sol=four.frontier(n,g,d,cap,px.dur,px.inc,lo,hi)
            if not good.any():assert (sol==-1).all()
            else:
                for k,q in enumerate(sol):
                    i=np.where((box==q).all(axis=1))[0][0];assert good[i]
                    if k==0:assert abs(energy[i]-energy[good].min())<1e-10
                    else:assert load[i]==load[good].min() and abs(energy[i]-energy[good&(load==load[i])].min())<1e-10
            checks+=1
    return checks

def restricted_first_coordinate():
    # Cover interior and singleton first-coordinate intervals in the exhaustive oracle.
    count=(49,41)
    for bounds in [((7,3),(29,24)),((19,14),(19,14))]:
        analytic=x.quotas(count,7,11,True,bounds)
        assert analytic and analytic==x.quotas(count,7,11,False,bounds)
    return 2

if __name__=="__main__":
    results=dict(individual_projection=individual(),two_shortlist_vs_full=two(),
                 two_restricted_first_coordinate=restricted_first_coordinate(),four_frontier_vs_full=four_dim())
    (HERE/"domain_checks.json").write_text(json.dumps(results,indent=2),encoding="utf8")
    print(results)
