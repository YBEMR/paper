"""Warm quota-kernel comparison by legal clock pair before phase replay."""
import json
import sys
from itertools import product
from time import perf_counter

from runner import study, source_variant


def run(tag):
    from synthesis.worker import x,np
    import four
    from numba import njit
    c=study.condition(tag)
    count=tuple(c["counts"][0]); n=np.asarray(count)
    fourdim=len(count)==4
    if fourdim:
        four.activate(c["profile"])
        jobs,_=four.workload([count],1,c["deadline_ms"]*10,c["tail_ms"]*10)
        full=njit(source_variant(four.bounded_frontier.py_func,[
            ("for e in (lo,hi,max(lo,min(hi,mid)),max(lo,min(hi,mid+1))):","for e in range(lo,hi+1):")]))
        analytic=four.bounded_frontier
    else:
        from formal import workload
        jobs,_=workload([count],1,c["deadline_ms"]*10,c["tail_ms"]*10)
    pairs=[]
    for g,d in product(range(8),range(8,12)):
        box=x.deadline_box(jobs,g,d,x.px.dur)
        if box is not None:
            pairs.append((g,d,tuple(box[:2])))

    def compute(g,d,bounds,fast):
        if fourdim:
            fn=analytic if fast else full
            kept=set()
            lo,hi=map(np.asarray,bounds)
            for cap in x.CAP:
                kept.update(tuple(map(int,q)) for q in fn(n,g,d,cap,x.px.dur,x.px.inc,lo,hi) if q[0]>=0)
            return kept
        return x.quotas(count,g,d,fast,bounds)

    for g,d,b in pairs:
        for flag in (True,False): compute(g,d,b,flag)
    rows=[]
    for i,(g,d,b) in enumerate(pairs):
        values={};times={}
        for flag in (bool(i%2),not bool(i%2)):
            t=perf_counter()
            for _ in range(3): out=compute(g,d,b,flag)
            times[flag]=(perf_counter()-t)/3
            values[flag]=out
        rows.append(dict(tag=tag,g=g,d=d,analytic_count=len(values[True]),integer_count=len(values[False]),
                         equal=values[True]==values[False],analytic_s=times[True],integer_s=times[False],
                         analytic_only=sorted(values[True]-values[False]),integer_only=sorted(values[False]-values[True])))
    return rows


if __name__=="__main__":
    print(json.dumps(run(sys.argv[1]),allow_nan=False))
