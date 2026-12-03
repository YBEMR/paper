"""Validate comparisons and compute paired mechanism attribution."""

import argparse
from collections import Counter, defaultdict
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
from statistics import median

from catalog import LEGACY, OUT, STANDARD, csv_rows, save, write_json
from windows import POLICIES
from witnesses import GROUPS, parse_recipe

PROTOCOLS = ("full_menu_per_prefix","equal_evaluations")


def is_safe(r):
    return r.get("disposition")=="safe_witness"


def consume_rows(rows, field):
    return [float(r[field]) for r in rows if r.get(field)]


def aggregate(rows,metadata):
    valid = [r for r in rows if is_safe(r)]
    events = consume_rows(rows,"evaluated")
    first = consume_rows(valid,"first_safe_s")
    energy = consume_rows(valid,"energy_j")
    slack = consume_rows(valid,"minimum_deadline_slack_s")
    heat = consume_rows(valid,"hot_hi")
    plate = consume_rows(valid,"ttp_hi")
    return metadata | dict(cells=len(rows),safe=len(valid),estimated_hot_terminal=sum(int(r.get("proved_hot_terminal") or 0) for r in rows),
        budget_exhausted=sum(r["disposition"]=="budget_exhausted" for r in rows),
        no_witness=sum(r["disposition"]=="heuristic_no_witness" for r in rows),
        total_evaluations=int(sum(events)),median_evaluations=median(events),
        median_total_s=median(consume_rows(rows,"total_s")),
        median_first_safe_s=median(first) if first else "", median_safe_j=median(energy) if energy else "",
        minimum_slack_ms=min(slack)*1000 if slack else "", minimum_hot_margin_c=97-max(heat) if heat else "",
        minimum_ttp_margin_c=80-max(plate) if plate else "")


def paired_comparisons(rows):
    study = defaultdict(dict)
    for r in rows:
        study[r["id"],r["protocol"]][r["policy"]] = r
    detail = []
    for (key,protocol),group in sorted(study.items()):
        for control,treatment in GROUPS:
            c,t = group[control],group[treatment]
            c_safe,t_safe = is_safe(c),is_safe(t)
            matched = c["evaluated"] == t["evaluated"]
            detail.append(dict(id=key,entry=c["entry"],mode=c["mode"],rpa=c["rpa"],flow=c["flow"],
                protocol=protocol,control=control,treatment=treatment,control_safe=int(c_safe),treatment_safe=int(t_safe),
                same_evaluations=int(matched),eval_control=int(c["evaluated"]),eval_treatment=int(t["evaluated"]),
                safe_delta=int(t_safe)-int(c_safe),
                energy_delta_j=float(t["energy_j"])-float(c["energy_j"]) if c_safe and t_safe else "",
                first_safe_delta_s=float(t["first_safe_s"])-float(c["first_safe_s"]) if c_safe and t_safe else "",
                control_disposition=c["disposition"],treatment_disposition=t["disposition"]))
    summary = []
    for protocol,(control,treatment) in product(PROTOCOLS,GROUPS):
        subset = [r for r in detail if (r["protocol"],r["control"],r["treatment"])==(protocol,control,treatment)]
        assert len(subset)==48
        for scope in ("all","warm","equal_evaluated_only"):
            group = subset if scope=="all" else [r for r in subset if
                    (r["entry"]=="warm" if scope=="warm" else r["same_evaluations"])]
            energy = [r["energy_delta_j"] for r in group if r["energy_delta_j"]!=""]
            summary.append(dict(protocol=protocol,control=control,treatment=treatment,scope=scope,cells=len(group),
                newly_safe=sum(r["safe_delta"]==1 for r in group),lost_safe=sum(r["safe_delta"]==-1 for r in group),
                double_safe=len(energy),energy_lowered=sum(x<-1e-6 for x in energy),
                energy_increased=sum(x>1e-6 for x in energy),median_delta_j=median(energy) if energy else "",
                minimum_delta_j=min(energy) if energy else "",maximum_delta_j=max(energy) if energy else ""))
    save(OUT,"paired_mechanisms",detail)
    save(OUT,"paired_mechanism_summary",summary)
    return detail,summary


