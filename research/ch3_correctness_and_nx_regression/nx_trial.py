"""Paired NX confirmation, stricter limits on shared evidence, and C2 trace."""
from collections import defaultdict
from pathlib import Path
from statistics import median
import csv
import gzip
import json
import math
import sys

import campaign
from adapter import CorrectedPlanner, provenance, traced_beam
from boundary_core import CENTRAL, classify, coefficients
from confirmation import AdaptedInputs, get_model
from data_boundary import OUT as OLD, PRE, digest, pack, read
from diagnose import prepared
from frequency import gate

HERE = Path(__file__).resolve().parent
OUT = HERE / "results"
RULE = json.loads((HERE / "REGISTRATION.json").read_text(encoding="utf8"))

def write(name, rows):
    path = OUT / name
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + ".tmp")
    if path.suffix == ".json":
        temp.write_text(json.dumps(rows, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
                        encoding="utf8", newline="\n")
    else:
        import io
        rows = list(rows)
        text = io.StringIO(newline="")
        writer = csv.DictWriter(text, fieldnames=list(dict.fromkeys(k for r in rows for k in r)),
                                lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
        data = text.getvalue().encode("utf8")
        temp.write_bytes(gzip.compress(data, mtime=0) if path.suffix == ".gz" else data)
    temp.replace(path)

def manifest():
    old = json.loads((OLD / "independent_selection.json").read_text(encoding="utf8"))
    assert all(digest(OLD / k) == v for k, v in old["selection_evidence"].items())
    cert_files = ("independent_candidate_certificates.csv.gz", "original_C2_permissions_certificates.csv.gz")
    bank = defaultdict(list)
    fields = ("energy_J", "hot_lo_C", "hot_hi_C", "pcb_C", "pcb_lo_C",
              "history_peak_C", "history_pcb_hi_C", "performance_hot_hi_C")
    for i, name in enumerate(cert_files):
        for row in read(OLD / name):
            key = row.get("case") if i == 0 else ("L1" if row["permission"] == "fixed" else "L2")
            bank[key].append(row | {f: float(row[f]) if row.get(f) else None for f in fields})
    cases = old["cases"] + [
        row | {"case": "L1" if row["permission"] == "fixed" else "L2",
               "limit_C": 80, "ambient_C": int(row["ambient_C"])}
        for row in read(OLD / "original_C2_permissions.csv") if row["limit_C"] == "80"
    ]
    cases = [{k: c[k] for k in ("case", "pair", "flow", "s", "permission", "setting", "route",
                               "ambient_C", "limit_C", "entry", "model_kind", "stratum", "spec", "topology")}
             for c in cases]
    reclassified = []
    for c in cases:
        for limit in RULE["limits_C"]:
            candidates = bank[c["case"]]
            assert candidates and all(r["entry"] == c["entry"] for r in candidates)
            result = classify(candidates, limit)
            planned = (limit == 80 or (c["case"] in RULE["sensitivity_cases"] and result["history_legal"]
                                      and result["safe_n"] > 0))
            reclassified.append(c | result | {"margin_C": round(80-limit, 8), "planned": planned})
    assert len(cases) == 7
    write("margin_candidates.csv", reclassified)
    write("protocol_evidence.json", {"registration_sha256": digest(HERE / "REGISTRATION.json"),
        "previous_inputs": {k: digest(OLD / k) for k in (*cert_files, "independent_selection.json",
            "original_C2_permissions.csv", "independent_candidate_domain.csv.gz")},
        "adapter": provenance(), "cases": cases, "arm_order": campaign.ARMS,
        "planned_confirmation_trials": 63,
        "planned_sensitivity_trials": sum(r["planned"] and r["limit_C"] < 80 for r in reclassified)*9})
    return cases, reclassified

def planner_for(case):
    m = get_model(case)
    study = AdaptedInputs(case, m, CENTRAL, *coefficients(case["stratum"]))
    return CorrectedPlanner(study, case)

def trial_row(planner, case, arm, repeat, menu):
    row, layers, dp = planner.trial(arm, repeat)
    meta = {k: case[k] for k in ("case", "pair", "flow", "permission", "entry", "ambient_C", "limit_C")}
    meta.update(arm=arm, repeat=repeat, menu=menu, margin_C=round(80-float(case["limit_C"]), 8))
    meta.update(initial_C=pack(planner.initial.tolist()),
                history_hot_hi_C=planner.entry.get("history_hot_hi_C"))
    if row.get("actions"):
        n_dla = sum(sum(a[2:]) for a in json.loads(row["actions"]))
        row.update(requests_DLA=n_dla, requests_GPU=sum(map(sum, planner.counts)) - n_dla)
        if row["source"] == "DP":
            signature = pack(tuple(tuple(a[2:]) for a in json.loads(row["actions"])))
            matching = [x for x in dp if x["mapping"] == signature and x["counted_within_budget"]
                        and x["dp_status"] == "safe" and math.isclose(x["dp_J"], row["energy_J"], abs_tol=1e-9)]
            assert matching
            row["certified_OPP_paths"] = matching[0]["paths"]
    print(meta["case"], meta["limit_C"], menu, repeat, arm, row["safe"],
          row.get("energy_J"), round(row["total_s"], 3), flush=True)
    joined = {k: meta[k] for k in ("case", "permission", "limit_C", "arm", "repeat", "menu")}
    return meta | row, [joined | v for v in layers], [joined | v for v in dp]

def execute(case, planner, repeats, menu):
    key = f"{case['case']}_{float(case['limit_C']):g}_{menu}"
    raw = OUT / "parts" / f"{key}_complete.json"
    if raw.exists():
        checks = json.loads(raw.read_text())
        assert all(digest(OUT / k) == v for k, v in checks.items())
        return
    runs, layers, dp = [], [], []
    for repeat in repeats:
        for shift in range(len(campaign.ARMS)):
            arm = campaign.ARMS[(repeat - 1 + shift) % len(campaign.ARMS)]
            r, t, d = trial_row(planner, case, arm, repeat, menu)
            runs.append(r)
            layers.extend(t)
            dp.extend(d)
    names = [f"parts/{key}_{suffix}" for suffix in ("runs.csv", "layers.csv.gz", "dp.csv.gz")]
    for name, rows in zip(names, (runs, layers, dp)):
        write(name, rows)
    write(f"parts/{key}_complete.json", {n:digest(OUT/n) for n in names})

def combine(stem, cases, menu):
    runs, layers, dp = [], [], []
    for c in cases:
        key = f"{c['case']}_{float(c['limit_C']):g}_{menu}"
        for suffix, rows in (("runs.csv", runs), ("layers.csv.gz", layers), ("dp.csv.gz", dp)):
            rows.extend(read(OUT / "parts" / f"{key}_{suffix}"))
    write(f"{stem}_runs.csv", runs)
    write(f"{stem}_layers.csv.gz", layers)
    write(f"{stem}_dp.csv.gz", dp)
    return runs

def trace(cases):
    _, old_case, old, _, witness = prepared()
    original = CorrectedPlanner(old.study, old_case)
    rebuilt = planner_for(next(c for c in cases if c["case"] == "L2"))
    assert original.initial.shape == rebuilt.initial.shape
    trace_rows, menus, paths, sources, nominations = [], [], [], [], []
    for menu, planner in (("archived", original), ("rebuilt", rebuilt)):
        direct, _, _ = planner.certificate(witness, trace=True)
        sources.append({"menu": menu, "initial_C": pack(planner.initial.tolist()), **direct})
        for j, (rate, move) in enumerate(zip(planner.counts, witness), 1):
            options = planner.proposals[rate]
            match = next((i for i,v in enumerate(options, 1) if v[0]==move), None)
            menus.append(dict(menu=menu, window=j, count_A=rate[0], count_B=rate[1], action=pack(move),
                              menu_size=len(options), menu_rank=match))
        for rep in RULE["repeats"]:
            for guided in (True, False):
                def observe(window, children, chosen, width, keys, saturation):
                    expected = witness[:window+1]
                    match = next((n for n in children if n.recipe == expected), None)
                    ranks = [next((i for i, n in enumerate(sorted(children, key=key), 1)
                                   if n.recipe == expected), None) for key in keys]
                    trace_rows.append(dict(menu=menu, repeat=rep, guided=guided, window=window+1,
                        arrived=match is not None, retained=expected in chosen, width=width,
                        saturation=saturation, extra_width=int(6*saturation),
                        base_width=campaign.RULE["beam_start"]+window,
                        risk=match.risk if match is not None else None,
                        drain=match.drain if match is not None else None,
                        energy_J=match.energy if match is not None else None,
                        last_node_C=pack(match.x.tolist()) if match is not None else None,
                        rank_1=ranks[0], rank_2=ranks[1], rank_3=ranks[2], rank_4=ranks[3]))
                got, _ = traced_beam(planner, guided, rep, observe)
                expected, _ = planner.beam(guided, rep, lambda: 0)
                assert [x.recipe for x in got] == [x.recipe for x in expected]
                todo = [x for x in trace_rows if (x["menu"], x["repeat"], x["guided"]) == (menu, rep, guided)]
                paths.append(dict(menu=menu, repeat=rep, guided=guided,
                    first_not_retained=next((x["window"] for x in todo if not x["retained"]),None),
                    first_pruned=next((x["window"] for x in todo if x["arrived"] and not x["retained"]),None),
                    terminal_exact=any(p.recipe==witness for p in got),
                    terminal_same_mapping=any(all(a[2:] == b[2:] for a,b in zip(p.recipe,witness)) for p in got)))
    execute(old_case | {"case":"C2"}, original, [1], "archived")
    for menu, files in (("archived", ["parts/C2_80_archived"]), ("rebuilt", ["parts/L2_80_rebuilt"])):
        witness_mapping = pack(tuple(a[2:] for a in witness))
        for f in files:
            for row in read(OUT / (f + "_dp.csv.gz")):
                if row["mapping"] == witness_mapping:
                    nominations.append(row)
    for row in paths:
        arms = ("full", "ordinary_dp") if row["guided"] else ("no_search_guide",)
        row["nominated_same_mapping"] = any(
            x["menu"] == row["menu"] and int(x["repeat"]) == row["repeat"] and x["arm"] in arms
            for x in nominations) if row["menu"] == "rebuilt" or row["repeat"] == 1 else None
    for name,rows in (("C2_direct.csv",sources),("C2_menu.csv",menus),("C2_trace.csv",trace_rows),
                      ("C2_path_summary.csv",paths),("C2_nominations.csv",nominations)):
        write(name, rows)
    combine("C2_archived", [old_case | {"case": "C2"}], "archived")

def summarize(rows):
    grouped = defaultdict(list)
    for r in rows:
        grouped[r["case"],float(r["limit_C"]),r["arm"]].append(r)
    table = []
    for (case, limit, arm), records in sorted(grouped.items()):
        safe = [r for r in records if r["safe"] == "True"]
        entry = records[0]
        metrics = {}
        for field in ("first_s","total_s","energy_J","peak_C","slack_ms","requests_GPU","requests_DLA"):
            eligible = records if field == "total_s" else safe
            values = [float(r[field]) for r in eligible if r.get(field)]
            metrics["median_"+field] = median(values) if values else None
        table.append(dict(case=case, limit_C=limit, permission=entry["permission"], flow=entry["flow"],
            arm=arm, safe=len(safe), trials=len(records), overruns=sum(float(r["budget_overrun_s"]) > 0 for r in records),
            **metrics))
    write("algorithm_summary.csv", table)

def main():
    if "--cpu" in sys.argv:
        import psutil
        cpu = int(sys.argv[sys.argv.index("--cpu")+1])
        psutil.Process().cpu_affinity([cpu])
    if "--archived" in sys.argv:
        gate()
        _, case, baseline, _, _ = prepared()
        execute(case | {"case":"C2"}, CorrectedPlanner(baseline.study,case), [1], "archived")
        return
    if "--only" in sys.argv:
        spec = sys.argv[sys.argv.index("--only")+1].split(",")
        evidence = json.loads((OUT / "protocol_evidence.json").read_text(encoding="utf8"))
        assert evidence["registration_sha256"] == digest(HERE / "REGISTRATION.json")
        assert all(digest(OLD / f) == h for f,h in evidence["previous_inputs"].items())
        rows = read(OUT / "margin_candidates.csv")
        for item in spec:
            case_id, limit = item.split(":")
            c = next(c for c in evidence["cases"] if c["case"] == case_id)
            allowed = next(r for r in rows if r["case"] == case_id and float(r["limit_C"]) == float(limit))
            assert allowed["planned"] == "True"
            c = c | {"limit_C":float(limit)}
            execute(c, planner_for(c), RULE["repeats"], "rebuilt")
        return
    cases, margin = manifest()
    if "--select" in sys.argv:
        return
    write("native_dp_gate.csv", gate())
    if "--merge-only" not in sys.argv:
        for c in cases:
            execute(c, planner_for(c), RULE["repeats"], "rebuilt")
    confirmation = combine("confirmation", cases, "rebuilt")
    trace(cases)
    if "--confirmation-only" in sys.argv:
        return
    timed = [{k:r[k] for k in cases[0]} for r in margin if r["limit_C"] < 80 and r["planned"]]
    if "--merge-only" not in sys.argv:
        for c in timed:
            execute(c, planner_for(c), RULE["repeats"], "rebuilt")
    sensitivity = combine("margin", timed, "rebuilt") if timed else []
    summarize(confirmation + sensitivity)

if __name__ == "__main__":
    main()
