"""Exact two-request discrete search on a declared restricted completion domain."""
from itertools import product
import json
from time import perf_counter
from runner import study


def run(tag,stride=10):
    from synthesis.worker import formal,x,np
    from limits import evaluator
    c=study.condition(tag)
    plant,entry,ini,h,full,_=formal.setup(c)
    assert h["safe"]
    j=np.asarray(full[:2])
    H=int(max(j[:,2]))
    evaluate=evaluator(x.cm.evaluate,x.px,c["limit_C"])

    def objective(p):
        L=x.cm.ledger(j,p,H,entry)
        cert,trace=evaluate(c["plant"],L,ini)
        return cert,L,trace

    # The finite comparison domain is all twelve clocks, either device order,
    # and absolute completions divisible by stride. Native service and switch
    # ticks, release times, deadline and the continuous certificate are unchanged.
    domain=[]
    for r,k,d,pre,ready in j:
        domain.append([(f,e-int(x.px.dur[k,f]),e) for f in range(12)
                       for e in range(int(ready)+int(x.px.dur[k,f]),int(d)-1)
                       if e%stride==0])
    started=perf_counter()
    all_best=None
    maps={}
    feasible=safe=0
    for a,b in product(*domain):
        if abs(a[2]-b[2])<2:
            continue
        legal=True
        for u in range(2):
            previous=int(entry[u]);end=0
            for f,s,e in sorted((q for q in (a,b) if int(q[0]>=8)==u),key=lambda q:q[1]):
                legal &= s>=end+5*(f!=previous)
                previous,end=f,e
        if not legal:
            continue
        p=np.array([a,b])
        x.cm.validate(j,p,H,entry)
        cert,_,_=objective(p)
        feasible+=1
        if not cert["safe"]:
            continue
        safe+=1
        identity=tuple(int(q[0]>=8) for q in (a,b))
        key=(cert["J"],x.schedule_hash(p))
        if all_best is None or key<all_best[0]:
            all_best=(key,p.tolist())
        if identity not in maps or key<maps[identity][0]:
            maps[identity]=(key,p.tolist())
    exact_time=perf_counter()-started
    started=perf_counter()
    # Independently choose one clock per device with the native reference
    # coarse objective. Compare mapped optima and a same-mapping native sweep.
    coarse=[]
    for g,d in product(range(8),range(8,12)):
        for flags in product((0,1),repeat=2):
            p,ok=x.cm.replay(j,np.array([d if flag else g for flag in flags]),H,entry)
            if ok:
                cert,L,trace=objective(p)
                if cert["safe"]:
                    coarse.append((L[2],x.schedule_hash(p),flags,p,cert,L,trace))
    _,_,flags,p,cert,L,trace=min(coarse,key=lambda v:v[:2])
    q=x.retime(j,p,H,entry,L,trace*plant.beta)
    qcert,_,_=objective(q)
    end=min(qcert["J"],cert["J"]) if qcert["safe"] else cert["J"]
    return dict(tag=tag,tick_ms=.1,completion_stride_ticks=stride,requests=len(j),H_ticks=H,jobs=j.tolist(),
        jobs_hash=x.schedule_hash(j),initial=ini.tolist(),feasible=feasible,safe=safe,grid_exact_J=all_best[0][0],
        exact_plan=all_best[1],fixed_mapping_grid_J=maps[flags][0][0] if flags in maps else None,
        seed_J=cert["J"],native_sweep_J=end,seed_plan=p.tolist(),sweep_plan=q.tolist(),
        exact_s=exact_time,coarse_and_sweep_s=perf_counter()-started)


if __name__=="__main__":
    import sys
    print(json.dumps(run(sys.argv[1],int(sys.argv[2]) if len(sys.argv)>2 else 10),allow_nan=False))
