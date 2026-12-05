"""Hold the release set, mapping and clock route fixed under declared perturbations."""
from itertools import product

from common_pool import definition,evaluate
from lab import H,M,MODEL,SPEC,bind,csvwrite,history,physics,read,write
from mechanisms import periodic_proof

VARIANTS={
    "nominal":{},
    "gpu_execution_plus_tick":{"gpu_delay_ticks":1},
    "dla_execution_plus_tick":{"dla_delay_ticks":1},
    "accelerator_active_power_minus_5pct":{"power_scale":.95},
    "accelerator_active_power_plus_5pct":{"power_scale":1.05},
    "switch_plus_tick":{"switch_delay_ticks":1},
    "feedback_half":{"beta_scale":.5},
    "feedback_times_1p5":{"beta_scale":1.5},
    "uniform_accelerator_contention_upper_5pct":{"contention_upper_scale":1.05},
    "archived_symmetric_B":{"model":"symmetric_B"},
    "archived_dla_hot_B":{"model":"dla_hot_B"},
}


def archived_pair():
    rows=H.read("mixed_witnesses.json.gz",M.HERE)
    import csv
    with (M.HERE/"mixed_results.csv").open(encoding="utf-8") as s:
        policies=list(csv.DictReader(s))
    records={}
    for r in policies:
        if (r["model"],r["rate"],r["seed"],r["seconds"],r["cap_per_s"])==(
                "gpu_hot_B","470","0","1","unrestricted"):
            records[r["method"]]=next(x for x in rows if x["digest"]==r["digest"] and x["model"]==MODEL)
    return [("prior_470_period",method,"P0",470,"Hnear",definition(r["quota"][0],r["routes"][0],"archived_470"))
            for method,r in records.items() if method in ("Mixed-Energy","Mixed-Thermal")]


def select():
    chosen=archived_pair()
    frag=read("same_count_fragment.json.gz")
    contrasted=[r for r in frag["contrasts"] if r["ordinary"]["period_status"]=="hot"]
    if contrasted:
        best=min(contrasted,key=lambda r:(r["best_safe"]["full_J"],r["route_counts"]))
        for a in ("ordinary","best_safe"):
            r=best[a]
            chosen.append(("same_counts_470_period",a,"P0",470,"Hnear",definition(r["q"],r["runs"],r["source"])))
    data=read("common_winners.json")
    cases=read("workloads.json")
    for name in ("P0-N","P1-N","P2-N"):
        for kind in ("energy","safe_energy"):
            if kind not in data[name]:
                continue
            case=cases[name]
            row=data[name][kind]
            chosen.append((name,kind,case["profile"],case["rate"],case["history"],
                           definition(row["q"],row["runs"],row["source"])))
    return chosen


def run():
    out=[]
    for (case,plan,name,rate,hist,row),(key,delta) in product(select(),VARIANTS.items()):
        with bind(name,delta):
            p=physics(delta.get("model",MODEL))
            # A common input observation is retained for the counterfactual;
            # it is not relabelled as a reachable history in perturbed hardware.
            x,clock=history(MODEL,hist)
            periodic=periodic_proof(p,rate,row)
            finite=evaluate(p,rate,row,clock,x,16)
            values={"case":case,"plan":plan,"profile":name,"rate":rate,"variant":key,
                    "compared_fixed_input_history":hist,"map":row["q"],"runs":row["runs"],
                    "period_status":periodic["period_status"] if periodic else "timing_infeasible",
                    "16s_status":finite["status"] if finite else "timing_infeasible"}
            if periodic:
                values.update({k:periodic[k] for k in ("period_peak_lo_C","period_peak_hi_C","period_slack_ms","full_J")})
            if finite:
                values.update({"16s_peak_lo_C":finite["peak_lo_C"],"16s_peak_hi_C":finite["peak_hi_C"],
                               "16s_full_J":finite["full_J"],"16s_slack_ms":finite["deadline_slack_ms"]})
            out.append(values)
    details=[]
    for case,plan,*_ in select():
        rows=[r for r in out if (r["case"],r["plan"])==(case,plan)]
        nom=next(r for r in rows if r["variant"]=="nominal")
        valid=[r for r in rows if r["period_status"]==r["16s_status"]=="safe"
               and min(80-r["period_peak_hi_C"],80-r["16s_peak_hi_C"])>=SPEC["diagnostics"]["robust_margin_C"]]
        details.append({"case":case,"plan":plan,"nominal_period_status":nom["period_status"],
                        "nominal_finite_status":nom["16s_status"],"variants":len(rows),
                        "passing_both_and_margin":len(valid),"robust_on_exploration_grid":len(valid)==len(rows),
                        "failure_variants":[r["variant"] for r in rows if r not in valid]})
    csvwrite("uncertainty_audit.csv",out)
    write("uncertainty_summary.json",details)
    print("uncertainty",len(out),flush=True)


if __name__=="__main__":
    run()
