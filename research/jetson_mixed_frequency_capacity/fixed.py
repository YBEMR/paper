"""Complete fixed-frequency boundary checks with mean heat and energy pruning."""
from itertools import product
from time import perf_counter
import numpy as np

from base import C, R, REG, MODELS, NODES, cert, demand, frozen, gpu_kernel_floor, period, table, write


def scan(physics):
    reg = REG["fixed_rates"]
    rates = sorted([*reg["anchors"],*range(reg["start"],reg["end"]+1,reg["step"])])
    rows, witnesses = [], []
    upper = {m:C.upper(.5,p) for m,p in physics.items()}
    floors={m:gpu_kernel_floor(p,1) for m,p in physics.items()}
    for rate in rates:
        n=demand(rate)
        raw = {f:C.candidates(n,physics,f) for f in (0,1)}
        for m,f in product(MODELS,(0,1)):
            t0=perf_counter()
            p=physics[m]
            quotas,_,ref,_,delay,tail = raw[f]
            duty=(np.asarray(n)-quotas) @ C.RUN[:,f]
            valid=np.flatnonzero((delay<=R.DEADLINE)&(tail<=R.W))
            base=R.background(f)
            beta_duty=p.beta[f+1]*duty
            mean=np.broadcast_to(base,(len(quotas),8)).copy()
            mean[:,0]+=np.asarray(n)@C.CPU
            mean[:,1]+=duty*R.GPU_ACTIVE[f]
            mean[:,2]+=(quotas@C.RUN[:,2])*R.E["dla0_increment_W"]
            floor=(p.dc[0]@base)[1]+(mean-base)@floors[m]
            denominator=1-beta_duty*floors[m][1]
            assert np.all(denominator>0)
            feedback=beta_duty*floor/denominator
            mean[:,1]+=feedback
            lb=ref+feedback
            avg=(mean@p.dc[0][NODES].T+R.TEMP).max(axis=1)
            order=valid[np.argsort(lb[valid],kind="stable")]
            safe=ordinary=None
            walk=avg_prune=energy_prune=uncertain=0
            unsure_lb=None
            skip=rate>upper[m]+1e-8
            for i in ([] if skip else order):
                need1=ordinary is None or lb[i]<ordinary["full_J"]-1e-9
                need2=avg[i]<=80+1e-9 and (safe is None or lb[i]<safe["full_J"]-1e-9)
                if not (need1 or need2):
                    if avg[i]>80+1e-9:
                        avg_prune+=1
                    else:
                        energy_prune+=1
                    continue
                action=(f,*map(int,quotas[i]))
                plan,actual=C.plan(n,action,f)
                assert plan is not None and abs(actual-delay[i]*C.TICK_MS)<1e-8
                item=period(p,plan)
                proof=cert(item)
                assert proof["full_J"]+1e-8>=lb[i] and proof["peak_lo_C"]+1e-8>=avg[i]
                walk+=1
                if proof["status"]=="unresolved":
                    uncertain+=1
                    unsure_lb=lb[i] if unsure_lb is None else min(unsure_lb,lb[i])
                record={"model":m,"rate":rate,"action":action,"plan_sha":plan.digest,
                        "latency_ms":actual,"steady_C":(item.steady+R.TEMP).tolist(),
                        "spectral_radius":item.rho,"ref_J":ref[i],"energy_lower_J":lb[i],
                        "mean_lower_C":avg[i],**proof}
                if ordinary is None or proof["full_J"]<ordinary["full_J"]:
                    ordinary=record
                if proof["status"]=="safe" and (safe is None or proof["full_J"]<safe["full_J"]):
                    safe=record
            result="excluded_by_prior_upper" if skip else "feasible" if safe else (
                    "temperature_unresolved" if uncertain else "proven_infeasible_fixed_family")
            if not skip:
                assert len(valid)==walk+avg_prune+energy_prune
            rows.append({"model":m,"rate":rate,"f":f,"original_upper_rps":upper[m],
                         "integer_quotas":(n[0]+1)*(n[1]+1),"resource_pass":len(quotas),
                         "timing_pass":len(valid),"mean_pass":int((avg[valid]<=80+1e-9).sum()),
                         "event_walks":walk,"pruned_mean":avg_prune,"pruned_energy":energy_prune,
                         "unresolved_walks":uncertain,"status":result,
                         "energy_min_J":ordinary["full_J"] if ordinary else None,
                         "ordinary_status":ordinary["status"] if ordinary else None,
                         "safe_energy_J":safe["full_J"] if safe else None,
                         "safe_optimum_proven":bool(safe and (unsure_lb is None or safe["full_J"]<=unsure_lb+1e-9)),
                         "wall_s":perf_counter()-t0})
            for category, record in [("ordinary",ordinary),("safe",safe)]:
                if record:
                    witnesses.append(record | {"category":category})
        print("fixed",rate,[r["status"] for r in rows[-8:]],flush=True)
        table("fixed_exact.csv",rows)
        write("fixed_exact_witnesses.json.gz",witnesses)


if __name__=="__main__":
    models,_,hashes=frozen()
    write("frozen_inputs.json",hashes)
    scan(models)
