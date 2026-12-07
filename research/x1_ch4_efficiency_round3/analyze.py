"""Offline aggregation. Solver workers never import this module."""

import argparse
from collections import Counter, defaultdict
import csv
import hashlib
import json
from pathlib import Path
from statistics import correlation, median
import sys

from run import FOCUS, HOLDOUT, HERE


SLICES = {"flow": (.5, 1., 1.5, 2.5, 4., 6., 8.), "cold": (6., 8., 10., 11., 13., 15., 20., 25.)}
TIME_GROUPS = ("all", "focus", "holdout")


def load_basics(round2):
    sys.path.insert(0, str(round2))
    import analyze_round2
    return analyze_round2


def group(tag):
    assert tag in FOCUS + HOLDOUT, tag
    return "holdout" if tag in HOLDOUT else "focus"


def median_value(rows, field):
    items = [r[field] for r in rows if r.get(field) is not None]
    return median(items) if items else None


def finalize_receipts(base, target, groups):
    target.mkdir(parents=True, exist_ok=True)
    for tag, (runs, plans) in sorted(groups.items()):
        base.save(target / (tag + ".json.gz"), dict(tag=tag, runs=runs, plans=plans))


def summarize(base, cases, timepoints, out):
    readings = defaultdict(list)
    for row in timepoints:
        if row["batch"] == "new_ablation":
            continue
        for panel in ("all", row["panel"]):
            key = panel, row["mode"], row["view"], row["arm"], row["cutoff_s"]
            readings[key].append(row)
    summary = []
    for (panel, mode, view, arm, cutoff), rows in sorted(readings.items()):
        valid = [r for r in rows if r["reference_J"] is not None]
        row = dict(panel=panel, mode=mode, view=view, arm=arm, cutoff_s=cutoff,
                   runs=len(rows), known_quality=len(valid), safe=sum(r["safe"] for r in rows),
                   median_first_safe_s=median_value(rows, "first_safe_s"),
                   median_final_gap_pct=median_value(rows, "final_gap_pct"))
        for tolerance in base.TOLERANCES:
            hits = [r[f"time_{tolerance:g}pct_s"] for r in valid if r[f"time_{tolerance:g}pct_s"] is not None]
            row[f"hits_{tolerance:g}pct"] = len(hits)
            row[f"median_hit_{tolerance:g}pct_s"] = median(hits) if hits else None
        summary.append(row)
    full = defaultdict(list)
    for row in cases:
        key = row["batch"], row["mode"], row["tag"], row["arm"], row["budget_s"]
        full[key].append(row)
    paired = []
    for (batch, mode, tag, arm, budget), rows in sorted(full.items()):
        row = dict(batch=batch, mode=mode, tag=tag, panel=group(tag), arm=arm, budget_s=budget,
                   runs=len(rows), safe=sum(r["safe"] for r in rows),
                   known_quality=sum(r["reference_J"] is not None for r in rows),
                   overruns=sum(r["wall_overrun_s"] > 0 for r in rows),
                   largest_overrun_s=max(r["wall_overrun_s"] for r in rows))
        for name in ("first_safe_s", "final_J", "final_gap_pct", "elapsed_s", "checks", "seeds", "tuning", "first_jit_s"):
            row["median_"+name] = median_value(rows, name)
        for tolerance in base.TOLERANCES:
            field = f"time_{tolerance:g}pct_s"
            row[f"hits_{tolerance:g}pct"] = sum(r.get(field) is not None for r in rows)
            row[f"median_{field}"] = median_value(rows, field)
        paired.append(row)
    base.write(out / "budget_summary.csv", summary)
    base.write(out / "case_summary.csv", paired)


