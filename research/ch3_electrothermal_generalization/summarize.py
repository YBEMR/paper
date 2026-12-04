"""Aggregate fixed-pool and historical-control evidence without running the solver."""

from collections import defaultdict
from itertools import product
from statistics import mean, median

import numpy as np
from scipy.stats import spearmanr

from replay_pool import HERE, read_csv, read_json, write_csv, write_json


def grouped(rows, *fields):
    subsets = defaultdict(list)
    for row in rows:
        subsets[tuple(row[k] for k in fields)].append(row)
    return subsets


def value(case, key):
    return float(case[key])


def pool_summary(out):
    members = {(r["case"],r["plan"]):r for r in read_csv(out/"pool_manifest.csv")}
    result = []
    for (model,case), rows in grouped(read_csv(out/"replay.csv"), "model", "case").items():
        safe = [r for r in rows if r["status"]=="SAFE"]
        valid = [r for r in rows if r["status"] in ("SAFE","HOT")]
        energetically_first = min(rows,key=lambda r:(value(r,"energy_J"),r["plan"]))
        certified_first = min(valid,key=lambda r:(value(r,"energy_J"),r["plan"])) if valid else None
        best_safe = min(safe,key=lambda r:(value(r,"energy_J"),r["plan"])) if safe else None
        lowest_j = value(certified_first,"energy_J") if certified_first else None
        best_safe_j = value(best_safe,"energy_J") if best_safe else None
        lowest_h = min(rows,key=lambda r:(value(r,"peak_C_upper"),r["plan"]))

        def member(row):
            return members[case,row["plan"]]

        result.append(dict(model=model,case=case,pool=len(rows),safe=len(safe),
                           safe_fraction=len(safe)/len(rows), hot=sum(r["status"]=="HOT" for r in rows),
                           out_of_model=sum(r["status"]=="OUT_OF_MODEL" for r in rows),
                           unresolved=sum(r["status"]=="UNRESOLVED" for r in rows),
                           min_energy_diagnostic_J=value(energetically_first,"energy_J"),
                           min_energy_diagnostic_status=energetically_first["status"],
                           min_energy_diagnostic_peak_C=value(energetically_first,"peak_C_upper"),
                           min_energy_in_domain_J=lowest_j,
                           min_energy_in_domain_status=certified_first["status"] if certified_first else "",
                           min_energy_in_domain_peak_C=value(certified_first,"peak_C_upper") if certified_first else "",
                           min_energy_in_domain_plan=certified_first["plan"] if certified_first else "",
                           min_peak_C=value(lowest_h,"peak_C_upper"),
                           min_peak_plan=lowest_h["plan"],
                           min_safe_J=best_safe_j,min_safe_peak_C=value(best_safe,"peak_C_upper") if best_safe else "",
                           min_safe_plan=best_safe["plan"] if best_safe else "",
                           thermal_premium_J=(best_safe_j-lowest_j) if best_safe else "",
                           thermal_premium_percent=100*(best_safe_j-lowest_j)/lowest_j if best_safe else "",
                           mapping_changed=int(member(best_safe)["mapping"]!=member(certified_first)["mapping"])
                           if best_safe else "",
                           delta_npu_requests=int(member(best_safe)["npu_requests"])-
                           int(member(certified_first)["npu_requests"]) if best_safe else "",
                           reset_safe=sum(r["reset_status"]=="SAFE" for r in rows),
                           inherited_unsafe_reset_safe=sum(r["status"]!="SAFE" and r["reset_status"]=="SAFE" for r in rows),
                           inherited_safe_reset_unsafe=sum(r["status"]=="SAFE" and r["reset_status"]!="SAFE" for r in rows),
                           mean_inheritance_delta_C=mean(value(r,"inheritance_delta_C") for r in rows),
                           max_inheritance_delta_C=max(value(r,"inheritance_delta_C") for r in rows),
                           min_inheritance_delta_C=min(value(r,"inheritance_delta_C") for r in rows),
                           mean_prediction_mae_C=mean(value(r,"prediction_mae_C") for r in rows
                                                      if r["prediction_mae_C"]) if rows[0]["prediction_mae_C"] else "",
                           max_prediction_error_C=max(value(r,"prediction_max_abs_C") for r in rows
                                                       if r["prediction_max_abs_C"]) if rows[0]["prediction_max_abs_C"] else ""))
    assert len(result)==56 and all(r["pool"]==r["safe"]+r["hot"]+r["out_of_model"]+r["unresolved"] for r in result)
    write_csv(out/"pool_summary.csv",result)


