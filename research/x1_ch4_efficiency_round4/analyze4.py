"""Join frozen targets offline, and rebuild timing and certification evidence."""

import argparse
from collections import defaultdict
import csv
import hashlib
import json
from pathlib import Path
from statistics import median
import sys

from experiment import CONTROL, DEV, HOLDOUT, HERE


CUTS = {"flow": (.5, 1., 1.5, 2.5, 4., 6., 8., 12.), "cold": (8., 10., 11., 12., 15., 18., 22.)}


def panel(tag):
    return ("development" if tag in DEV else "holdout" if tag in HOLDOUT else "control")


def middle(rows, name):
    values = [r[name] for r in rows if r.get(name) is not None]
    return median(values) if values else None


def group_rows(rows, keys, base, timing):
    grouped = defaultdict(list)
    for row in rows:
        if timing and row["batch"] == "mechanism":
            continue
        for name in ("all", row["panel"]) if timing else (row["panel"],):
            variant = dict(row, panel=name)
            grouped[tuple(variant[k] for k in keys)].append(row)
    for label, runs in sorted(grouped.items(), key=lambda item: str(item[0])):
        known = [r for r in runs if r["reference_J"] is not None]
        built = dict(zip(keys, label), runs=len(runs), safe=sum(r["safe"] for r in runs), quality_den=len(known))
        for tol in base.TOLERANCES:
            marks = [r[f"time_{tol:g}pct_s"] for r in known if r.get(f"time_{tol:g}pct_s") is not None]
            built[f"hit_{tol:g}pct"] = len(marks)
            built[f"median_time_{tol:g}pct_s"] = median(marks) if marks else None
        for k in (("first_safe_s", "final_J", "final_gap_pct") if timing else
                  ("first_safe_s", "final_J", "final_gap_pct", "elapsed_s", "checks", "seeds", "tuning", "first_jit_s")):
            built["median_" + k] = middle(runs, k)
        if not timing:
            built["overrun_count"] = sum(r["wall_overrun_s"] > 0 for r in runs)
            built["max_overrun_s"] = max(r["wall_overrun_s"] for r in runs)
        yield built


