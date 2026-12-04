"""Build coverage, paired-energy and archived-pool summaries from closed receipts."""

import argparse
from collections import Counter, defaultdict
import gzip
import json
from pathlib import Path
from statistics import mean, median

from electrical import HERE, THERMAL
from replay_pool import read_csv, read_json, write_csv, write_json
from trial_metrics import CUTS


def previous_rows(name):
    raw = THERMAL/"results"/(name+".csv")
    if raw.is_file():
        return read_csv(raw)
    import csv
    rows = []
    for path in sorted((THERMAL/"results/details"/name).glob("*.csv.gz")):
        with gzip.open(path,"rt",encoding="utf-8") as stream:
            rows.extend(csv.DictReader(stream))
    assert rows,name
    return rows


def summarize_pool(directory, out, reuse_base=True):
    data = defaultdict(list)
    paths = sorted(path for path in directory.glob("pool_*/*[0-9].jsonl.gz")
                   if path.parent.name!="pool_N02" or not (directory/"pool_N02_prefix").is_dir())
    for path in paths:
        assert (path.parent/"ledger.json").exists(), path
        with gzip.open(path,"rt",encoding="utf-8") as stream:
            for line in stream:
                row = json.loads(line)
                if row["model"]!="Base" or not reuse_base:
                    data[row["model"],row["case"]].append(row)
    if reuse_base:
        members = {r["plan"]:r for r in previous_rows("pool_manifest")}
        for row in previous_rows("replay"):
            if row["model"]=="Base":
                data["Base",row["case"]].append(dict(row,archive_plan=row["plan"],
                     evaluated_plan_sha256=row["plan"],npu_requests=members[row["plan"]]["npu_requests"],
                     schedule_mode="previous_thermal_study_same_base",
                     **{k:float(row[k]) for k in ("energy_J","E35_J","temperature_J","peak_C_upper",
                                                  "reset_peak_C_upper")}))
    summary = []
    identities = {}
    for (model,case),rows in sorted(data.items()):
        assert len({r["archive_plan"] for r in rows})==len(rows), (model,case)
        legal = [r for r in rows if r["status"]!="NO_TIMING_LEGAL_REBUILD"]
        safe = [r for r in legal if r["status"]=="SAFE"]
        cold = [r for r in legal if r["reset_status"]=="SAFE"]
        lowest = min(legal,key=lambda r:r["energy_J"],default={})
        cool = min(legal,key=lambda r:r["peak_C_upper"],default={})
        safe_best = min(safe,key=lambda r:r["energy_J"],default={})
        npu = [(r.get("npu_A"),r.get("npu_B"),r.get("A"),r.get("B")) for r in legal if "A" in r]
        identities[model,case] = {r["evaluated_plan_sha256"] for r in legal}
        summary.append(dict(model=model,case=case,schedule_mode=rows[0]["schedule_mode"],
            old_candidates=len(rows),legal_candidates=len(legal),legal_ratio=len(legal)/len(rows),
            safe_candidates=len(safe),safe_ratio=len(safe)/len(legal) if legal else "",
            hot=sum(r["status"]=="HOT" for r in legal),
            unresolved=sum(r["status"]=="UNRESOLVED" for r in legal),
            outside_model=sum(r["status"]=="OUT_OF_MODEL" for r in legal),
            reset_safe=len(cold),reset_false_safe=sum(r["status"]=="HOT" for r in cold),
            reset_potential_false_safe=sum(r["status"]!="SAFE" for r in cold),
            reset_max_peak_shift_C=max((r["peak_C_upper"]-r["reset_peak_C_upper"] for r in legal),default=""),
            min_energy_plan=lowest.get("evaluated_plan_sha256",""),min_energy_J=lowest.get("energy_J",""),
            min_energy_peak_C=lowest.get("peak_C_upper",""),min_peak_plan=cool.get("evaluated_plan_sha256",""),
            min_peak_C=cool.get("peak_C_upper",""),min_safe_plan=safe_best.get("evaluated_plan_sha256",""),
            min_safe_J=safe_best.get("energy_J",""),safety_energy_premium_J=
                safe_best["energy_J"]-lowest["energy_J"] if safe_best else "",
            mean_npu_A=mean(a/aa for a,b,aa,bb in npu) if npu else "",
            mean_npu_B=mean(b/bb for a,b,aa,bb in npu) if npu else "",
            min_safe_npu_A=safe_best["npu_A"]/safe_best["A"] if "A" in safe_best else "",
            min_safe_npu_B=safe_best["npu_B"]/safe_best["B"] if "B" in safe_best else "",
            min_safe_cpu_pre_util=safe_best["utilization"][0] if "utilization" in safe_best else "",
            min_safe_cpu_post_util=safe_best["utilization"][1] if "utilization" in safe_best else "",
            min_safe_gpu_util=safe_best["utilization"][2] if "utilization" in safe_best else "",
            min_safe_npu_util=safe_best["utilization"][3] if "utilization" in safe_best else ""))
    if summary:
        if len(summary)==84:
            expected = Counter(r["case"] for r in previous_rows("pool_manifest"))
            assert {r["case"]:r["old_candidates"] for r in summary if r["model"]=="Base"}==dict(expected)
            assert all(r["old_candidates"]==expected[r["case"]] for r in summary)
        write_csv(out/"pool_summary.csv",summary)
    return summary, identities


