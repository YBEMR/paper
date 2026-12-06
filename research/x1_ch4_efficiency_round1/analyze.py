"""Rebuild per-event, budget and pairing tables without solving or reading hidden targets."""
import argparse
from collections import defaultdict
import csv
import gzip
from itertools import groupby
import json
from pathlib import Path
from statistics import mean, median

from study import ARMS, BUDGETS, CASES, HERE, case_input, check_inputs, rows

TOL = (0, .25, .5, 1, 2)
PHASES = ("setup", "lower", "menu", "cheap_menu", "quota", "quota_kernel", "replay",
          "reference_energy", "rank_pairs", "rank_scenes", "direct_candidates", "frozen_screen",
          "screen", "nomination", "validate", "ledger", "evaluate", "thermal_kernel", "retime", "dp")


def get_tolerance_key(value):
    return str(value).replace(".", "p")


def read(path):
    return json.loads(gzip.decompress(path.read_bytes()))


def write_csv(path, records):
    data = list(records)
    columns = list(dict.fromkeys(k for row in data for k in row))
    with path.open("w", newline="", encoding="utf-8") as target:
        writer = csv.DictWriter(target, fieldnames=columns)
        writer.writeheader()
        writer.writerows(data)


def event_view(run, budget):
    return [event for event in run["events"] if event["safe"] and event["t"] <= budget]


def first_target(events, target, tolerance):
    if target is not None:
        threshold = target * (1 + tolerance/100) + 1e-7
        return next((e for e in events if e["J"] <= threshold), None)
    return None


def best_event(events):
    return min(events, key=lambda e: (e["J"], e["key"]), default=None)


def median_or_none(values):
    values = [value for value in values if value is not None]
    return median(values) if values else None


def rate_summary(table):
    groups = defaultdict(list)
    for row in table:
        groups[row["arm"], row["budget_s"]].append(row)
    for (arm, budget), group in groups.items():
        safety = [row for row in group if row["safe"]]
        quality = [row for row in group if row["archive_J"] is not None]
        offsets = [r["gap_pct"] for r in safety if r["gap_pct"] is not None]
        result = dict(arm=arm, budget_s=budget, units=len(group), safe=len(safety),
                      reference_units=len(quality), paired_J=len(offsets),
                      first_safe_median_s=median_or_none(r["first_safe_s"] for r in safety),
                      mean_gap_pct=mean(offsets) if offsets else None,
                      worst_gap_pct=max(offsets) if offsets else None)
        for tolerance in TOL:
            label = get_tolerance_key(tolerance)
            column = f"first_hit_{label}pct_s"
            values = [r[column] for r in quality if r[column] is not None]
            result[f"hit_{label}pct"] = len(values)
            result[f"hit_{label}pct_median_s"] = median_or_none(values)
        yield result


def strict_improvements(events):
    best = None
    for event in events:
        score = (event["J"], event["key"])
        if event["safe"] and (best is None or score < best):
            yield event
            best = score


def source_check(run, root_sources, tag, ref):
    result = run["result"]
    assert run["case"] == case_input(ref), tag
    assert set(run["source_modules"]) <= root_sources, (tag, set(run["source_modules"]) - root_sources)
    assert result["jobs_hash"] == ref["jobs_hash"], tag
    assert len(run["events"]) == len({e["key"] for e in run["events"]}) <= 24
    times = [e["t"] for e in run["events"]]
    assert times == sorted(times)
    selected = best_event(event_view(run, float("inf")))
    assert (selected["key"] if selected else None) == result["winner"]
    for event in run["events"]:
        if event["safe"]:
            assert event["slack_ms"] >= 0 and event["upper"] <= float(ref["limit_C"]) + 1e-8
    assert set(run["evidence"]) == {e["key"] for e in strict_improvements(run["events"])}
    if run["arm"] in ("frozen", "reuse"):
        assert result["status"] == ref["status"], tag
        assert result["winner"] == (ref["winner"] or None), tag
        if result["winner"]:
            assert abs(result["certificate"]["J"] - float(ref["J"])) < 1e-7
            assert abs(result["certificate"]["upper"] - float(ref["upper_C"])) < 1e-7