def aggregate(base, reference, source, out):
    out.mkdir(parents=True, exist_ok=True)
    events, cases, timepoints, actions = [], [], [], []
    groups = defaultdict(lambda: ([], {}))
    counts = Counter()
    for number, (batch, run) in enumerate(source, 1):
        tag = run["tag"]
        reg = reference[tag]
        result = run["result"]
        assert result["jobs_hash"] == reg["jobs_hash"], (tag, run["arm"])
        if run["arm"] == "frozen":
            assert (result["winner"], result["status"]) == (reg["winner"] or None, reg["status"]), tag
        budget, elapsed = run["budget_s"], run["elapsed_s"]
        meta = run["search_stats"]
        arm = "round2" if run["arm"] == "combined" else run["arm"]
        counts[batch, tag, arm, budget] += 1
        repeat = counts[batch, tag, arm, budget] if run["mode"] == "flow" else run["repeat"]
        ref = float(reg["J"]) if reg["J"] else None
        row = dict(run=number, batch=batch, tag=tag, panel=group(tag), arm=arm, mode=run["mode"],
                   repeat=repeat, flow_group=run.get("batch"), sequence=run["sequence"], budget_s=budget,
                   reference_J=ref, requests=int(reg["requests"]))
        eligible = base.eligible(run)
        current = base.quality(eligible, ref, max(0., elapsed-budget) if budget is not None else 0.)
        measure = result.get("search") or {}
        traces = run["calls"]
        checks = meta.get("realized_checks", measure.get("screen_attempts", measure.get("attempts")))
        cases.append(dict(**row, **current, status=base.classify(run, current), elapsed_s=elapsed,
                          warmup_s=run.get("warmup_s"), checks=checks,
                          seeds=sum(e["phase"].endswith("seed") or e["phase"] == "construct" for e in run["events"]),
                          seed_maps=len({e["mapping"] for e in run["events"] if e["phase"].endswith("seed") or e["phase"] == "construct"}),
                          tuning=meta.get("tuning", traces.get("retime", 0)),
                          first_jit_s=sum(run["first_specialization_s"].values()),
                          cert_events=len(run["events"]), safe_cert_events=len(eligible),
                          local_replay_reuse=traces.get("local_replay_reused", 0),
                          whole_replay_reuse=traces.get("full_replay_reused", 0),
                          traces_reused=traces.get("certificate_trace_reused", 0),
                          stop_reason=meta.get("stop_reason")))
        for e in run["events"]:
            fields = ("t", "key", "phase", "safe", "J", "peak", "upper", "mapping")
            events.append(dict(**row, **{key: e[key] for key in fields}, event_reference_J=e["reference_J"]))
        actions.extend(dict(**row, **action) for action in meta.get("decisions", []))
        for t in (SLICES[run["mode"]] if budget is None else (budget,)):
            timepoints.append(dict(**row, cutoff_s=t, view="trajectory" if budget is None else "budgeted",
                                   **base.quality(base.eligible(run, t), ref)))
        run["id"] = number
        run["input_batch"] = batch
        saved, plans = groups[tag]
        for identity, schedule in run.pop("evidence").items():
            assert identity not in plans or plans[identity] == schedule
            plans[identity] = schedule
        saved.append(run)
    for name, rows in (("conditions.csv", cases), ("events.csv.gz", events),
                       ("decisions.csv.gz", actions), ("budget_by_run.csv.gz", timepoints)):
        base.write(out / name, rows)
    summarize(base, cases, timepoints, out)
    finalize_receipts(base, out / "receipts", groups)
    print(f"{len(cases)} runs, {len(groups)} conditions, {len(events)} certificate events", flush=True)


def ranks(values):
    order = sorted(range(len(values)), key=values.__getitem__)
    out = [0.] * len(order)
    start = 0
    while start < len(order):
        end = start + 1
        while end < len(order) and values[order[end]] == values[order[start]]:
            end += 1
        for index in order[start:end]:
            out[index] = (start+end-1)/2
        start = end
    return out


def rho(a, b):
    x, y = ranks(a), ranks(b)
    return correlation(x, y) if len(x) > 1 and len(set(x)) > 1 and len(set(y)) > 1 else None


def nomination(rows, key):
    safe = [r for r in rows if r["seed_safe"]]
    ordered = sorted(safe or rows, key=key if safe else lambda r: (r["seed_peak"], *key(r)))
    feasible = [r for r in rows if r["retained_safe_J"] is not None]
    optimum = min(feasible, key=lambda r: (r["retained_safe_J"], r["seed"]), default=None)
    representatives = {}
    for r in ordered:
        representatives.setdefault(r["mapping"], r)
    picked = list(representatives.values())[:4]
    result = min((r["retained_safe_J"] for r in picked if r["retained_safe_J"] is not None), default=None)
    rank = next((idx for idx, row in enumerate(ordered, 1) if optimum and row["seed"] == optimum["seed"]), None)
    map_rank = next((idx for idx, mapping in enumerate(representatives, 1)
                     if optimum and mapping == optimum["mapping"]), None)
    return dict(all_seed_oracle_J=optimum["retained_safe_J"] if optimum else None,
                oracle_seed=optimum["seed"] if optimum else None,
                oracle_seed_rank=rank, oracle_map_rank=map_rank, top4_retained_J=result,
                top4_missed_J=result-optimum["retained_safe_J"] if optimum and result is not None else None,
                oracle_exact_seed_in_top4=int(optimum is not None and any(r["seed"] == optimum["seed"] for r in picked)))


