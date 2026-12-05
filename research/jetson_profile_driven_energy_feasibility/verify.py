"""Independent spot checks and scope-qualified launch decision."""
from collections import Counter

import numpy as np

from common_pool import evaluate,make_pair
from lab import M,MODEL,NODES,R,SPEC,bind,csvread,csvwrite,history,physical_inputs,physics,profile,read,write


def energy_lower_bound(name,rate,seconds):
    cfg=profile(name)
    e=cfg["E"]
    tick=R.TICK
    background=(e["cpu_idle_W"]+min(cfg["GPU_IDLE"])+e["dla_idle_W_including_dla1"]+
                e["PVA_W"]+e["DRAM_W"]+e["external_W"])
    cpu=tick*(e["cpu_pre_increment_W"]*cfg["CPU_PRE"]+e["cpu_post_increment_W"]*cfg["CPU_POST"])
    accelerator=np.minimum((cfg["GPU"]*cfg["GPU_ACTIVE"]).min(axis=1),
                           cfg["DLA"]*e["dla0_increment_W"])*tick
    return float(seconds*(background+rate/2*np.sum(cpu+accelerator)))


def positive_witness_summary():
    pools=read("common_pool.json.gz")
    definitions=read("workloads.json")
    choice=read("common_winners.json")
    robust=read("uncertainty_summary.json")
    cross=read("cross_scenes.json.gz")
    ablation=csvread("temperature_ablation.csv")
    baselines=csvread("baseline_diagnostics.csv")
    rows=[]
    unique_checks=0
    p=physics()
    for cid,data in pools.items():
        spec=definitions[cid]
        assert len({r["plan_sha"] for r in data})==len(data)
        assert all(r["full_J"]>=r["reference_J"]-1e-8 for r in data)
        assert all(r["deadline_slack_ms"]>=0 for r in data)
        assert all(r["entry_clock"]==spec["clock_in"] for r in data)
        lower=energy_lower_bound(spec["profile"],spec["rate"],spec["seconds"])
        assert all(r["full_J"]>=lower-1e-8 for r in data)
        safe=sorted((r for r in data if r["status"]=="safe"),key=lambda r:r["full_J"])
        uncert=[r["full_J"] for r in data if r["status"]=="unresolved"]
        ordinary=min(data,key=lambda r:r["full_J"])
        if safe:
            assert safe[0]["full_J"]==choice[cid]["safe_energy"]["full_J"]
        rows.append({"case":cid,"lower_bound_any_schedule_J":lower,
                    "best_safe_J":safe[0]["full_J"] if safe else None,
                    "gap_to_relaxed_bound_J":safe[0]["full_J"]-lower if safe else None,
                    "common_pool_certified_optimum":bool(safe and min(uncert,default=np.inf)>=safe[0]["full_J"]),
                    "ordinary_full_status":ordinary["status"]})
        with bind(spec["profile"]):
            x,clock=history(MODEL,spec["history"])
            known={r["plan_sha"]:r for r in choice[cid].values()}
            for r in known.values():
                replay=evaluate(p,spec["rate"],r,clock,x,spec["seconds"])
                assert replay["status"]==r["status"] and replay["entry_sha"]==r["entry_sha"]
                assert abs(replay["full_J"]-r["full_J"])<1e-7
                fixed,first=make_pair(spec["rate"],r,clock)
                for p1 in (fixed,first):
                    when,q,key=p1.events
                    trajectory=p.walk(p1.events,x,True)[-1]
                    for i in (0,len(key)//2,len(key)-1):
                        state=p.independent(key[i],trajectory[i],q[i],when[i+1]-when[i])
                        np.testing.assert_allclose(state,trajectory[i+1],atol=2e-8,rtol=0)
                unique_checks+=1
    for x in cross["paths"]:
        a,b=x["stage_1"],x["stage_2"]
        assert a["exit_clock"]==b["entry_clock"]
        assert abs(x["full_J"]-a["full_J"]-b["full_J"])<1e-8
    for row in baselines:
        if row["method"]=="Energy" and row["certificate_budget"]=="all":
            earlier=next(r for r in rows if r["case"]==row["case"])
            assert (not row["minimum_safe_J"] and earlier["best_safe_J"] is None) or (
                    earlier["best_safe_J"]==float(row["minimum_safe_J"]))
    csvwrite("relaxed_energy_bounds.csv",rows)
    _,_,hashes=physical_inputs()
    consistent=[]
    for name in ("GPU","DLA","CPU_PRE","CPU_POST"):
        assert np.array_equal(profile("P0")[name],getattr(R,name))
        consistent.append(name)
    record={"formal_timed_campaign_admitted":False,"formal_methods_run":0,
            "reason":["No matching Xavier two-OPP, temperature-dependent GPU and DLA task energy calibration.",
                      "Energy/Repair deliver all finite-menu safe optima at their first continuous certificate in all safe cases.",
                      "The periodically safe repaired 470 case is fragile in timing and modeled power."],
            "cases":len(pools),"legally_timed_candidates":sum(map(len,pools.values())),
            "continuous_outcomes":dict(Counter(r["status"] for rs in pools.values() for r in rs)),
            "independently_checked_selected_schedules":unique_checks,
            "cross_scene_chains":len(cross["paths"]),
            "source_ablation_fixed_mapping_comparisons":len(ablation),
            "source_ablation_decision_changes":sum(r["different_path"]=="True" for r in ablation),
            "robust_witnesses":sum(r["robust_on_exploration_grid"] for r in robust),
            "P0_parameters_equal":consistent,"frozen_inputs":hashes}
    write("verification_decision.json",record)
    print("verified",record["legally_timed_candidates"],unique_checks,flush=True)


if __name__=="__main__":
    positive_witness_summary()
