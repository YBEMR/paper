"""Build the frozen confirmation tables from raw runs or archived evidence."""

import argparse
from collections import defaultdict
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
import sys

from algorithm import CONFIG, sources
from confirm import ARMS, BUDGETS, PANEL


EDGES = (
    ("early_with_legacy", "legacy_early", "legacy_wait"),
    ("early_with_complement", CONFIG, "complement_wait"),
    ("evaluation_with_wait", "complement_wait", "legacy_wait"),
    ("evaluation_with_early", CONFIG, "legacy_early"),
    ("whole_policy", CONFIG, "legacy_wait"),
)
TOLERANCES = (0., .25, .5, 1., 2.)
GROUP = {**{tag: "long" for tag in PANEL[:4]}, **{tag: "tight" for tag in PANEL[4:6]}, "tight": "control"}


def checks(rows):
    expected = set(product(PANEL, ARMS, BUDGETS, (1, 2)))
    observed = {(r["tag"], r["arm"], r["budget_s"], r["repeat"]) for r in rows}
    assert len(rows) == len(observed) and observed == expected, (len(rows), expected - observed)
    assert all(r["checks"] <= 384 and r["seeds"] <= 20 and r["tuning"] <= 4 for r in rows)
    assert all((r["status"] == "safe") == bool(r["winner"]) for r in rows)
    assert all(r["solver_status"] == "proven_infeasible" and not r["safe"] for r in rows if r["tag"] == "tight")


def read_records(args, base):
    if args.raw:
        for path in sorted(args.raw.glob("*.json.gz")):
            blob = base.load(path)
            prime, *records = blob["runs"]
            assert prime["warmup"]
            for record in records:
                yield dict(record, source_file=path.name, warmup_s=prime["elapsed_s"], libraries=blob["libraries"])
    else:
        rows = []
        for path in sorted(args.published.glob("part_*.json.gz")):
            for bundle in base.load(path).values():
                rows.extend(dict(r, evidence={key: bundle["plans"][key] for key in r["plan_keys"]})
                            for r in bundle["runs"])
        yield from sorted(rows, key=lambda r: r["run_id"])


def group_summary(rows, overview, keys):
    for panel in ("all", "long", "tight", "control"):
        data = rows if panel == "all" else [row for row in rows if row["panel"] == panel]
        yield from (dict(panel=panel, **s) for s in overview(data, keys))


def comparisons(rows, grouped, middle):
    pairs = []
    for (tag, budget, rep), runs in grouped(rows, ("tag", "budget_s", "repeat")):
        methods = {r["arm"]: r for r in runs}
        for effect, arm, baseline in EDGES:
            test, ref = methods[arm], methods[baseline]
            shared = dict(effect=effect, tag=tag, panel=GROUP[tag], budget_s=budget, repeat=rep,
                          arm=arm, baseline=baseline)
            for field in ("first_safe_s", *(f"time_{t:g}pct_s" for t in TOLERANCES)):
                a, b = test.get(field), ref.get(field)
                both = a is not None and b is not None
                pairs.append(dict(**shared, metric=field, selected=a, comparator=b,
                                  delta=a-b if both else None,
                                  selected_only=int(a is not None and b is None),
                                  baseline_only=int(b is not None and a is None),
                                  selected_on_time=int(a is not None and test["returned_safe"]),
                                  baseline_on_time=int(b is not None and ref["returned_safe"])))
            a, b = test["final_J"], ref["final_J"]
            both = a is not None and b is not None
            pairs.append(dict(**shared, metric="final_energy_relative_pct", selected=a, comparator=b,
                              delta=100*(a/b-1) if both else None,
                              selected_only=int(a is not None and b is None),
                              baseline_only=int(b is not None and a is None),
                              selected_on_time=test["returned_safe"], baseline_on_time=ref["returned_safe"]))
    grouped_rows = []
    keys = ("effect", "budget_s", "metric")
    for panel in ("all", "long", "tight"):
        panel_rows = [r for r in pairs if r["panel"] != "control" and (panel == "all" or r["panel"] == panel)]
        for label, group in grouped(panel_rows, keys):
            common = [r for r in group if r["delta"] is not None]
            grouped_rows.append(dict(panel=panel, **dict(zip(keys, label)), n=len(group), common=len(common),
                                     selected_only=sum(r["selected_only"] for r in group),
                                     baseline_only=sum(r["baseline_only"] for r in group),
                                     selected_on_time=sum(r["selected_on_time"] for r in group),
                                     baseline_on_time=sum(r["baseline_on_time"] for r in group),
                                     median_selected=middle(common, "selected"), median_comparator=middle(common, "comparator"),
                                     median_delta=middle(common, "delta")))
    return pairs, grouped_rows


