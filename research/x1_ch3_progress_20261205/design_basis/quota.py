"""Quota, phase and template controls using the same device durations and request calendar."""
from functools import lru_cache
from numba import njit


def controls(arm, apply, variant):
    from synthesis.worker import x
    import four
    if arm == "Integer":
        # Two-class enumeration includes every integer in the deadline/capacity box.
        apply(x,"quotas",variant(x.quotas,[("if analytic:","if False:")]))
        # Enumerate the entire fourth coordinate after the same three outer loops.
        apply(four,"bounded_frontier",njit(variant(four.bounded_frontier.py_func,[
            ("for e in (lo,hi,max(lo,min(hi,mid)),max(lo,min(hi,mid+1))):","for e in range(lo,hi+1):")])) )
        return

    selection={"EnergyOnly":"energy_order[:3]","LoadOnly":"load_order[:2]",
               "Quota11":"(energy_order[0],load_order[0])"}[arm]
    apply(x,"quotas",variant(x.quotas,[("selected=(energy_order[0],load_order[0]) if endpoints else (*energy_order[:3],*load_order[:2])",
                                       f"selected={selection}")]))
    if arm!="Quota11":
        idx=0 if arm=="EnergyOnly" else 1
        build=variant(four.integer_pool.__wrapped__,[("px.inc,lower,upper):",f"px.inc,lower,upper)[{idx}:{idx+1}]:")])
        apply(four,"integer_pool",lru_cache(None)(build))


def templates(arm, apply, variant):
    from synthesis.worker import formal, x, np
    import evaluate, four
    def cached(obj, replacements, **values):
        return lru_cache(None)(variant(obj.__wrapped__,replacements,**values))

    if arm.startswith("Phase"):
        if arm=="PhaseZero":
            p2="[(0,0)]";p4="[(0,0,0,0)]";denom=2
        elif arm=="PhaseAligned":
            p2="[(0,0),(a//2,b//2)]";p4="[(0,0,0,0),(1,1,1,1)]";denom=2
        else:
            p2="[(0,0),(a//4,b//4),(a//2,b//2),(3*a//4,3*b//4)]"
            p4="[(0,0,0,0),(1,1,1,1),(2,2,2,2),(3,3,3,3)]";denom=4
        apply(formal,"menu",cached(formal.menu,[("[(0,0),(a//2,b//2),(0,b//2),(a//2,0)]",p2)]))
        apply(four,"menu",cached(four.menu,[
            ("[(0,0,0,0),(1,1,1,1),(0,1,0,1),(1,0,1,0)]",p4),
            ("n*np.asarray(m)//2",f"n*np.asarray(m)//{denom}")]))
        return
    seconds=int(arm.removeprefix("Template").removesuffix("s"))
    scale=seconds
    base=50000
    def indices(j):
        ix=np.empty(len(j),int)
        blocks=(j[:,0]//base)*10+(j[:,0]%base)//(seconds*10000)
        for k in np.unique(j[:,1]):
            mask=j[:,1]==k
            sizes=np.unique(blocks[mask],return_counts=True)[1]
            ix[mask]=np.arange(mask.sum())-np.repeat(np.cumsum(sizes)-sizes,sizes)
        return ix
    apply(x,"CAP",tuple(seconds*v for v in x.CAP))
    apply(x,"release_index",indices)
    apply(four,"indices",indices)
    apply(formal,"menu",cached(formal.menu,[
        ("workload([count],1,deadline,tail)",f"workload([count],{seconds},deadline,tail)"),
        ("a,b=count","count=tuple(SCALE*n for n in count)\n    a,b=count")],SCALE=scale))
    apply(four,"menu",cached(four.menu,[
        ("workload([count],1,dl,tail)",f"workload([count],{seconds},dl,tail)"),
        ("n=np.asarray(count)","count=tuple(SCALE*n for n in count)\n    n=np.asarray(count)")],SCALE=scale,indices=indices))

    def normalized(original):
        def average(recipe):
            power,slope=original(recipe)
            g,d=recipe[:2]
            p0=np.array([.6,x.px.idle[g],x.px.idle[d],.3,.85,0,0,0])
            b0=np.array([.004,x.px.ib[g],x.px.ib[d],0,0,0,0,0])
            return p0+(power-p0)/scale,b0+(slope-b0)/scale
        return average
    apply(evaluate,"average",normalized(evaluate.average))
    apply(four,"average",normalized(four.average))