def diagnostic_source(base, folder):
    for file in sorted(folder.glob("*.json.gz")):
        raw = base.load(file)
        if "cases" in raw:
            yield raw
            continue
        for record in raw["runs"]:
            keys = {event["key"] for event in record["events"]}
            yield dict(tag=raw["tag"], source=record["diag_source"], cases=record["diagnostic_cases"],
                       dp_calls=record["diagnostic_dp_calls"], menus_checked=record["diagnostic_menus_checked"], record=record,
                       plans={key: raw["plans"][key] for key in sorted(keys)})


def diagnostic(base, folder, out):
    cases, analysis = [], []
    grouped = defaultdict(lambda: ([], {}))
    for raw in diagnostic_source(base, folder):
        tag, source, rows = raw["tag"], raw["source"], raw["cases"]
        cases.extend(rows)
        runs, plans = grouped[tag]
        record = raw["record"]
        record["diag_source"] = source
        record["diagnostic_cases"] = rows
        record["diagnostic_dp_calls"] = raw["dp_calls"]
        record["diagnostic_menus_checked"] = raw["menus_checked"]
        runs.append(record)
        for key, plan in raw["plans"].items():
            assert key not in plans or plan == plans[key]
            plans[key] = plan
        both = [r for r in rows if r["seed_safe"] and r["retimed_safe"]]
        potential_rho = rho([r["potential_J"] for r in both], [r["actual_gain_J"] for r in both])
        finals = [r for r in rows if r["retained_safe_J"] is not None]
        by_mapping = defaultdict(list)
        for row in rows:
            if row["retimed_safe"]:
                by_mapping[row["mapping"]].append(row["retimed_J"])
        duplicate_maps = [values for values in by_mapping.values() if len(values) > 1]
        for predictor, score in (("seed_energy", lambda r: (r["seed_J"], r["seed"])),
                                 ("original_potential", lambda r: (r["potential_rank_J"], r["seed"])),
                                 ("unpriced_mapping", lambda r: (r["mapping_unpriced"], r["seed_J"], r["seed"])),
                                 ("relaxed_mapping", lambda r: (r["mapping_forecast"], r["seed_J"], r["seed"]))):
            corr = rho([score(r)[0] for r in finals], [r["retained_safe_J"] for r in finals])
            analysis.append(dict(tag=tag, source=source, predictor=predictor, seeds=len(rows),
                                 maps=len({r["mapping"] for r in rows}), seed_safe=sum(r["seed_safe"] for r in rows),
                                 retimed_safe=sum(r["retimed_safe"] for r in rows), dp_calls=raw["dp_calls"],
                                 local_menus_checked=raw["menus_checked"], full_replays_checked=len(rows),
                                 maps_with_multiple_safe_retimes=len(duplicate_maps),
                                 largest_same_map_retimed_spread_J=max((max(v)-min(v) for v in duplicate_maps), default=None),
                                 paired_safe=len(both), potential_vs_gain_rho=potential_rho,
                                 ranking_vs_final_rho=corr, **nomination(rows, score)))
    base.write(out / "diagnostic_seeds.csv", cases)
    base.write(out / "diagnostic_rankings.csv", analysis)
    finalize_receipts(base, out / "diagnostic_receipts", grouped)
    print(f"{len(cases)} diagnostic seed retimes, {len(grouped)} conditions", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("round2", type=Path)
    parser.add_argument("sources", nargs="*", type=Path)
    parser.add_argument("--published", type=Path)
    parser.add_argument("--diagnostics", type=Path)
    parser.add_argument("--output", default=HERE / "data", type=Path)
    args = parser.parse_args()
    if bool(args.sources) == bool(args.published):
        parser.error("Provide raw batch paths or --published")
    base = load_basics(args.round2)
    with (args.root / "freeze/conditions.csv").open(encoding="utf-8", newline="") as stream:
        reference = {r["tag"]: r for r in csv.DictReader(stream)}
    source = base.published_runs(args.published) if args.published else base.input_runs(args.sources)
    aggregate(base, reference, source, args.output)
    if args.diagnostics:
        diagnostic(base, args.diagnostics, args.output)
    sha = {str(f.relative_to(args.output).as_posix()): hashlib.sha256(f.read_bytes()).hexdigest()
           for f in sorted(args.output.glob("*receipts/*.json.gz"))}
    (args.output / "receipt_sha256.json").write_text(json.dumps(sha, indent=2) + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