def one_summary(tag, ref, run, repeat):
    result, meta = run["result"], run["meta"]
    stage = result.get("search") or {}
    construct = [e for e in run["events"] if e["phase"].endswith("seed") or e["phase"] == "construct"]
    tuning = [e for e in run["events"] if e not in construct]
    safe_seeds = [e for e in construct if e["safe"]]
    seed_best = best_event(safe_seeds)
    winner = best_event(event_view(run, float("inf")))
    first_safe = next(iter(event_view(run, max(BUDGETS))), None)
    j = winner["J"] if winner else None
    by_key = {e["key"]: e for e in run["events"]}
    improvements = [by_key[e["origin"]]["J"] - e["J"] for e in tuning if e["safe"]]
    pending = run["elapsed_s"] - sum(run["stage_exclusive_s"].values())
    initialization = sum(run["first_specialization_s"].values())
    values = dict(tag=tag, arm=run["arm"], repeat=repeat, classes=int(ref["classes"]),
                  scenes=int(ref["scenes"]), requests=int(ref["requests"]),
                  distinct_rates=ref["distinct_rates"], date_model=ref["plant"],
                  deadline_ms=ref["deadline_ms"], thermal_limit_C=ref["limit_C"],
                  status=result["status"], elapsed_s=run["elapsed_s"], start_s=meta["python_entry_s"],
                  import_s=meta["import_s"], ready_s=meta["ready_s"],
                  solve_start_s=meta.get("solve_start_s"), specialization_first_calls_s=initialization,
                  other_exclusive_s=pending, full_frozen_status=ref["status"],
                  full_frozen_J=float(ref["J"]) if ref["J"] else None, final_J=j,
                  final_hash=result["winner"], final_upper_C=winner["upper"] if winner else None,
                  first_safe_s=first_safe["t"] if first_safe else None,
                  route=stage.get("route", meta.get("route")), screen_checks=stage.get("screen_attempts"),
                  screened=stage.get("screened", meta.get("screened")),
                  screened_maps=stage.get("screened_maps", meta.get("screened_maps")),
                  local_recipes=json.dumps(stage.get("local_recipes", meta.get("local_recipes"))),
                  local_maps=json.dumps(stage.get("local_maps", meta.get("local_maps"))),
                  cheap_checks=meta.get("cheap_checks"), cheap_seeds=meta.get("cheap_seeds"),
                  cheap_end_s=meta.get("cheap_end_s"), concrete_seeds=len(construct),
                  seed_mappings=len({e["mapping"] for e in construct}), safe_seeds=len(safe_seeds),
                  best_seed_J=seed_best["J"] if seed_best else None, tuning_certs=len(tuning),
                  tuning_safe=sum(e["safe"] for e in tuning),
                  positive_tunes=sum(value > 1e-7 for value in improvements),
                  best_tune_improvement_J=max(improvements, default=None),
                  winning_gain_pct=(100*(1-j/seed_best["J"])) if seed_best and j else None,
                  recovered=(seed_best is None and j is not None),
                  late_certificates=run["calls"].get("late_certificates", 0))
    values.update({f"{part}_s": run["stage_exclusive_s"].get(part, 0.) for part in PHASES})
    values.update({f"{part}_calls": run["calls"].get(part, 0) for part in PHASES})
    values.update({f"{part}_first_use_s": run["first_specialization_s"].get(part, 0.)
                   for part in ("thermal_kernel", "quota_kernel", "replay", "reference_energy", "dp")})
    values.update({k: run["calls"].get(k, 0) for k in (
        "certificate_trace_reused", "menu_replay_reused", "menu_score_reused")})
    for part, value in stage.get("stage_s", {}).items():
        values[f"frozen_{part}_inclusive_s"] = value
    return values


def budget_row(tag, arm, repeat, run, ref, budget):
    safe = event_view(run, budget)
    winner = best_event(safe)
    ref_energy = float(ref["J"]) if ref["J"] else None
    first_safe = safe[0] if safe else None
    row = dict(tag=tag, arm=arm, repeat=repeat, budget_s=budget,
               full_frozen_status=ref["status"], archive_J=ref_energy,
               safe=bool(winner), first_safe_s=first_safe["t"] if first_safe else None,
               J=winner["J"] if winner else None, key=winner["key"] if winner else None,
               upper_C=winner["upper"] if winner else None,
               slack_ms=winner["slack_ms"] if winner else None,
               gap_pct=100*(winner["J"]/ref_energy-1) if winner and ref_energy else None)
    for tolerance in TOL:
        goal = first_target(safe, ref_energy, tolerance)
        label = get_tolerance_key(tolerance)
        row[f"first_hit_{label}pct_s"] = goal["t"] if goal else None
        row[f"first_hit_{label}pct_phase"] = goal["phase"] if goal else None
        row[f"first_hit_{label}pct_key"] = goal["key"] if goal else None
    return row


def equal_events(base, reuse):
    def fields(e):
        return {k: v for k, v in e.items() if k != "t"}
    assert list(map(fields, base["events"])) == list(map(fields, reuse["events"]))
    assert base["result"]["jobs_hash"] == reuse["result"]["jobs_hash"]
    assert base["result"]["winner"] == reuse["result"]["winner"]
    assert base["result"]["status"] == reuse["result"]["status"]
    assert base["result"]["history"] == reuse["result"]["history"]
    assert base["result"]["certificate"] == reuse["result"]["certificate"]


