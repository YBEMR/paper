"""Analyze only delivered certified trials and the already frozen replay tables."""

import argparse
from collections import Counter, defaultdict
import csv
from pathlib import Path
from statistics import mean, median

from replay_pool import HERE, read_csv, write_csv, write_json
from trial_metrics import CUTS


def group(rows, *keys):
    out = defaultdict(list)
    for row in rows:
        out[tuple(row[k] for k in keys)].append(row)
    return out


def number(row,key):
    return float(row[key])


def ratio(a,b):
    return a/b if b else None


def median_if(values):
    values = list(values)
    return median(values) if values else None


def historical_controls():
    labels = {"Full":"Full","No-Thermal-Risk":"Load-risk","No-Thermal-DVFS":"Ref-DP"}
    rows = read_csv(HERE/"historical_base.csv")
    return [dict(model="Base",case=r["case"],method=labels[r["arm"]],repeat=r["rep"],
                 safe=r["safe"],first_safe_s=r["first_s"],best_energy_J=r["J"],
                 cpu_s=r.get("cpu_s",""),stop=r["stop"],outcome=r["outcome"],
                 **{f"safe_at_{c}":int(bool(r["first_s"]) and float(r["first_s"])<=c) for c in CUTS})
            for r in rows]


def summarize_formal(records, planned):
    by_group = group(records,"model","method")
    targets = group(planned,"model","method")
    rows, flows, pairs = [], {}, []
    for (model,method), registered in sorted(targets.items()):
        trials = by_group[model,method]
        safe = [r for r in trials if r["safe"]=="1"]
        by_case = group(trials,"case")
        planned_cases = {r["case"] for r in registered}
        reliable = {}
        for case in sorted(planned_cases):
            actual = by_case[case,]
            eligible = [r for r in actual if r["safe"]=="1"]
            reliable[case] = len(actual)==3 and len(eligible)>=2
            flows[model,method,case] = dict(model=model,method=method,case=case,
                trials=len(actual), safe=len(eligible), reliable=int(reliable[case]),
                safe_median_J=median_if(number(r,"best_energy_J") for r in eligible),
                first_safe_median_s=median_if(number(r,"first_safe_s") for r in eligible))
        host_records = [r for r in trials if r.get("certified","")!=""]
        totals = Counter(r["stop"] for r in trials)
        out = dict(model=model,method=method,registered=len(registered),observed=len(trials),
                   safe_deliveries=len(safe),reliable_flows=sum(reliable.values()),
                   reliable_denominator=len(planned_cases),
                   first_safe_median_s=median_if(number(r,"first_safe_s") for r in safe),
                   solver_faults=totals["fault"],wall_stops=totals["wall"],
                   search_certified=sum(int(r["unique_search_certified"]) for r in host_records)
                   if host_records else None,
                   search_hot=sum(int(r["unique_search_hot"]) for r in host_records) if host_records else None,
                   trials_with_new_safe=sum(int(r["unique_new_safe"])>0 for r in host_records)
                   if host_records else None,
                   trials_with_new_search_safe=sum(int(r["unique_new_search_safe"])>0 for r in host_records)
                   if host_records else None,
                   dp_certified_proposals=sum(int(r["dp_certified_proposals"]) for r in host_records)
                   if host_records else None,
                   dp_hot_to_safe=sum(int(r["dp_hot_to_safe"]) for r in host_records) if host_records else None)
        out["search_hot_fraction"] = ratio(out["search_hot"],out["search_certified"])
        for c in CUTS:
            out[f"safe_at_{c}"] = sum(int(r[f"safe_at_{c}"]) for r in trials)
            out[f"reliable_at_{c}"] = sum(len(rows2)==3 and
                sum(int(r[f"safe_at_{c}"]) for r in rows2)>=2 for rows2 in by_case.values())
        rows.append(out)
    for (model,method), entries in sorted(targets.items()):
        if method=="Full":
            continue
        matching = [r["case"] for r in entries if r["repeat"]=="1"]
        both = [c for c in matching if flows[model,"Full",c]["reliable"] and flows[model,method,c]["reliable"]]
        paired_J = [100*(flows[model,method,c]["safe_median_J"]-
                         flows[model,"Full",c]["safe_median_J"])/flows[model,method,c]["safe_median_J"]
                    for c in both]
        statuses = {(r["case"],r["repeat"],r["method"]):int(r["safe"])
                    for arm in ("Full",method) for r in by_group[model,arm]}
        counts = Counter((statuses[c,i,"Full"],statuses[c,i,method])
                         for c in matching for i in ("1","2","3")
                         if (c,i,"Full") in statuses and (c,i,method) in statuses)
        pairs.append(dict(model=model,other=method,common_reliable=len(both),shared_cases="|".join(both),
                          full_energy_saving_pct=mean(paired_J) if paired_J else None,
                          both_safe=counts[1,1],full_only=counts[1,0],other_only=counts[0,1],
                          neither_safe=counts[0,0],unmatched=12-sum(counts.values())))
    return rows,list(flows.values()),pairs