def aggregate(args, base):
    with (args.root / "freeze/conditions.csv").open(encoding="utf-8", newline="") as f:
        refs = {r["tag"]: r for r in csv.DictReader(f)}
    out = args.output
    out.mkdir(parents=True, exist_ok=True)
    destinations = out / "receipts"
    destinations.mkdir(exist_ok=True)
    source = base.published_runs(args.published) if args.published else base.input_runs(args.sources)
    receipts, plans = defaultdict(list), defaultdict(dict)
    results, cutpoints, events, actions = [], [], [], []
    known_contexts = {}
    for count, (batch, run) in enumerate(source, 1):
        tag, arm, mode, wall = (run[k] for k in ("tag", "arm", "mode", "budget_s"))
        ref = refs[tag]
        actual = run["result"]
        if "jobs_hash" in actual:
            assert actual["jobs_hash"] == ref["jobs_hash"], (tag, arm)
            if tag not in known_contexts:
                keys = ("jobs_hash", "entry", "H_ticks", "initial_rise_K", "history")
                known_contexts[tag] = {k: actual[k] for k in keys}
        else:
            assert batch == "hard_cold" and not run["events"] and not run["evidence"]
        if arm == "frozen" and wall is None:
            assert (actual["winner"], actual["status"]) == (ref["winner"] or None, ref["status"]), tag
        eligible = base.eligible(run)
        if run.get("supervisor_reason") == "snapshot":
            assert all(e["t"] <= run["elapsed_s"] for e in eligible)
        energy = float(ref["J"]) if ref["J"] else None
        elapsed = run["elapsed_s"]
        metadata, result_meta, calls = run["search_stats"], actual.get("search") or {}, run["calls"]
        run_kind = "supervised" if batch == "hard_cold" else "soft" if wall is not None else "fixed"
        common = dict(run=count, batch=batch, arm=arm, tag=tag, panel=panel(tag), mode=mode, run_kind=run_kind,
                      repeat=run["repeat"], sequence=run["sequence"], budget_s=wall, reference_J=energy,
                      requests=int(ref["requests"]))
        quality = base.quality(eligible, energy, max(0., elapsed-wall) if wall is not None else 0.)
        results.append(dict(**common, **quality, elapsed_s=elapsed, warmup_s=run.get("warmup_s"),
                            winner_matches_frozen=(int(quality["winner"] == ref["winner"]) if ref["winner"] else None),
                            stop_reason=metadata.get("stop_reason"), supervisor_reason=run.get("supervisor_reason"),
                            cleanup_s=run.get("cleanup_s"),
                            observed_setup=int("jobs_hash" in actual and not actual.get("metadata_source")),
                            status=base.classify(run, quality),
                            checks=metadata.get("realized_checks", result_meta.get("screen_attempts", result_meta.get("attempts"))),
                            seeds=sum(e["phase"].endswith("_seed") or e["phase"] == "construct" for e in run["events"]),
                            tuning=metadata.get("tuning", calls.get("retime", 0)),
                            first_jit_s=sum(run["first_specialization_s"].values()),
                            unused_candidates=metadata.get("unused_candidates"), cert_events=len(run["events"])))
        for e in run["events"]:
            cols = ("t", "key", "phase", "safe", "J", "peak", "upper", "mapping")
            events.append(dict(**common, **{k: e[k] for k in cols}))
        actions.extend(dict(**common, **action) for action in metadata.get("decisions", []))
        for t in CUTS[mode] if wall is None else (wall,):
            cutpoints.append(dict(**common, cutoff_s=t, **base.quality(base.eligible(run, t), energy)))
        for k, v in run.pop("evidence").items():
            assert k not in plans[tag] or v == plans[tag][k]
            plans[tag][k] = v
        run["id"], run["input_batch"] = count, batch
        receipts[tag].append(run)
    for tag, runs in sorted(receipts.items()):
        for run in runs:
            if "jobs_hash" not in run["result"]:
                assert not run["events"]
                run["result"].update(known_contexts[tag], metadata_source="offline_registered_context")
        base.save(destinations / (tag + ".json.gz"), dict(tag=tag, plans=plans[tag], runs=runs))
    base.write(out / "conditions.csv", results)
    base.write(out / "events.csv.gz", events)
    base.write(out / "actions.csv.gz", actions)
    base.write(out / "budget_by_run.csv.gz", cutpoints)
    base.write(out / "budget_summary.csv", group_rows(cutpoints, ("panel", "mode", "run_kind", "arm", "cutoff_s"), base, True))
    base.write(out / "case_summary.csv", group_rows(results, ("panel", "mode", "run_kind", "batch", "tag", "arm", "budget_s"), base, False))
    print(f"{len(results)} trials, {len(receipts)} cases, {len(events)} certificate events", flush=True)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("root", type=Path)
    ap.add_argument("round2", type=Path)
    ap.add_argument("sources", nargs="*", type=Path)
    ap.add_argument("--published", type=Path)
    ap.add_argument("--output", type=Path, default=HERE / "data")
    ap.add_argument("--diagnostics", type=Path)
    args = ap.parse_args()
    if bool(args.published) == bool(args.sources):
        ap.error("Pass raw batches or --published")
    sys.path.insert(0, str(args.round2))
    import analyze_round2 as base
    aggregate(args, base)
    if args.diagnostics:
        from funnel import process
        process(base, args.diagnostics, args.output)
    all_paths = sorted(args.output.glob("*receipts/*.json.gz"))
    shas = {p.relative_to(args.output).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in all_paths}
    (args.output / "receipt_sha256.json").write_text(json.dumps(shas, indent=2)+"\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
