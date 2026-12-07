"""Join frozen outcomes offline, and summarize only matched deadline trials."""

import argparse
from collections import defaultdict
import csv
import hashlib
import json
from pathlib import Path
from statistics import median
import sys

TOLS = (0., .25, .5, 1., 2.)
BATCHES = ("screen_sweep", "cold_screen", "implementation", "matrix", "flow", "warm", "cold", "hard", "diagnostic")


def table(path):
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def middle(rows, field):
    values = [r[field] for r in rows if r.get(field) is not None]
    return median(values) if values else None


def grouped(rows, keys):
    groups = defaultdict(list)
    for row in rows:
        groups[tuple(row[k] for k in keys)].append(row)
    return sorted(groups.items(), key=lambda item: str(item[0]))


def overview(rows, keys):
    for label, group in grouped(rows, keys):
        out = dict(zip(keys, label), runs=len(group), safe=sum(r["safe"] for r in group),
                   returned_safe=sum(r["returned_safe"] for r in group),
                   reference_count=sum(r["reference_J"] is not None for r in group),
                   overruns=sum(r["wall_overrun_s"] > 0 for r in group),
                   max_overrun_s=max(r["wall_overrun_s"] for r in group))
        for tol in TOLS:
            mark = f"time_{tol:g}pct_s"
            known = [r for r in group if r.get(mark) is not None]
            out[f"hit_{tol:g}pct"] = len(known)
            out[f"returned_hit_{tol:g}pct"] = sum(r["returned_safe"] for r in known)
            out["median_" + mark] = middle(known, mark)
        for key in ("first_safe_s", "final_J", "final_gap_pct", "elapsed_s", "wall_overrun_s",
                    "checks", "seeds", "tuning", "dp_s", "evaluate_s", "menu_s", "cleanup_s"):
            out["median_" + key] = middle(group, key)
        yield out


def baseline_pairs(rows):
    chosen = [r for r in rows if r["batch"] in ("flow", "warm", "cold", "hard")]
    for key, group in grouped(chosen, ("batch", "budget_s", "tag", "repeat")):
        methods = {r["arm"]: r for r in group}
        assert len(methods) == len(group)
        if "selected" not in methods:
            continue
        test = methods["selected"]
        for arm, ref in methods.items():
            if arm == "selected":
                continue
            yield dict(zip(("batch", "budget_s", "tag", "repeat"), key), against=arm), test, ref


def paired(rows):
    for key, test, ref in baseline_pairs(rows):
        for metric in ["first_safe_s", *(f"time_{tol:g}pct_s" for tol in TOLS)]:
            left, right = test.get(metric), ref.get(metric)
            both = left is not None and right is not None
            yield dict(**key, metric=metric, selected_s=left, baseline_s=right,
                       delta_s=left-right if both else None, common=int(both),
                       selected_only=int(left is not None and right is None),
                       baseline_only=int(left is None and right is not None))


def final_energy(rows):
    pairs = []
    for key, test, ref in baseline_pairs(rows):
        both = test["safe"] and ref["safe"]
        delta = 100*(test["final_J"]/ref["final_J"]-1) if both else None
        on_time = bool(test["returned_safe"] and ref["returned_safe"])
        pairs.append(dict(**key, delta_pct=delta, returned_delta_pct=delta if on_time else None))
    keys = ("batch", "budget_s", "against")
    for label, group in grouped(pairs, keys):
        yield dict(zip(keys, label), pairs=len(group),
                   common_safe=sum(r["delta_pct"] is not None for r in group),
                   common_returned=sum(r["returned_delta_pct"] is not None for r in group),
                   median_final_delta_pct=middle(group, "delta_pct"),
                   median_on_time_delta_pct=middle(group, "returned_delta_pct"))


