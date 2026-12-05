"""Enumerate fixed-clock integer quotas and continuously certify the registered representatives."""
from itertools import product
import math
import time

import numpy as np

from core import (REG, NODES, R, TICK_MS, Cycle, candidates, check_reference_cycle,
                  counts, csv_write, describe, frozen, peak, periodic, plan, segment,
                  upper, write)


def choose(q, load, energy, mean, latency, indices):
    if len(indices) == 0:
        return []
    scores = [energy, latency, load, q[:,0], -q[:,0], *mean.values()]
    result = [indices[np.argmin(v[indices])] for v in scores]
    for v in mean.values():
        eligible = indices[v[indices] <= 80+1e-9]
        if len(eligible):
            result.append(eligible[np.argmin(energy[eligible])])
    return list(dict.fromkeys(result))


def scan_grid(physics, histories):
    rows, details, finite = [], [], []
    seen = set()
    global_bounds = {(mix,m):upper(mix/100,p) for mix in REG["A_shares_pct"]
                     for m,p in [(None,None),*physics.items()]}
    controls = {}
    for m,p in physics.items():
        action = (0,226,20)
        old, _ = plan((227,227), action, 0)
        check_reference_cycle(p, old)
        controls[m] = periodic(Cycle(p, old))[1]
    write("controls.json", controls)

    def point(mix, rate):
        if (mix,rate) in seen:
            return
        seen.add((mix,rate))
        demand = counts(rate,mix)
        screens = {f:candidates(demand,physics,f) for f in range(2)}
        compute_floor = upper(mix/100, fixed=demand)
        thermal_floors = {m:upper(mix/100, p, fixed=demand) for m,p in physics.items()}
        cycles = {}
        for deadline in REG["deadlines_ms"]:
            for f, (q,load,energy,mean,delay,tail) in screens.items():
                good = np.flatnonzero((delay*TICK_MS <= deadline+1e-9) & (tail <= R.W))
                minref = float(energy[good].min()) if len(good) else None
                reps = choose(q,load,energy,mean,delay,good)
                for m,p in physics.items():
                    certified = []
                    for ix in reps:
                        ix = int(ix)
                        action = (f,*map(int,q[ix]))
                        cached = cycles.get((m,action))
                        if cached is None:
                            closed, measured = plan(demand,action,f)
                            assert closed is not None and abs(measured-delay[ix]*TICK_MS)<1e-8
                            cycle = Cycle(p,closed)
                            fixed, cert = periodic(cycle)
                            assert peak(cert,"low_C") + 1e-7 >= mean[m][ix]
                            assert cert["energy_J"] + 1e-8 >= energy[ix]
                            cached = cycles[m,action] = (cycle, fixed, cert)
                        cycle,fixed,cert = cached
                        row = {"A_pct":mix,"rate":rate,"deadline_ms":deadline,"model":m,
                               "f":f,"A_DLA":action[1],"B_DLA":action[2],"switch_free":True,
                               "max_latency_ms":delay[ix]*TICK_MS,"max_duty":load[ix],
                               "reference_J":energy[ix],"mean_bound_C":mean[m][ix],
                               "period_status":cert["status"],"full_J":cert["energy_J"],
                               "peak_low_C":peak(cert,"low_C"),"peak_high_C":peak(cert),
                               "peak_junction_C":max(cert["high_C"][:5]),"TTP_high_C":cert["high_C"][6],
                               "start_C":(fixed+R.TEMP).tolist(),"plan_sha256":cycle.plan.digest,
                               "low_C":cert["low_C"],"high_C":cert["high_C"]}
                        details.append(row)
                        certified.append(row)
                        if mix==REG["finite_mix_pct"] and deadline==REG["finite_deadline_ms"]:
                            for h, history in histories[m].items():
                                if not history["admitted"] or not history["drained"]:
                                    continue
                                start = np.array(history["temperature_C"])-R.TEMP
                                incoming, lat = plan(demand,action,history["clock"])
                                outcome = {"A_pct":mix,"rate":rate,"deadline_ms":deadline,"model":m,
                                           "history":h,"f":f,"A_DLA":action[1],"B_DLA":action[2],
                                           "clock_in":history["clock"],"max_latency_ms":lat}
                                if incoming is None or lat > deadline+1e-9:
                                    finite.append(outcome | {"finite_status":"timing"})
                                    continue
                                first = cycle if history["clock"]==f else Cycle(p,incoming)
                                status,final,lo,hi = segment(first,cycle,start,REG["finite_s"])
                                finite.append(outcome | {"finite_status":status,"energy_J":final[8],
                                              "peak_low_C":max(lo[NODES]),"peak_high_C":max(hi[NODES]),
                                              "first_plan_sha256":incoming.digest})
                    lowest = min(certified,key=lambda a:a["full_J"]) if certified else None
                    safe = [r for r in certified if r["period_status"]=="safe"]
                    ls = min(safe,key=lambda a:a["full_J"]) if safe else None
                    rows.append({"A_pct":mix,"rate":rate,"deadline_ms":deadline,"model":m,"f":f,
                                 "A":demand[0],"B":demand[1],
                                 "all_integer_quotas":(demand[0]+1)*(demand[1]+1),
                                 "resource_pass":len(q),"timing_pass":len(good),
                                 "avg_pass":int((mean[m][good]<=80+1e-9).sum()),
                                 "reps":len(certified),"safe":len(safe),
                                 "hot":sum(r["period_status"]=="hot" for r in certified),
                                 "unresolved":sum(r["period_status"]=="unresolved" for r in certified),
                                 "exact_min_reference_J":minref,
                                 "complete_compute_energy_lb_J":compute_floor,
                                 "complete_safe_energy_lb_J":thermal_floors[m],
                                 "rep_min_complete_J":lowest["full_J"] if lowest else None,
                                 "rep_min_complete_status":lowest["period_status"] if lowest else None,
                                 "rep_min_safe_J":ls["full_J"] if ls else None})
        print("point",mix,rate,len(details),flush=True)

    for mix in REG["A_shares_pct"]:
        cap = int(math.floor(global_bounds[mix,None]))
        coarse = set(range(REG["rate_start"],cap+1,REG["coarse_step"]))
        coarse.update(n for n in REG["anchor_rates"] if n<=cap)
        for n in sorted(coarse):
            point(mix,n)
        centers = {int(math.floor(global_bounds[mix,m])) for m in [None,*physics]}
        for d,m in product(REG["deadlines_ms"],physics):
            cell = [row for row in rows if (row["A_pct"],row["deadline_ms"],row["model"])==(mix,d,m)]
            for field in ("timing_pass","safe"):
                centers.add(max((r["rate"] for r in cell if r[field]), default=REG["rate_start"]))
        fine = set()
        radius = REG["fine_radius"]
        for center in centers:
            fine.update(range(max(REG["rate_start"],center-radius),min(cap,center+radius)+1,
                              REG["fine_step"]))
        for n in sorted(fine):
            point(mix,n)
        save(rows,details,finite,global_bounds)
    return rows,details,finite,global_bounds