def summarize_formal(jobs, out, identities):
    runs = set()
    cells, beams, hosts = [], [], []
    for job in jobs:
        model,group = job["model"],job["group"]
        assert (model,group) not in runs
        runs.add((model,group))
        rows = job["trials"]
        keys = {(r["case"],r["method"],r["repeat"]) for r in rows}
        assert len(keys)==len(rows)
        if job["conclusion"]=="success":
            assert len(rows)==job["account"]["count"]
            for case in {r["case"] for r in rows}:
                assert len({r["core"] for r in rows if r["case"]==case})==1
        for row in rows:
            assert row["model"]==model and row["safe_at_60"]==row["safe"]
            cuts = [row[f"safe_at_{t}"] for t in CUTS]
            assert cuts==sorted(cuts)
            if row["safe"]:
                assert 0<=row["first_safe_s"]<=60 and row["best_peak_C"]<=80 and row["best_energy_J"]>0
                if group=="fixed" and (model,row["case"]) in identities:
                    ids = identities[model,row["case"]]
                    row["first_safe_outside_evaluated_pool"] = int(row["first_plan"] not in ids)
                    row["best_safe_outside_evaluated_pool"] = int(row["best_plan"] not in ids)
            row.setdefault("first_safe_outside_evaluated_pool","")
            row.setdefault("best_safe_outside_evaluated_pool","")
            cells.append(dict(**row,group=group,run_id=job["run_id"],job_id=job["job_id"]))
        beams.extend(dict(**row,group=group) for row in job.get("beams",[]))
        hosts.append({k:v for k,v in job.items() if k not in ("trials","beams")})
    declared = {(r["model"],r["group"],r["case"],r["method"],int(r["repeat"]))
                for r in read_csv(HERE/"matrix.csv")}
    seen = {(r["model"],r["group"],r["case"],r["method"],r["repeat"]) for r in cells}
    assert len(seen)==len(cells) and seen<=declared and len(declared)==540
    if cells:
        write_csv(out/"formal_cells.csv",sorted(cells,key=lambda r:(r["group"],r["model"],r["case"],r["order"])))
    if beams:
        write_csv(out/"beam_pairs.csv",beams)
    missing = sorted(declared-seen)
    if missing:
        write_csv(out/"unobserved.csv",[dict(zip(("model","group","case","method","repeat"),x)) for x in missing])
    write_json(out/"run_ledger.json",dict(jobs=hosts,expected_cells=len(declared),recorded_cells=len(seen),
               nominal_recorded_seconds=60*len(seen),actual_cpu_seconds=sum(r["cpu_s"] for r in cells),
               unobserved=len(missing), outcomes=dict(Counter(r["outcome"] for r in cells)),
               stop_reasons=dict(Counter(r["stop"] for r in cells))))
    return cells