def collect(args, base, summary):
    references = {r["tag"]: r for r in summary.table(args.root / "freeze/conditions.csv")}
    from run5 import DEV

    assert not set(PANEL).intersection(DEV)
    args.output.mkdir(parents=True, exist_ok=True)
    evidence_path = args.output / "evidence"
    evidence_path.mkdir(exist_ok=True)
    bundles = defaultdict(dict)
    rows, events, actions = [], [], []
    for number, run in enumerate(read_records(args, base), 1):
        tag, arm, budget, elapsed = (run[k] for k in ("tag", "arm", "budget_s", "elapsed_s"))
        ref, result = references[tag], run["result"]
        assert result["jobs_hash"] == ref["jobs_hash"]
        reference = float(ref["J"]) if ref["J"] else None
        quality = base.quality(base.eligible(run), reference, max(0., elapsed-budget))
        if quality["safe"]:
            assert quality["winner"] in run["evidence"]
            assert quality["final_upper_C"] <= float(ref["limit_C"]) + 1e-8
        common = dict(run=number, tag=tag, panel=GROUP[tag], arm=arm, budget_s=budget, repeat=run["repeat"],
                      sequence=run["sequence"], reference_J=reference)
        stats, calls = run["search_stats"], run["calls"]
        rows.append(dict(**common, **quality, elapsed_s=elapsed, warmup_s=run["warmup_s"],
                         returned_safe=int(quality["safe"] and elapsed <= budget),
                         status=base.classify(run, quality), solver_status=result["status"],
                         solver_winner=result.get("winner"), stop_reason=stats.get("stop_reason"),
                         checks=stats.get("realized_checks", 0), seeds=stats.get("seeds", 0), tuning=stats.get("tuning", 0),
                         remaining_candidates=stats.get("unused_candidates"), dp_s=run["stage_exclusive_s"].get("dp", 0.),
                         evaluate_s=run["stage_exclusive_s"].get("evaluate", 0.),
                         reused_trajectory=calls.get("certificate_trace_reused", 0),
                         reused_local=calls.get("local_replay_reused", 0), reused_global=calls.get("full_replay_reused", 0),
                         source=run["source_file"]))
        for cert in run["events"]:
            events.append(dict(**common, **{k: cert[k] for k in ("t", "key", "phase", "safe", "J", "upper", "mapping")}))
        actions.extend(dict(**common, **action) for action in stats.get("decisions", ()))
        if not bundles[tag]:
            bundles[tag] = dict(tag=tag, plans={}, runs=[])
        pack = bundles[tag]
        for key, plan in run["evidence"].items():
            assert key not in pack["plans"] or pack["plans"][key] == plan
            pack["plans"][key] = plan
        archived = {k: v for k, v in run.items() if k != "evidence"}
        pack["runs"].append(dict(archived, run_id=number, plan_keys=list(run["evidence"])))
    checks(rows)
    for i, (tag, bundle) in enumerate(sorted(bundles.items()), 1):
        base.save(evidence_path / f"part_{i:02}.json.gz", {tag: bundle})
    pairs, comparisons_by_group = comparisons(rows, summary.grouped, summary.middle)
    for name, items in (
            ("runs.csv", rows), ("events.csv.gz", events), ("actions.csv.gz", actions),
            ("summary.csv", group_summary(rows, summary.overview, ("budget_s", "arm"))),
            ("cases.csv", summary.overview(rows, ("tag", "budget_s", "arm"))),
            ("paired.csv.gz", pairs), ("paired_summary.csv", comparisons_by_group)):
        base.write(args.output / name, items)
    digest = {p.name: sha256(p.read_bytes()).hexdigest() for p in sorted(evidence_path.glob("part_*.json.gz"))}
    (args.output / "evidence_sha256.json").write_text(json.dumps(digest, indent=2)+"\n", encoding="utf-8", newline="\n")
    print(f"{len(rows)} trials, {len(bundles)} cases, {len(events)} events", flush=True)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--sources", nargs=6)
    p.add_argument("--output", type=Path, required=True)
    group = p.add_mutually_exclusive_group(required=True)
    group.add_argument("--raw", type=Path)
    group.add_argument("--published", type=Path)
    args = p.parse_args()
    configured = sources(args.sources)
    args.root = configured.root
    sys.path[:0] = [str(configured.round2), str(configured.round5)]
    import analyze_round2 as base
    import analyze5 as summary

    collect(args, base, summary)


if __name__ == "__main__":
    main()