def pair_overview(pairs):
    keys = ("batch", "budget_s", "against", "metric")
    for label, rows in grouped(pairs, keys):
        paired_rows = [r for r in rows if r["common"]]
        yield dict(zip(keys, label), pairs=len(rows), common=len(paired_rows),
                   selected_only=sum(r["selected_only"] for r in rows),
                   baseline_only=sum(r["baseline_only"] for r in rows),
                   median_selected_s=middle(paired_rows, "selected_s"),
                   median_baseline_s=middle(paired_rows, "baseline_s"),
                   median_paired_delta_s=middle(paired_rows, "delta_s"))


def estimates(actions):
    sampled = [r for r in actions if r.get("left_s") is not None and "actual_s" in r]
    keys = ("batch", "budget_s", "arm", "configuration")
    for label, rows in grouped(sampled, keys):
        yield dict(zip(keys, label), calls=len(rows),
                   underestimated=sum(r["estimate_s"] < r["actual_s"] for r in rows),
                   crossed_deadline=sum(r["left_s"] < r["actual_s"] for r in rows),
                   median_error_s=median(r["estimate_s"]-r["actual_s"] for r in rows),
                   median_actual_s=middle(rows, "actual_s"))


def gather(args, base):
    if args.published:
        entries = []
        for path in sorted(args.published.glob("part_*.json.gz")):
            entries.extend(base.load(path).values())
        records = [(run["id"], run["input_batch"], dict(run, evidence={
            key: item["plans"][key] for key in run["plan_keys"]}))
                   for item in entries for run in item["runs"]]
        return [(phase, row) for _, phase, row in sorted(records)]
    source = []
    for phase in BATCHES:
        paths = sorted((args.inputs / phase).glob("*.json.gz"))
        for path in paths:
            blob = base.load(path)
            if not any(r.get("warmup") for r in blob.get("runs", ())) and ".child" in path.name:
                continue
            if "selection" not in blob or "runs" not in blob:
                continue
            warmup = next((r["elapsed_s"] for r in blob["runs"] if r.get("warmup")), None)
            for row in blob["runs"]:
                if not row.get("warmup"):
                    source.append((phase, dict(row, origin_file=path.name, warmup_s=warmup,
                                               libraries=blob["libraries"])))
    return source