def coverage_and_pairs(cells, out):
    tree = defaultdict(list)
    model_groups = defaultdict(list)
    for r in cells:
        tree[r["model"],r["group"],r["method"],r["case"]].append(r)
        model_groups[r["model"],r["group"],r["method"]].append(r)
    flow = []
    for (model,group,method,case),rows in sorted(tree.items()):
        safe = [r for r in rows if r["safe"]]
        flow.append(dict(model=model,group=group,method=method,case=case,n=len(rows),
                    safe=len(safe),reliable=int(len(safe)>=2) if len(rows)==3 else "",
                    **{f"reliable_at_{t}":int(sum(r[f"safe_at_{t}"] for r in rows)>=2) if len(rows)==3 else ""
                       for t in CUTS},
                    median_first_safe_s=median(r["first_safe_s"] for r in safe) if safe else "",
                    median_safe_energy_J=median(r["best_energy_J"] for r in safe) if safe else "",
                    first_safe_outside_evaluated_pool=sum(r["first_safe_outside_evaluated_pool"]==1 for r in rows),
                    best_safe_outside_evaluated_pool=sum(r["best_safe_outside_evaluated_pool"]==1 for r in rows)))
    by_method = defaultdict(list)
    for row in flow:
        by_method[row["model"],row["group"],row["method"]].append(row)
    coverage = []
    for (m,g,a),rows in sorted(by_method.items()):
        raw = model_groups[m,g,a]
        nsearch = sum(r["unique_search_certified"] for r in raw)
        hsearch = sum(r["unique_search_hot"] for r in raw)
        all_cert = sum(r["certified"] for r in raw)
        coverage.append(dict(model=m,group=g,method=a, registered_flows=4 if g=="fixed" else 1,
            observed_flows=len(rows),complete_flows=sum(row["n"]==3 for row in rows),
            trials=len(raw),safe_deliveries=sum(row["safe"] for row in rows),
            reliable_safe_flows=sum(row["reliable"]==1 for row in rows),
            first_safe_outside_evaluated_pool=sum(row["first_safe_outside_evaluated_pool"] for row in rows),
            best_safe_outside_evaluated_pool=sum(row["best_safe_outside_evaluated_pool"] for row in rows),
            search_legal=sum(r["search_legal"] for r in raw),search_certified_unique_by_trial=nsearch,
            search_hot_unique_by_trial=hsearch,search_hot_ratio=hsearch/nsearch if nsearch else "",
            certified=all_cert,hot=sum(r["hot"] for r in raw),faults=sum(r["outcome"]=="fault" for r in raw),
            out_of_model=sum(r["out_of_model"] for r in raw),unresolved=sum(r["unresolved"] for r in raw),
            **{f"reliable_at_{t}":sum(row[f"reliable_at_{t}"]==1 for row in rows) for t in CUTS}))
    pairs = []
    by_trial = {(r["model"],r["group"],r["case"],r["repeat"],r["method"]):r for r in cells}
    for (m,g,c,rep,arm),other in sorted(by_trial.items()):
        base = by_trial.get((m,g,c,rep,"Full"))
        if arm=="Full" or base is None:
            continue
        a,b = by_method[m,g,"Full"],by_method[m,g,arm]
        common_reliable = bool(next(r for r in a if r["case"]==c)["reliable"]==1
                               and next(r for r in b if r["case"]==c)["reliable"]==1)
        both = bool(base["safe"] and other["safe"])
        pairs.append(dict(model=m,group=g,case=c,repeat=rep,other=arm,common_reliable=int(common_reliable),
            full_safe=base["safe"],other_safe=other["safe"],full_first_s=base["first_safe_s"],
            other_first_s=other["first_safe_s"],full_energy_J=base["best_energy_J"],
            other_energy_J=other["best_energy_J"],full_saving_pct=
                100*(other["best_energy_J"]-base["best_energy_J"])/other["best_energy_J"]
                if both and common_reliable else "",
            full_time_delta_s=base["first_safe_s"]-other["first_safe_s"] if both else ""))
    for file,data in (("formal_flow_summary.csv",flow),("formal_coverage.csv",coverage),
                      ("formal_trial_pairs.csv",pairs)):
        if data:
            write_csv(out/file,data)
    return flow,coverage,pairs


def main(args):
    args.output.mkdir(parents=True,exist_ok=True)
    pool, identities = summarize_pool(args.directory,args.output)
    print("POOL_GROUPS",len(pool),flush=True)
    if args.jobs:
        jobs = json.loads(gzip.decompress(args.jobs.read_bytes())) if args.jobs.suffix==".gz" else read_json(args.jobs)
        cells = summarize_formal(jobs,args.output,identities)
        coverage_and_pairs(cells,args.output)
        print("RUN_ROWS",len(cells),flush=True)
    if args.paired:
        for field,filename in (("pairs","same_mapping_dp.csv"),("skipped","dp_ineligible_start.csv"),
                               ("base_regression","base_certificate_regression.csv")):
            rows = read_json(args.paired).get(field,[])
            if rows:
                write_csv(args.output/filename,rows)
        write_json(args.output/"diagnostic_account.json",read_json(args.paired)["accounts"])


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory",type=Path,required=True)
    parser.add_argument("--output",type=Path,required=True)
    parser.add_argument("--jobs",type=Path)
    parser.add_argument("--paired",type=Path)
    main(parser.parse_args())