def save(rows, details, finite, bounds):
    csv_write("grid.csv", rows)
    write("candidates.json.gz",details)
    write("finite_histories.json.gz",finite)
    model_names = sorted({r["model"] for r in rows})
    summary = []
    for mix,deadline,m in product(REG["A_shares_pct"],REG["deadlines_ms"],model_names):
        cell = [r for r in rows if (r["A_pct"],r["deadline_ms"],r["model"])==(mix,deadline,m)]
        if not cell:
            continue
        finite_max = {}
        for h in ("H0","H600L","H120","H240","Hnear"):
            vals = [r["rate"] for r in finite if (r["A_pct"],r["deadline_ms"],r["model"],r["history"])
                    ==(mix,deadline,m,h) and r["finite_status"]=="safe"]
            if vals:
                finite_max[h] = max(vals)
        summary.append({"model":m,"A_pct":mix,"deadline_ms":deadline,
                        "compute_upper_rps":bounds[mix,None],"thermal_upper_rps":bounds[mix,m],
                        "timing_witness_rps":max((r["rate"] for r in cell if r["timing_pass"]),default=None),
                        "steady_witness_rps":max((r["rate"] for r in cell if r["safe"]),default=None),
                        "finite_witness_rps":finite_max,
                        "rate_count":len({r["rate"] for r in cell})})
    write("capacity.json",summary)


if __name__=="__main__":
    start=time.perf_counter()
    models,history,hashes=frozen()
    write("frozen_inputs.json",hashes)
    scan_grid(models,history)
    print("elapsed",time.perf_counter()-start,flush=True)