def paired_rows(budget_rows, baseline="frozen"):
    for (tag, repeat, budget), group in groupby(sorted(budget_rows, key=lambda r: (
            r["tag"], r["repeat"], r["budget_s"])), key=lambda r: (r["tag"], r["repeat"], r["budget_s"])):
        subset = {row["arm"]: row for row in group}
        ref = subset[baseline]
        for arm, contender in subset.items():
            if arm == baseline:
                continue
            row = dict(tag=tag, repeat=repeat, budget_s=budget, arm=arm, baseline=baseline,
                       baseline_safe=ref["safe"], arm_safe=contender["safe"])
            if ref["safe"] and contender["safe"]:
                row.update(first_safe_saved_s=ref["first_safe_s"]-contender["first_safe_s"],
                           final_gap_vs_same_time_pct=100*(contender["J"]/ref["J"]-1))
            for tolerance in TOL:
                label = get_tolerance_key(tolerance)
                key = f"first_hit_{label}pct_s"
                a, b = contender[key], ref[key]
                row[f"arm_hit_{label}pct"] = a is not None
                row[f"baseline_hit_{label}pct"] = b is not None
                row[f"saved_to_{label}pct_s"] = b-a if a is not None and b is not None else None
            yield row


def individual_runs(folder):
    for path in sorted(folder.glob("*.json.gz")):
        tag, arm, repeat = path.name.removesuffix(".json.gz").split("__")
        yield tag, int(repeat), arm, read(path)


def archived_runs(folder):
    for path in sorted(folder.glob("*.json.gz")):
        bundle = read(path)
        tag = bundle["tag"]
        for run in bundle["runs"]:
            repeat = run.pop("repeat")
            run["evidence"] = {e["key"]: bundle["plans"][e["key"]]
                               for e in strict_improvements(run["events"])}
            yield tag, repeat, run["arm"], run


def export(args):
    check_inputs(args.root)
    mapping = rows(args.root)
    sources = set(json.loads((HERE / "frozen_inputs.json").read_text())["files"])
    inputs = {}
    records = archived_runs(args.receipts) if args.receipts else individual_runs(args.runs)
    for tag, repeat, arm, run in sorted(records, key=lambda row: (row[0], row[2], row[1])):
        assert arm == run["arm"] and (tag, repeat, arm) not in inputs
        source_check(run, sources, tag, mapping[tag])
        inputs[tag, repeat, arm] = run
    panel = {(tag, 1, arm) for tag in CASES for arm in ARMS}
    missing = panel - inputs.keys()
    if missing and not args.partial:
        raise ValueError(f"Missing registered units {sorted(missing)}")

    args.output.mkdir(parents=True, exist_ok=True)
    receipts = defaultdict(list)
    events, profiles, table, equivalence = [], [], [], []
    for (tag, repeat, arm), run in inputs.items():
        ref = mapping[tag]
        summary = one_summary(tag, ref, run, repeat)
        profiles.append(summary)
        events.extend(dict(tag=tag, repeat=repeat, arm=arm, **e) for e in run["events"])
        receipts[tag].append(dict(repeat=repeat, **run))
        if arm == "reuse":
            base = inputs[tag, repeat, "frozen"]
            equal_events(base, run)
            equivalence.append(dict(tag=tag, repeat=repeat, checks=summary["screen_checks"],
                                    events=len(run["events"]), winner=summary["final_hash"],
                                    status=summary["status"], frozen_s=base["elapsed_s"],
                                    reuse_s=run["elapsed_s"], ratio=base["elapsed_s"]/run["elapsed_s"],
                                    reused_traces=summary["certificate_trace_reused"],
                                    duplicate_replays=summary["menu_replay_reused"]))
        if tag in CASES and repeat == 1:
            table.extend(budget_row(tag, arm, repeat, run, ref, budget) for budget in BUDGETS)
    for name, data in (("phases", profiles), ("events", events), ("budget_by_case", table),
                       ("budget_summary", rate_summary(table)), ("equivalence", equivalence),
                       ("paired", paired_rows(table))):
        write_csv(args.output / f"{name}.csv", data)
    proof_dir = args.output / "receipts"
    proof_dir.mkdir(exist_ok=True)
    for tag, runs in receipts.items():
        # Deduplicate identical incumbent schedules across method arms.
        plans = {}
        for run in runs:
            plans.update(run.pop("evidence"))
        raw = json.dumps(dict(tag=tag, plans=plans, runs=runs), ensure_ascii=False,
                         allow_nan=False, separators=(",", ":")).encode()
        (proof_dir / f"{tag}.json.gz").write_bytes(gzip.compress(raw, compresslevel=9, mtime=0))
    print(f"{len(inputs)} runs, {len(equivalence)} exact-match checks, {len(events)} certificate events")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=lambda value: Path(value).resolve())
    inputs = p.add_mutually_exclusive_group()
    inputs.add_argument("--runs", type=Path, default=HERE / "runs")
    inputs.add_argument("--receipts", type=Path)
    p.add_argument("--output", type=Path, default=HERE / "data")
    p.add_argument("--partial", action="store_true")
    export(p.parse_args())


if __name__ == "__main__":
    main()