def verify(scratch):
    registered = json.loads(STANDARD.read_text(encoding="utf8"))
    matrix = csv_rows(OUT/"mechanism_results.csv")
    hard = csv_rows(OUT/"hard_results.csv")
    probe = csv_rows(OUT/"probe_results.csv")
    posterior = csv_rows(OUT/"posterior_results.csv")
    row_targets = {(row["id"],p,m) for row,p,m in product(registered["finite"],PROTOCOLS,POLICIES)}
    assert {(r["id"],r["protocol"],r["policy"]) for r in matrix}==row_targets and len(matrix)==480
    assert len(probe)==36 and len(posterior)==24 and len(hard)==15
    source = csv_rows(LEGACY/"results/transitions.csv")
    conditions = {(r["mode"],r["rpa"],r["flow"],r["entry"]) for r in source}
    assert len(conditions)==48 and conditions=={(r["mode"],r["rpa"],r["flow"],r["entry"]) for r in matrix}
    group = defaultdict(list)
    for r in csv_rows(OUT/"mechanism_layers.csv.gz"):
        group[r["id"],r["protocol"],r["policy"]].append(r)
    matched = []
    for key in row_targets:
        assert len(group[key])>=1
    counts = {}
    for r in matrix:
        key = r["id"],r["protocol"],r["policy"]
        layers = group[key]
        assert sum(int(v["evaluated"]) for v in layers)==int(r["evaluated"])
        assert all(int(v["retained_paths"])<=POLICIES[r["policy"]][0] or int(v["layer"])==16 for v in layers)
        if r["protocol"]=="equal_evaluations":
            counts.setdefault(r["id"],[]).append(int(r["evaluated"]))
            assert all(int(v["offered_pairs"])==int(v["generated_actions"]) for v in layers)
    for scenario,values in counts.items():
        assert len(values)==5
        matched.append(dict(id=scenario, exact_match=int(len(set(values))==1), minimum_evaluations=min(values),
                            maximum_evaluations=max(values),values="/".join(map(str,values))))
    cert_rows = []
    for stage,rows in (("mechanism",matrix),("probe",probe),("hard",hard)):
        for r in rows:
            if not is_safe(r):
                assert not r["recipe"]
                continue
            stress = stage=="hard"
            folder = scratch/stage/r["id"]
            tag = ("exact_receipts" if r["policy"]=="bounded_exact" else r["tier"]+"_receipts") if stress else (
                r["protocol"]+"_"+r["policy"]+"_receipt")
            raw = (folder/(tag+".jsonl")).read_bytes()
            receipts = [json.loads(line) for line in raw.splitlines()]
            last = receipts[-1]
            recipe = parse_recipe(r["recipe"])
            assert len(recipe)==16 and last["recipe"]==[[a.gpu,a.dla,a.a,a.b] for a in recipe]
            assert last["elapsed_before_write_s"]<=float(r["first_safe_s"])+1e-8
            assert last["evidence"]["independent"]==r["independent"]=="safe"
            assert abs(last["evidence"]["energy_j"]-float(r["energy_j"]))<1e-8
            assert 0<float(r["first_safe_s"])<=float(r.get("duration_budget_s") or r.get("time_limit_s"))
            assert float(r["hot_hi"])<=97 and float(r["ttp_hi"])<=80 and float(r["power_w"])<=40+1e-9
            assert float(r["minimum_inclusive_slack_s"])>=-1e-9 and float(r["energy_error_j"])<1e-7
            cert_rows.append(dict(stage=stage,id=r["id"],protocol=r["protocol"],policy=r["policy"],tier=r["tier"],
                  receipt_sha256=sha256(raw).hexdigest(),timing_s=r["first_safe_s"],certificate_status=r["independent"]))
    assert any(r["policy"]=="bounded_exact" and is_safe(r) for r in hard)
    assert all(r["independent"] in ("safe","hot") and r["independent"]==r["status"]
               for r in posterior if r.get("status")!="deadline")
    policies = []
    for protocol,policy,entry in product(PROTOCOLS,POLICIES,("all","idle","warm")):
        x = [r for r in matrix if (r["protocol"],r["policy"])==(protocol,policy) and
             (entry=="all" or entry==r["entry"])]
        policies.append(aggregate(x,dict(protocol=protocol,policy=policy,entry=entry)))
    save(OUT,"mechanism_summary",policies)
    save(OUT,"matched_eval_audit",matched)
    save(OUT,"certified_receipts",cert_rows)
    _,pair = paired_comparisons(matrix)
    validation = dict(mechanism_rows=len(matrix),comparison_cells=len(registered["finite"]),
        hard_cases=sum(bool(r["difficult"]) for r in registered["finite"]), hard_attempts=len(hard),
        supplemental_97_rows=len(probe),posterior_99_rows=len(posterior),independent_success_receipts=len(cert_rows),
        exact_matched_evaluation_conditions=sum(r["exact_match"] for r in matched),
        total_pair_summaries=len(pair),trial_shards=len(list((OUT/"trials").glob("*.csv.gz"))))
    write_json(OUT/"validation.json",validation)
    print(json.dumps(validation,indent=2))


if __name__=="__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--scratch",type=Path,required=True)
    verify(parser.parse_args().scratch.resolve())
