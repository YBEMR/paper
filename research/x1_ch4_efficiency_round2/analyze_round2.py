"""Build reproducible tables and per-condition certificate receipts."""

import argparse
from collections import defaultdict
import csv
import gzip
import hashlib
import io
import json
from pathlib import Path
from statistics import median


HERE = Path(__file__).resolve().parent
TOLERANCES = (0., .25, .5, 1., 2.)
SLICES = {"cold": (5., 8., 10., 12., 14., 16., 20., 30.),
          "flow": (.25, .5, 1., 1.5, 2.5, 4., 8.), "warm": (.25, .5, 1., 1.5, 2.5, 4., 8.)}


def load(path):
    return json.loads(gzip.decompress(path.read_bytes()))


def save(path, obj):
    raw = json.dumps(obj, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode()
    path.write_bytes(gzip.compress(raw, compresslevel=6, mtime=0))


def write(path, rows):
    rows = list(rows)
    names = list(dict.fromkeys(key for row in rows for key in row))
    stream = io.StringIO(newline="")
    out = csv.DictWriter(stream, fieldnames=names, lineterminator="\n")
    out.writeheader()
    out.writerows(rows)
    data = stream.getvalue().encode("utf-8")
    path.write_bytes(gzip.compress(data, mtime=0) if path.suffix == ".gz" else data)


def input_runs(sources):
    for folder in sources:
        for path in sorted(folder.glob("*.json.gz")):
            content = load(path)
            if "runs" not in content:
                tag, arm, repeat = path.name.removesuffix(".json.gz").split("__")
                content.update(tag=tag, mode="cold", repeat=int(repeat), sequence=0, warm=False,
                               budget_s=None, search_stats=content.pop("meta"))
                assert arm == content["arm"]
                yield folder.name, content
                continue
            for row in content["runs"]:
                if not row.get("warmup"):
                    row["libraries"] = content["libraries"]
                    row["batch"] = path.name.split("__")[0]
                    row["warmup_s"] = next((r["elapsed_s"] for r in content["runs"] if r.get("warmup")), None)
                    yield folder.name, row


def published_runs(receipts):
    ordered = []
    for path in sorted(receipts.glob("*.json.gz")):
        bundle = load(path)
        plans = bundle["plans"]
        for run in bundle["runs"]:
            incumbent = None
            evidence = {}
            for event in run["events"]:
                rank = event["J"], event["key"]
                if event["safe"] and (incumbent is None or rank < incumbent):
                    incumbent = rank
                    evidence[event["key"]] = plans[event["key"]]
            run["evidence"] = evidence
            ordered.append((run["id"], run["input_batch"], run))
    for _, source, run in sorted(ordered):
        yield source, run


def eligible(run, cutoff=None):
    if cutoff is None:
        cutoff = run["budget_s"]
    return [e for e in run["events"] if e["safe"] and (cutoff is None or e["t"] <= cutoff)]


def quality(events, reference, violation=0.0):
    best = min(events, key=lambda row: (row["J"], row["key"]), default=None)
    row = dict(safe=int(best is not None), first_safe_s=events[0]["t"] if events else None,
               final_J=best["J"] if best else None, final_upper_C=best["upper"] if best else None,
               winner=best["key"] if best else None)
    if reference is not None:
        row["final_gap_pct"] = (best["J"] / reference - 1.) * 100 if best else None
        for tol in TOLERANCES:
            row[f"time_{tol:g}pct_s"] = next((event["t"] for event in events
                                             if event["J"] <= (1+tol/100)*reference + 1e-7), None)
    row["wall_overrun_s"] = violation
    return row


def classify(run, result):
    if result["safe"]:
        return "safe"
    status = run["result"]["status"]
    if run["budget_s"] is not None and run["elapsed_s"] > run["budget_s"]:
        return "not_delivered_by_budget"
    if status == "safe":
        return "not_delivered_by_budget"
    return status


def build(args):
    with (args.root / "freeze/conditions.csv").open(encoding="utf-8", newline="") as stream:
        registered = {r["tag"]: r for r in csv.DictReader(stream)}
    out = args.output
    receipts = out / "receipts"
    receipts.mkdir(parents=True, exist_ok=True)
    grouped = defaultdict(list)
    condition_rows, timeline, outcomes, decisions = [], [], [], []
    source_runs = published_runs(args.published) if args.published else input_runs(args.inputs)
    for number, (batch, run) in enumerate(source_runs, 1):
        tag = run["tag"]
        baseline = registered[tag]
        ref = float(baseline["J"]) if baseline["J"] else None
        original = run["result"]
        assert original["jobs_hash"] == baseline["jobs_hash"], (tag, run["arm"])
        if run["arm"] in ("frozen", "reuse"):
            assert original["winner"] == (baseline["winner"] or None), (tag, run["arm"], original["winner"])
        events = eligible(run)
        budget = run["budget_s"]
        stats = run["search_stats"]
        calls = run["calls"]
        elapsed = run["elapsed_s"]
        armed = dict(run=number, batch=batch, flow_group=run.get("batch"), sequence=run["sequence"], tag=tag,
                     arm=run["arm"], mode=run["mode"], repeat=run["repeat"], budget_s=budget,
                     reference_J=ref, requests=int(baseline["requests"]))
        current = quality(events, ref, max(0., elapsed-budget) if budget is not None else 0.)
        method = original.get("search") or {}
        checks = stats.get("realized_checks")
        if checks is None:
            checks = method.get("screen_attempts", (method.get("mapping_stats") or {}).get("screen_attempts"))
        if checks is None:
            for key in ("screen_attempts", "attempts"):
                if key in stats:
                    checks = stats[key]
                    break
        tuning = stats.get("tuning", method.get("tuning", calls.get("retime", 0)))
        condition_rows.append(dict(**armed, **current, status=classify(run, current), elapsed_s=elapsed,
                                   warmup_s=run.get("warmup_s"), checks=checks,
                                   seeds=sum(e["phase"].endswith("seed") or e["phase"] == "construct" for e in run["events"]),
                                   seed_maps=stats.get("seed_maps"), tuning=tuning,
                                   safe_cert_events=len(events), cert_events=len(run["events"]),
                                   first_jit_s=sum(run["first_specialization_s"].values()),
                                   reuse_local_recipes=calls.get("progressive_recipe_hits", 0),
                                   quota_builds=calls.get("progressive_quota_builds", 0),
                                   quota_hits=calls.get("progressive_quota_hits", 0),
                                   local_replays=calls.get("progressive_local_replays", 0),
                                   local_replay_hits=calls.get("progressive_local_replay_hits", 0),
                                   full_replay_hits=calls.get("progressive_full_replay_hits", 0),
                                   traces_reused=calls.get("certificate_trace_reused", 0),
                                   bound_pruned=calls.get("bound_pruned", 0),
                                   dp_states_original=calls.get("dp_states_original", 0),
                                   dp_states_reduced=calls.get("dp_states_reduced", 0),
                                   dp_s=run["stage_exclusive_s"].get("dp", 0),
                                   dp_original_s=run["stage_exclusive_s"].get("dp_original_audit", 0),
                                   dp_reduced_s=run["stage_exclusive_s"].get("dp_reduced_audit", 0),
                                   menu_s=run["stage_exclusive_s"].get("progressive_menu", 0)))
        for event in run["events"]:
            fields = ("t", "key", "phase", "safe", "J", "peak", "upper", "mapping")
            timeline.append(dict(**armed, **{k: event[k] for k in fields}, event_reference_J=event["reference_J"]))
        decisions.extend(dict(**armed, **decision) for decision in stats.get("decisions", []))
        for cutoff in SLICES[run["mode"]] if budget is None else (budget,):
            view = "trajectory" if budget is None else "budgeted"
            outcomes.append(dict(**armed, view=view, cutoff_s=cutoff, **quality(eligible(run, cutoff), ref)))
        run["id"] = number
        run["input_batch"] = batch
        grouped[tag].append(run)

    summary_rows = summarize(outcomes)
    for name, rows in (("conditions.csv", condition_rows), ("events.csv.gz", timeline), ("decisions.csv", decisions),
                       ("time_by_run.csv", outcomes), ("time_summary.csv", summary_rows),
                       ("mechanism_checks.csv", equivalence(grouped))):
        write(out / name, rows)
    for tag, runs in sorted(grouped.items()):
        plans = {}
        for row in runs:
            for key, plan in row.pop("evidence").items():
                if key in plans and plans[key] != plan:
                    raise ValueError(f"Different plans with identity {key}")
                plans[key] = plan
        save(receipts / (tag + ".json.gz"), dict(tag=tag, runs=runs, plans=plans))
    index = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(receipts.glob("*.json.gz"))}
    (out / "receipt_sha256.json").write_text(json.dumps(index, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(f"{len(condition_rows)} runs, {len(grouped)} conditions, {len(timeline)} certificate events")


def equivalence(grouped):
    def identity(run):
        events = [(e["key"], e["phase"], e["safe"], e["J"], e["peak"], e["upper"]) for e in run["events"]]
        nomination = [(d["action"], d["key"]) for d in run["search_stats"].get("decisions", [])
                      if d["action"] in ("early_heat", "early_safe", "late_tune")]
        return events, nomination

    for tag, runs in sorted(grouped.items()):
        arms = {r["arm"]: r for r in runs
                if (r["input_batch"] == "mechanism" or r["input_batch"] == "flow_fixed")
                and r["budget_s"] is None}
        for lhs, rhs in (("restart", "progressive"), ("hot", "combined"), ("combined", "dp_audit"),
                         ("combined", "approx")):
            if lhs not in arms or rhs not in arms:
                continue
            a, b = arms[lhs], arms[rhs]
            before, steps_before = identity(a)
            after, steps_after = identity(b)
            pruned = {d["key"] for d in b["search_stats"].get("decisions", []) if d["action"] == "prune"}
            expected = [event for event in before if event[0] not in pruned]
            same_winner = a["result"]["winner"] == b["result"]["winner"]
            same_events = expected == after
            same_nominations = steps_before == steps_after
            if rhs in ("progressive", "combined", "dp_audit"):
                assert same_events and same_nominations and same_winner, (tag, lhs, rhs)
            yield dict(tag=tag, comparator=lhs, arm=rhs, winner_equal=int(same_winner),
                       events_equal_after_pruning=int(same_events), nominations_equal=int(same_nominations),
                       pruned=len(pruned), base_run=a["id"], comparison_run=b["id"])


def summarize(outcomes):
    groups = defaultdict(list)
    for row in outcomes:
        if row["batch"] in ("mechanism", "pilot"):
            continue
        key = row["batch"], row["mode"], row["view"], row["arm"], row["cutoff_s"]
        groups[key].append(row)
    for (batch, mode, view, arm, cutoff), group in sorted(groups.items()):
        known = [r for r in group if r["reference_J"] is not None]
        safe = [r for r in group if r["safe"]]
        row = dict(batch=batch, mode=mode, view=view, arm=arm, cutoff_s=cutoff,
                   runs=len(group), cases=len({r["tag"] for r in group}), safe=len(safe),
                   known_quality=len(known), median_first_safe_s=median(r["first_safe_s"] for r in safe) if safe else None)
        for tol in TOLERANCES:
            hits = [r[f"time_{tol:g}pct_s"] for r in known if r[f"time_{tol:g}pct_s"] is not None]
            row[f"hits_{tol:g}pct"] = len(hits)
            row[f"median_hit_{tol:g}pct_s"] = median(hits) if hits else None
        yield row


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("inputs", nargs="*", type=Path)
    parser.add_argument("--published", type=Path, help="Rebuild tables using the published receipts")
    parser.add_argument("--output", type=Path, default=HERE / "data")
    args = parser.parse_args()
    if bool(args.inputs) == bool(args.published):
        parser.error("Pass raw input directories or --published")
    build(args)


if __name__ == "__main__":
    main()
