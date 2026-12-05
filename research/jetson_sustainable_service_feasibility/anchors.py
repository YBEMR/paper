"""Exhaustive energy minima on the registered anchor rates, with sound pruning."""
import numpy as np

from core import (Cycle, REG, R, RUN, TICK_MS, candidates, counts, csv_write,
                  frozen, peak, periodic, plan, write)


def anchors(physics):
    table, records = [], []
    for rate in REG["anchor_rates"]:
        demand = counts(rate, REG["finite_mix_pct"])
        deadline = REG["finite_deadline_ms"]
        raw = {f: candidates(demand,physics,f) for f in range(2)}
        for m,p in physics.items():
            menu = []
            for f,(quota,load,ref,mean,lat,tail) in raw.items():
                ix = np.flatnonzero((lat*TICK_MS<=deadline+1e-9)&(tail<=R.W)&
                                    ((quota[:,0]<demand[0])|(quota[:,1]<demand[1])))
                gpu_busy = (np.asarray(demand)-quota[ix]) @ RUN[:,f]
                idle_rise = (p.dc[0] @ R.background(f))[1]
                lower = ref[ix] + p.beta[f+1] * idle_rise * gpu_busy
                menu.extend((float(lb),int(f),*map(int,quota[i]),float(mean[m][i])) for i,lb in zip(ix,lower))
            menu.sort()
            ordinary = safe = None
            max_unknown_lb = None
            pruned = 0
            studied = 0
            for lb,f,a,b,mean in menu:
                need_compute = ordinary is None or lb<ordinary["energy_J"]-1e-9
                need_thermal = mean<=80+1e-9 and (safe is None or lb<safe["energy_J"]-1e-9)
                if not (need_compute or need_thermal):
                    pruned+=1
                    continue
                p1,_ = plan(demand,(f,a,b),f)
                cyc=Cycle(p,p1)
                _, cert = periodic(cyc)
                studied+=1
                assert cert["energy_J"]>=lb-1e-8
                rec = {"rate":rate,"model":m,"action":(f,a,b),"lower_J":lb,"mean_lower_C":mean,
                       "plan_sha":p1.digest,"peak_lo_C":peak(cert,"low_C"),"peak_hi_C":peak(cert),
                       **cert}
                records.append(rec)
                if ordinary is None or cert["energy_J"]<ordinary["energy_J"]:
                    ordinary=rec
                if cert["status"]=="unresolved":
                    max_unknown_lb = lb if max_unknown_lb is None else min(max_unknown_lb,lb)
                if cert["status"]=="safe" and (safe is None or cert["energy_J"]<safe["energy_J"]):
                    safe=rec
            row = {"rate":rate,"model":m,"timing_legal_quotas":len(menu),"walked":studied,
                   "pruned":pruned,"ordinary_action":ordinary["action"] if ordinary else None,
                   "ordinary_full_J":ordinary["energy_J"] if ordinary else None,
                   "ordinary_status":ordinary["status"] if ordinary else None,
                   "ordinary_peak_C":ordinary["peak_hi_C"] if ordinary else None,
                   "safe_action":safe["action"] if safe else None,
                   "safe_full_J":safe["energy_J"] if safe else None,
                   "safe_peak_C":safe["peak_hi_C"] if safe else None,
                   "unresolved_lowest_J":max_unknown_lb,
                   "thermal_optimum":("exact_fixed_quota" if safe is not None and (max_unknown_lb is None
                                      or safe["energy_J"]<=max_unknown_lb+1e-9) else "incumbent"
                                      if safe is not None else "unresolved" if max_unknown_lb is not None
                                      else "empty_fixed_quota")}
            table.append(row)
            print(rate,m,studied,row["thermal_optimum"],flush=True)
    csv_write("anchor_optima.csv",table)
    write("anchor_certificates.json.gz",records)


if __name__=="__main__":
    p,_,_=frozen()
    anchors(p)
