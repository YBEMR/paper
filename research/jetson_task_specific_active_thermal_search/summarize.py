"""Audit paired measurements and reconstruct delivered event certificates."""

import argparse
from collections import Counter
import csv
import gzip
import json
from pathlib import Path
from statistics import median

import plant as P
from search import BUDGET, EPS, compact, from_recipe, independent_spots, instance
from tx2 import HERE, write_csv, write_json


def compressed(name):
    with gzip.open(HERE/name,"rt",encoding="utf-8") as f:
        return json.load(f)


def run(sources):
    P.bind_runtime(sources)
    cases={c["id"]:c for c in P.load(HERE/"cases.json")}
    formal=compressed("formal_traces.json.gz")
    with (HERE/"formal_runs.csv").open(encoding="utf-8",newline="") as f:
        counts=list(csv.DictReader(f))
    assert len(counts)==len(formal)*12
    totals=Counter()
    paired=[]
    verification=[]
    repairs=[]
    for cid,block in formal.items():
        case=cases[cid]
        p,phy,job=instance(sources,case)
        methods=BUDGET["methods"]
        observed={}
        for name,trace in block.items():
            repeat,method=name.split("|")
            by_hash={r["digest"]:r for r in trace["records"] if "digest" in r}
            for row in trace["records"]:
                if row["op"].startswith("repair:") and row["within_budget"] and row["status"]=="safe":
                    parent=by_hash[row["parent"]]
                    assert parent["status"]=="hot" and parent["within_budget"]
                    repairs.append({"case":cid,"method":method,"seed":repeat,"edit":row["op"],
                                    "cost_J":row["full_J"]-parent["full_J"],"margin_C":row["margin_C"],
                                    "slack_ms":row["slack_ms"],"parent":row["parent"],"child":row["digest"]})
            elapsed=[e[0] for e in trace["incumbents"]]
            energies=[e[1] for e in trace["incumbents"]]
            assert all(a<=b for a,b in zip(elapsed,elapsed[1:])) and all(a>b for a,b in zip(energies,energies[1:]))
            assert all(t<=60 for t in elapsed)
            if trace["best"] is None:
                continue
            b=trace["best"]
            assert b["status"]=="safe" and b["within_budget"] and b["margin_C"]>=0 and b["slack_ms"]>=0
            assert energies[-1]==b["full_J"]
            if b["digest"] not in observed:
                plan=from_recipe(b["plan"])
                replay=P.evaluate(p,phy,plan,case,job)
                view=json.loads(json.dumps(compact(replay)))
                assert view==compact(b)
                entries=P.reconstruct(p,plan,case,job)[0][0]
                start=P.array(case["history_record"]["temperature_C"])-p.ambient
                verified=independent_spots(p,phy,entries,start)
                observed[b["digest"]]={"case":cid,"independent_spot_error":verified,"certificate":view,
                                       "uses":[]}
            observed[b["digest"]]["uses"].append(name)
        verification.extend(observed.values())
        for seed in BUDGET["seeds"]:
            samples={m:block[f"{seed}|{m}"] for m in methods}
            seed_plans=[[r["plan"] for r in item["records"] if r["op"]=="seed"] for item in samples.values()]
            assert all(k==seed_plans[0] for k in seed_plans[1:])
            seed_hashes=[[r.get("digest",r["status"]) for r in item["records"] if r["op"]=="seed"] for item in samples.values()]
            assert all(k==seed_hashes[0] for k in seed_hashes[1:])
            for ordinary in methods[:-1]:
                a,b=samples[ordinary],samples["Thermal-Search"]
                a_hash={r.get("digest") for r in a["records"] if r["within_budget"] and r.get("digest")}
                b_hash={r.get("digest") for r in b["records"] if r["within_budget"] and r.get("digest")}
                value={"case":cid,"seed":seed,"baseline":ordinary,"only_baseline_certified":len(a_hash-b_hash),
                         "only_thermal_certified":len(b_hash-a_hash),"shared_certified":len(a_hash & b_hash),
                         "baseline_safe_J":a["best"]["full_J"] if a["best"] else None,
                         "thermal_safe_J":b["best"]["full_J"] if b["best"] else None,
                         "baseline_first_s":a["incumbents"][0][0] if a["incumbents"] else None,
                         "thermal_first_s":b["incumbents"][0][0] if b["incumbents"] else None,
                         "thermal_best_edit":b["best"]["op"] if b["best"] else None}
                if a["best"] and b["best"]:
                    value["thermal_savings_fraction"]=1-b["best"]["full_J"]/a["best"]["full_J"]
                    value["same_safe_plan"]=int(a["best"]["digest"]==b["best"]["digest"])
                paired.append(value)
    write_csv("paired_summary.csv",paired)
    if repairs:
        write_csv("repair_cost.csv",repairs)
    write_json("certificates.json",verification)
    final={}
    for method in methods:
        subset=[r for r in counts if r["method"]==method]
        final[method]={"formal_runs":len(subset),"safe_runs":sum(bool(r["best_safe_J"]) for r in subset),
                      "first_safe_median_s":median(float(r["first_safe_s"]) for r in subset if r["first_safe_s"]),
                      "quality_hits":sum(bool(r["time_to_quality_s"]) for r in subset),
                      "quality_median_s":median(float(r["time_to_quality_s"]) for r in subset if r["time_to_quality_s"]),
                      "candidate_proposals":sum(int(r["generated_proposals"]) for r in subset),
                      "certified_runs":sum(int(r["completed_certifications"]) for r in subset),
                      "repair_attempts":sum(int(r["repair_certified"]) for r in subset),
                      "repair_success":sum(int(r["repair_safe"]) for r in subset),
                      "wall_total_s":sum(float(r["elapsed_s"]) for r in subset),
                      "cpu_total_s":sum(float(r["cpu_s"]) for r in subset),
                      "coverage": {t:sum(bool(r[f"safe_at_{t}s_J"]) for r in subset) for t in BUDGET["milestones_s"]}}
    pair_stats={}
    run_index={(r["case"],r["seed"],r["method"]):r for r in counts}
    for method in methods[:-1]:
        s=[r for r in paired if r["baseline"]==method]
        wins=Counter("tie" if abs(r["thermal_savings_fraction"])<=EPS else
                     "thermal" if r["thermal_savings_fraction"]>0 else "baseline"
                     for r in s if "thermal_savings_fraction" in r)
        pair_stats[method]={"wins":dict(wins),"same_safe_plan":sum(r.get("same_safe_plan",0) for r in s),
                            "different_certified_sets":sum(bool(r["only_baseline_certified"] or r["only_thermal_certified"]) for r in s)}
        at_cuts={}
        for value in BUDGET["milestones_s"]:
            outcomes=Counter()
            for r in s:
                a,b=(run_index[r["case"],str(r["seed"]),m][f"safe_at_{value}s_J"]
                     for m in (method,"Thermal-Search"))
                if a and b:
                    delta=float(a)-float(b)
                    outcomes["tie" if abs(delta)<=EPS else "thermal" if delta>0 else "baseline"]+=1
                else:
                    outcomes["baseline_only" if a else "thermal_only" if b else "neither"]+=1
            at_cuts[value]=dict(outcomes)
        pair_stats[method]["checkpoints"]=at_cuts
    write_json("formal_summary.json",{"methods":final,"pairing":pair_stats,
               "certified_deliveries":sum(len(r["uses"]) for r in verification),
               "unique_final_event_certificates":len(verification),"verified_identical_seeds":len(formal)*3})


if __name__=="__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("sources",type=Path)
    run(cli.parse_args().sources.resolve())

