"""Exact Cartesian menu optimization with inherited electrical and thermal states."""
from itertools import product
from functools import lru_cache
import time

import numpy as np

from core import REG, R, NODES, TICK_MS, Cycle, candidates, counts, csv_write, describe
from core import frozen, periodic, plan, segment, write


def menu(rate, physics):
    demand = counts(rate, REG["scenario_mix_pct"])
    deadline = REG["scenario_deadline_ms"]
    valid = []
    for f in range(2):
        q, load, energy, mean, delay, tail = candidates(demand,physics,f)
        b = np.max([v for m,v in mean.items() if m.endswith("_B")],axis=0)
        good = np.flatnonzero((delay*TICK_MS<=deadline+1e-9) & (tail<=R.W) &
                              ((q[:,0]<demand[0]) | (q[:,1]<demand[1])))
        for i in good:
            valid.append((float(energy[i]),float(load[i]),float(b[i]),(f,*map(int,q[i]))))
    picked = {}
    order = sorted(valid)
    for key in (0,1,2,0):
        for row in sorted(order,key=lambda r:r[key]):
            action = row[3]
            if action in picked:
                continue
            opts = [plan(demand,action,f) for f in range(2)]
            if all(p is not None and lat<=deadline+1e-9 for p,lat in opts):
                picked[action] = {"action":action,"ref_J":row[0],"duty":row[1],"B_mean_lb_C":row[2],
                                  "timings_ms":[lat for _,lat in opts],
                                  "sha":[p.digest for p,_ in opts]}
                break
        if len(picked)>=3:
            break
    return list(picked.values())


def continuation(cycle, state):
    base, cert = periodic(cycle)
    if cert["status"] == "hot":
        return "hot", "asymptotic_hot", max(np.asarray(cert["low_C"])[NODES])
    matrix = cycle.op[:8,:8]
    v = np.linalg.solve(np.eye(8)-matrix,np.ones(8))
    assert v.min()>0
    # v gives a positive invariant order interval above the exact fixed point.
    # The margin covers reconstruction roundoff in the checked supersolution.
    for horizon in (0,60,120,300,600):
        exit_state = state if horizon==0 else cycle.at(state,horizon)[:8]
        y = base + max(1e-9,np.max((exit_state-base+1e-7)/v))*v
        assert np.all(y>=exit_state) and np.all(cycle.at(y,1)[:8]<=y+1e-9)
        tail = describe(cycle,y)
        if tail["status"] == "safe":
            if horizon:
                status,_,low,high = segment(cycle,cycle,state,horizon)
                if status!="safe":
                    return status,"finite_continuation",max(low[NODES])
                return "safe",f"prefix_{horizon}_then_invariant",max(max(high[NODES]),max(np.asarray(tail["high_C"])[NODES]))
            return "safe","invariant",max(np.asarray(tail["high_C"])[NODES])
        if horizon:
            probe = describe(cycle,exit_state)
            if probe["status"] == "hot":
                return "hot",f"hot_by_{horizon+1}",max(np.asarray(probe["low_C"])[NODES])
    return "unresolved","invariant_not_certified",max(np.asarray(cert["high_C"])[NODES])