def risk_summary(out):
    paths = grouped(read_csv(out/"window_risk.csv"),"model","case","plan")
    by_window = defaultdict(list)
    for (model,case,_), rows in paths.items():
        prefix_peak = actual_peak = -np.inf
        for row in sorted(rows, key=lambda r:int(r["window"])):
            prefix_peak = max(prefix_peak,value(row,"prefix_peak_C"))
            actual_peak = max(actual_peak,value(row,"true_two_window_peak_upper_C"))
            extension = max(prefix_peak,value(row,"extended_risk_C"))
            by_window[model,case,row["window"]].append((prefix_peak,extension,actual_peak))
    summary = []
    for (model,case,window), rows in by_window.items():
        p, e, t = np.array(rows).T
        rank = lambda u,v: float(spearmanr(u,v).statistic) if np.ptp(u) and np.ptp(v) else ""
        summary.append(dict(model=model,case=case,window=int(window)+1,candidates=len(rows),
                            risk_raised=int((e>p+1e-8).sum()),
                            average_extension_rise_C=np.mean(e-p),
                            prefix_spearman=rank(p,t), extended_spearman=rank(e,t),
                            prefix_vs_extended_rank=rank(p,e),
                            prefix_above_80=int((p>80).sum()), extended_above_80=int((e>80).sum()),
                            actual_above_80=int((t>80).sum())))
    write_csv(out/"risk_summary.csv",summary)


def baseline_summary(out):
    arms = {"Full":"Full","No-Thermal-Risk":"Load-risk","No-Thermal-DVFS":"Ref-DP"}
    rows = read_csv(HERE/"historical_base.csv")
    assert len(rows)==36 and all(r["cap"]=="60" for r in rows)
    summary = []
    for (case,arm), rows in grouped(rows,"case","arm").items():
        safe = [r for r in rows if r["safe"]=="1"]
        summary.append(dict(case=case,method=arms[arm],registered=3,safe=len(safe),reliable=len(safe)>=2,
                            median_safe_J=median(value(r,"J") for r in safe) if safe else "",
                            median_first_safe_s=median(value(r,"first_s") for r in safe) if safe else "",
                            ordinal_outcomes="|".join(r["outcome"] for r in sorted(rows,key=lambda r:r["rep"]))))
    write_csv(out/"historical_base_summary.csv",summary)


def formal_matrix(out):
    flows = [r["id"] for r in read_json(HERE/"registration.json")["flows"]]
    models = read_json(out/"physical.json")
    rows = []
    for model,spec in models.items():
        if model=="Base":
            methods = ("Full","Load-risk","Ref-DP")
        else:
            methods = ("Full","Ref-DP" if model.startswith("B") else "Load-risk")
        for case,method,repeat in product(flows,methods,(1,2,3)):
            availability = ("historical_reuse" if model=="Base" else "unissued")
            rows.append(dict(model=model,case=case,method=method,repeat=repeat,budget_s=60,
                             execution=availability,physical_valid=spec["valid"],
                             original_certificate_state_box_pass=spec["native_guard"]["state_box_pass"]))
    assert len(rows)==348
    write_csv(out/"formal_matrix.csv",rows)
    write_json(out/"formal_budget.json",dict(
        registered_cells=348,registered_nominal_seconds=20880,
        historical_cells=36,historical_nominal_seconds=2160,new_formal_issued_cells=0,
        new_formal_seconds=0,unissued_cells=312,unissued_nominal_seconds=18720,
        unissued_with_native_guard_violation=sum(r["execution"]=="unissued"
            and not r["original_certificate_state_box_pass"] for r in rows)))


if __name__=="__main__":
    output = HERE/"results"
    pool_summary(output)
    risk_summary(output)
    baseline_summary(output)
    formal_matrix(output)
