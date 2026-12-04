"""Orthogonal steady controls and bounded electrical attribution comparisons."""
from itertools import product
import numpy as np
from models import Electric, OUT, REG, nx, step_metrics
from study import CROSS, Grid, PAIRS, capacity_for_ratio, csv_save, json_save

def main():
    rows=[]
    for pair in (PAIRS[0],CROSS):
        el=Electric("MAXN",pair)
        cap=capacity_for_ratio(el,(2,3))
        for counts in sorted({(24,16),(40,60),(2*int(.78*cap),3*int(.78*cap))}):
            grid=Grid(el,counts,"joint")
            if not len(grid.q):
                continue
            for r,ext,ambient in product(REG["heat_transfer"],REG["external_K_W"],REG["ambient_C"]):
                net=nx("enhanced",transfer=r,half=.55,external=ext)
                e,t,h,_,roles = grid.selectors(net,el,ambient,"freq")
                low,cool=roles["minimum"],roles["coolest"]
                for limit in REG["limit_C"]:
                    safe=np.flatnonzero(np.all(t<=net.limits(limit),axis=1))
                    best=safe[e[safe].argmin()] if len(safe) else None
                    rows.append(dict(pair=" / ".join(pair),a=counts[0],b=counts[1],r_K_W=r,external_K_W=ext,
                         ambient_C=ambient,limit_C=limit,candidates=len(e),safe=len(safe),
                         minimum_W=e[low],minimum_hot_C=h[low],minimum_safe=bool(np.all(t[low]<=net.limits(limit))),
                         coolest_W=e[cool],coolest_hot_C=h[cool],safe_best_W=e[best] if best is not None else None,
                         theta_top=net.package_top))
    csv_save("steady_sensitivity.csv",rows)
    capacity=[]
    for mode,pair in product(REG["modes"],PAIRS):
        base=Electric(mode,pair)
        extra=Electric(mode,pair,fallback=True)
        for ratio in ((2,3),(1,1)):
            capacity.append(dict(mode=mode,pair=" / ".join(pair),a_ratio=ratio[0],b_ratio=ratio[1],
                            ideal=capacity_for_ratio(base,ratio),sensitivity=capacity_for_ratio(extra,ratio)))
    csv_save("fallback_capacity.csv",capacity)
    cooling=[]
    networks=[nx("local_sink",transfer=1.55),nx("local_dominant",transfer=1.55)]
    for net in networks:
        uniform=np.array([1/3,1/3,1/3,0.])
        t=net.steady(uniform,0.,0.)
        share=float(t[:3]@net.g.sum(1)[:3])
        assert net.name!="local_dominant" or share>.5
        for pair,counts in ((PAIRS[0],(40,60)),(CROSS,(28,42))):
            el=Electric("MAXN",pair)
            g=Grid(el,counts,"joint")
            e,degree,hot,_,choice=g.selectors(net,el,50,"freq")
            i=choice["minimum"]
            cooling.append(dict(net=net.name,pair=" / ".join(pair),a=counts[0],b=counts[1],
                                local_ambient_heat_fraction=share,minimum_W=e[i],hot_C=hot[i],
                                safe97=int(np.all(degree<=net.limits(97),axis=1).sum()),candidates=len(hot),
                                **step_metrics(net)))
    csv_save("local_cooling.csv",cooling)
    json_save("local_cooling_models.json",[dict(id=n.name,nodes=n.nodes,G_W_K=n.g.tolist(),C_J_K=n.c.tolist(),
                                               injection=n.injection.tolist()) for n in networks])
    print("Steady sensitivity",len(rows),"fallback bounds",len(capacity),flush=True)

if __name__=="__main__":
    OUT.mkdir(exist_ok=True)
    main()