def summarize_dp(data):
    arm_order = ("SAFE","HOT","OUT_OF_MODEL","UNRESOLVED")
    result = []
    for (model,),rows in group(data,"model").items():
        pairs = Counter((r["thermal_status"],r["reference_status"]) for r in rows)
        thermal_safe = sum(r["thermal_status"]=="SAFE" for r in rows)
        ref_safe = sum(r["reference_status"]=="SAFE" for r in rows)
        both = [r for r in rows if r["thermal_status"]==r["reference_status"]=="SAFE"]
        hot = [r for r in rows if r["seed_status"]=="HOT"]
        result.append(dict(model=model,starts=len(rows),both_safe=pairs["SAFE","SAFE"],
                           thermal_only=sum(pairs["SAFE",s] for s in arm_order[1:]),
                           reference_only=sum(pairs[s,"SAFE"] for s in arm_order[1:]),both_hot=pairs["HOT","HOT"],
                           unresolved_or_other=len(rows)-thermal_safe-ref_safe+pairs["SAFE","SAFE"]-pairs["HOT","HOT"],
                           hot_starts=len(hot),thermal_recoveries=sum(r["thermal_status"]=="SAFE" for r in hot),
                           reference_recoveries=sum(r["reference_status"]=="SAFE" for r in hot),
                           shared_safe_median_delta_J=median_if(number(r,"thermal_minus_reference_full_J") for r in both),
                           median_delta_J=median_if(number(r,"thermal_minus_reference_full_J") for r in rows),
                           median_reference_energy_delta_J=median_if(number(r,"thermal_minus_reference_E35_J") for r in rows),
                           median_temperature_energy_delta_J=median_if(number(r,"thermal_minus_reference_temperature_J") for r in rows),
                           median_peak_delta_C=median_if(number(r,"thermal_minus_reference_peak_C") for r in rows),
                           minimum_changed_opps=min(int(r["different_frequency_requests"]) for r in rows),
                           maximum_changed_opps=max(int(r["different_frequency_requests"]) for r in rows)))
    return result


def main(args):
    outfile = args.output
    outfile.mkdir(parents=True,exist_ok=True)
    keys = ("model","case","method","repeat")
    planned = read_csv(HERE/"results/formal_matrix.csv")
    assert len(planned)==348
    declared = {tuple(r[k] for k in keys):r["execution"] for r in planned}
    actuals = read_csv(args.cells) if args.cells else []
    seen = set()
    for row in actuals:
        key = tuple(row[k] for k in keys)
        assert key not in seen and declared[key]=="unissued"
        seen.add(key)
    data = actuals+historical_controls()
    summaries,flows,pairs = summarize_formal(data,planned)
    write_csv(outfile/"formal_summary.csv",summaries)
    write_csv(outfile/"flow_summary.csv",flows)
    write_csv(outfile/"formal_pairs.csv",pairs)
    write_csv(outfile/"native_dp_summary.csv",summarize_dp(read_csv(HERE/"results/native_dp_pairs.csv")))
    reuse = read_csv(HERE/"results/pool_summary.csv")
    inheritance = []
    for (model,),rows in group(reuse,"model").items():
        inheritance.append(dict(model=model,pool=sum(int(r["pool"]) for r in rows),
            continuously_safe=sum(int(r["safe"]) for r in rows),reset_safe=sum(int(r["reset_safe"]) for r in rows),
            reset_false_safe=sum(int(r["inherited_unsafe_reset_safe"]) for r in rows),
            reset_false_unsafe=sum(int(r["inherited_safe_reset_unsafe"]) for r in rows)))
    write_csv(outfile/"inheritance_summary.csv",inheritance)
    write_csv(outfile/"not_yet_observed.csv",[r for r in planned if r["execution"]=="unissued"
                                             and tuple(r[k] for k in keys) not in seen]) if len(actuals)<312 else None
    write_json(outfile/"observation_budget.json",dict(new_traces_replayed=0,new_formal_observed=len(actuals),
        previous_formal_reused=len(data)-len(actuals),new_not_observed=312-len(actuals),
        nominal_seconds_for_observed_new=60*len(actuals),
        solver_faults=sum(r["stop"]=="fault" for r in actuals),
        wall_seconds_observed=sum(number(r,"wall_s") for r in actuals),
        cpu_seconds_observed=sum(number(r,"cpu_s") for r in actuals)))


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cells",type=Path)
    parser.add_argument("--output",type=Path,required=True)
    main(parser.parse_args())