def analyze(args, base):
    refs = {r["tag"]: r for r in table(args.root / "freeze/conditions.csv")}
    out = args.output
    out.mkdir(parents=True, exist_ok=True)
    path = out / "evidence"
    path.mkdir(exist_ok=True)
    per_case, context = {}, {}
    conditions, events, actions, matrix = [], [], [], []

    for index, (phase, run) in enumerate(gather(args, base), 1):
        tag, arm = run["tag"], run["arm"]
        ref, actual = refs[tag], run["result"]
        budget, elapsed = run["budget_s"], run["elapsed_s"]
        if "jobs_hash" in actual:
            assert actual["jobs_hash"] == ref["jobs_hash"], (tag, arm)
            context[tag] = {k: actual[k] for k in ("jobs_hash", "entry", "history", "H_ticks", "initial_rise_K")}
        assert run["case"]["limit_C"] == float(ref["limit_C"])
        reference = float(ref["J"]) if ref["J"] else None
        gap_time = max(0., elapsed-budget) if budget is not None else 0.
        quality = base.quality(base.eligible(run), reference, gap_time)
        if budget is None:
            assert quality["winner"] == actual.get("winner")
        assert quality["winner"] is None or quality["winner"] in run["evidence"]
        metadata, search = run["search_stats"], actual.get("search") or {}
        calls = run["calls"]
        keys = dict(run=index, batch=phase, arm=arm, configuration=run["configuration"], tag=tag,
                    panel=ref["panel"], budget_s=budget, repeat=run["repeat"], sequence=run["sequence"],
                    requests=int(ref["requests"]), reference_J=reference)
        outrow = dict(**keys, **quality, returned_safe=int(quality["safe"] and not gap_time),
                      elapsed_s=elapsed, warmup_s=run.get("warmup_s"), cleanup_s=run.get("cleanup_s"),
                      supervisor_reason=run.get("supervisor_reason"), status=base.classify(run, quality),
                      solver_status=actual["status"], returned_winner=actual.get("winner"),
                      checks=metadata.get("realized_checks", search.get("screen_attempts", search.get("attempts"))),
                      seeds=metadata.get("seeds"), tuning=metadata.get("tuning", calls.get("retime", 0)),
                      unused_candidates=metadata.get("unused_candidates"), stop_reason=metadata.get("stop_reason"),
                      dp_s=run["stage_exclusive_s"].get("dp", 0.),
                      evaluate_s=run["stage_exclusive_s"].get("evaluate", 0.),
                      menu_s=sum(run["stage_exclusive_s"].get(k, 0.) for k in ("menu", "menu_build")),
                      first_specialization_s=sum(run["first_specialization_s"].values()),
                      reused_evaluations=calls.get("certificate_trace_reused", 0),
                      reused_local_replays=calls.get("local_replay_reused", 0),
                      reused_full_replays=calls.get("full_replay_reused", 0),
                      full_retime_calls=calls.get("retime", 0),
                      origin_file=run["origin_file"])
        conditions.append(outrow)
        for cert in run["events"]:
            events.append(dict(**keys, **{k: cert[k] for k in ("t", "key", "phase", "safe", "J", "upper", "mapping")}))
        actions.extend(dict(**keys, **action) for action in metadata.get("decisions", ()))
        if phase == "matrix":
            matrix.append(dict(**outrow, frozen_status=ref["status"], frozen_winner=ref["winner"] or None,
                               jobs_hash=actual["jobs_hash"], exact_winner=int(actual.get("winner") == (ref["winner"] or None)),
                               source=ref["source"]))
        bundle = per_case.setdefault(tag, dict(tag=tag, runs=[], plans={}))
        for key, value in run["evidence"].items():
            assert key not in bundle["plans"] or bundle["plans"][key] == value
            bundle["plans"][key] = value
        measured = {k: v for k, v in run.items() if k != "evidence"}
        measured.update(id=index, input_batch=phase, plan_keys=list(run["evidence"]))
        bundle["runs"].append(measured)

    for tag, item in per_case.items():
        for run in item["runs"]:
            if "jobs_hash" not in run["result"] and tag in context:
                assert not run["events"]
                run["result"].update(context[tag])
    rows = sorted(per_case)
    for batch in range(0, len(rows), 12):
        base.save(path / f"part_{1+batch//12:02}.json.gz", {k: per_case[k] for k in rows[batch:batch+12]})
    pairs = list(paired(conditions))
    subsets = {
        "conditions.csv": conditions, "events.csv.gz": events, "actions.csv.gz": actions,
        "summary.csv": overview(conditions, ("batch", "arm", "configuration", "budget_s")),
        "cases.csv": overview(conditions, ("batch", "tag", "arm", "configuration", "budget_s")),
        "matrix.csv": matrix, "paired_by_trial.csv.gz": pairs, "paired_summary.csv": pair_overview(pairs),
        "paired_energy.csv": final_energy(conditions),
        "estimation.csv": estimates(actions),
    }
    for file, subset in subsets.items():
        collected = list(subset)
        if collected:
            base.write(out / file, collected)
    hashes = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(path.iterdir())}
    (out / "evidence_sha256.json").write_text(json.dumps(hashes, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(f"{len(conditions)} trials, {len(per_case)} registered cases, {len(events)} certificate events", flush=True)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("root", type=Path)
    ap.add_argument("round2", type=Path)
    ap.add_argument("--inputs", type=Path)
    ap.add_argument("--published", type=Path)
    ap.add_argument("--output", type=Path, required=True)
    args = ap.parse_args()
    if bool(args.inputs) == bool(args.published):
        ap.error("Pass exactly one input source")
    sys.path.insert(0, str(args.round2))
    import analyze_round2 as base
    analyze(args, base)


if __name__ == "__main__":
    main()