def run(physics, histories):
    rates = set(REG["scenario_high_rates"]) | {x[0] for x in REG["scenes"].values() if x[0]}
    menus = {rate:menu(rate,physics) for rate in sorted(rates)}
    assert all(menus.values())
    write("scenario_menus.json",menus)
    witnesses = []
    summaries = []
    for high,m,h in product(REG["scenario_high_rates"],physics,REG["scenario_histories"]):
        p=physics[m]
        hist=histories[m][h]
        assert hist["admitted"] and hist["drained"]
        x0=np.array(hist["temperature_C"])-R.TEMP
        initial=hist["clock"]

        @lru_cache(maxsize=None)
        def cyc(rate, action, clock):
            plank,_ = plan(counts(rate,REG["scenario_mix_pct"]),action,clock)
            return Cycle(p,plank)

        for order in REG["orderings"]:
            scenes = [(REG["scenes"][s][0] or high,REG["scenes"][s][1]) for s in order]
            request_total = sum(n*t for n,t in scenes)
            possibilities = [range(len(menus[n])) for n,_ in scenes]
            paths = {}

            def record(path):
                if path in paths:
                    return paths[path]
                if not path:
                    return [],x0,initial
                prefix,state,clock=record(path[:-1])
                rate,length=scenes[len(path)-1]
                action=menus[rate][path[-1]]["action"]
                c1,c2=cyc(rate,action,clock),cyc(rate,action,action[0])
                status,final,lo,hi = segment(c1,c2,state,length)
                ref_first,ref_steady = [float(np.diff(c.plan.events[0])@c.plan.events[1].sum(axis=1)
                                     *R.TICK+R.E["external_W"]) for c in (c1,c2)]
                row = {"rate":rate,"duration_s":length,"action":action,"clock_in":clock,
                       "first_sha":c1.plan.digest,"steady_sha":c2.plan.digest,
                       "start_C":(state+R.TEMP).tolist(),"end_C":(final[:8]+R.TEMP).tolist(),
                       "energy_J":final[8],"ref_J":ref_first+(length-1)*ref_steady,
                       "status":status,"low_C":lo.tolist(),"high_C":hi.tolist()}
                out = (prefix+[row],final[:8],action[0])
                paths[path]=out
                return out

            strategies = []
            for path in product(*possibilities):
                rows,state,clock=record(path)
                statuses = {r["status"] for r in rows}
                status = "hot" if "hot" in statuses else "unresolved" if "unresolved" in statuses else "safe"
                after,reason,after_peak = continuation(cyc(rows[-1]["rate"],rows[-1]["action"],clock),state)
                last_peak = max(max(np.asarray(r["high_C"])[NODES]) for r in rows)
                key = {"high_rps":high,"model":m,"history":h,"order":order,"requests":request_total}
                item = key | {"path":path,"actions":[r["action"] for r in rows],
                              "status":status,"continuation":after,"continuation_proof":reason,
                              "continuation_peak_C":after_peak,"scenes":rows,
                              "full_J":sum(r["energy_J"] for r in rows),
                              "reference_J":sum(r["ref_J"] for r in rows),
                              "peak_hi_C":last_peak,
                              "peak_lo_C":max(max(np.asarray(r["low_C"])[NODES]) for r in rows)}
                strategies.append(item)
                witnesses.append(item)

            greedy = ()
            for opts in possibilities:
                choices = [greedy+(i,) for i in opts]
                greedy = min(choices,key=lambda x:(record(x)[0][-1]["energy_J"],x))
            greedy_result = next(r for r in strategies if r["path"]==greedy)
            score = lambda r:(r["full_J"],r["path"])
            ordinary = min(strategies,key=score)
            safe = [r for r in strategies if r["status"]=="safe"]
            viable = [r for r in safe if r["continuation"]=="safe"]
            unknown = [r for r in strategies if r["status"]=="unresolved"]
            unknown_long = [r for r in strategies if r["status"]!="hot" and r["continuation"]!="hot"
                            and (r["status"]=="unresolved" or r["continuation"]=="unresolved")]
            conditions = {"myopic":(greedy_result,[]),"global_ordinary":(ordinary,[]),
                          "global_thermal":(min(safe,key=score,default=None),unknown),
                          "global_thermal_long":(min(viable,key=score,default=None),unknown_long)}
            for method,(r,uncertain) in conditions.items():
                lo = min((x["full_J"] for x in uncertain),default=None)
                summaries.append(key | {"method":method,"menu_paths":len(strategies),
                    "finite_safe":len(safe),"finite_unresolved":len(unknown),"long_safe":len(viable),
                    "long_unresolved":len(unknown_long),"unresolved_energy_floor_J":lo,
                    "optimality":("enclosed_menu" if r and (lo is None or r["full_J"]<=lo+1e-8)
                                  else "certified_incumbent" if r else "unresolved_menu" if uncertain
                                  else "no_feasible_menu_path"),
                    "path":"-".join(map(str,r["path"])) if r else None,
                    **({k:r[k] for k in ("full_J","reference_J","peak_hi_C","peak_lo_C","status",
                                          "continuation")} if r else {})})
            print(high,m,h,order,len(safe),len(viable),flush=True)
    csv_write("scenarios.csv",summaries)
    write("scenario_paths.json.gz",witnesses)


if __name__=="__main__":
    start=time.perf_counter()
    p,h,_=frozen()
    run(p,h)
    print("elapsed",time.perf_counter()-start,flush=True)
