"""Rebuild per-condition receipts, paired statistics, failures and plot data."""
import csv
from collections import Counter
import gzip
import json
from pathlib import Path
from statistics import mean, median

from run_audit import HERE, META, PROJECT, rows

OUT = HERE / "tables"
LEGACY = ("Zhou-based", "Li-based", "CAuWS-based", "Niknafs-based", "CAuWS+joint", "Niknafs+joint")
NEW = ("cauws", "niknafs")
REFERENCE = "MixedPrefix"


def emit(file, records):
    columns = list(dict.fromkeys(k for row in records for k in row))
    with (OUT / file).open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns)
        writer.writeheader()
        writer.writerows(records)


def read_receipts(panel, revision, serial=False):
    suffix = "_parallel" if panel == "formal" and not serial else ""
    root = HERE / f"results_v{revision}{suffix}" / panel
    receipts = {}
    for path in sorted(root.glob("*/*.json.gz")):
        r = json.loads(gzip.decompress(path.read_bytes()))
        key = r["tag"], r["method"]
        if key in receipts:
            raise ValueError(f"Duplicate receipt: {key}")
        receipts[key] = r
    return receipts


def metrics(raw):
    return {k: raw.get(k) for k in ("J", "peak_C", "upper_C", "complete_s", "process_wall_s", "first_safe_s", "winner")}


def measured(tag, method, r):
    if r is None:
        return dict(tag=tag, method=method, status="unrun")
    return dict(
        tag=tag, method=method, classes=len(r["case"]["counts"][0]), status=r["status"],
        temperature_limit_C=r["case"]["limit_C"], jobs_hash=r.get("jobs_hash"),
        **metrics(r), entry_peak_C=(r.get("history") or {}).get("entry_peak"),
        check_kind="MILP_calls" if method == "cauws" else "insertion_trials",
        checks=r.get("checks"), certificates=r.get("certificates"), search_s=r.get("search_s"),
        failures=json.dumps([dict(setting=a["setting"], reason=a["reason"]) for a in r.get("arms", [])
                             if a["reason"]], ensure_ascii=False),
        witness=json.dumps(r.get("witness"), ensure_ascii=False),
        diagnostic=r.get("diagnostic"), lane_logical_cpu=r.get("lane_logical_cpu"),
        execution=r.get("execution", "serial"),
        source=(f"results_v{META['revision']}" + ("_parallel" if r.get("execution") else "") +
                f"/{{panel}}/{method}/{tag}.json.gz"),
    )


def summary(group):
    pairs = [r for r in group if r["status"] == r["reference_status"] == "safe"]
    delta = [float(r["saving_pct"]) for r in pairs]
    baseline_wins = sum(float(r["J"]) < float(r["reference_J"])-1e-7 for r in pairs)
    ties = sum(abs(float(r["J"])-float(r["reference_J"])) <= 1e-7 for r in pairs)
    result = dict(method=group[0]["method"], n=len(group),
                  observed=sum(r["status"] != "unrun" for r in group),
                  safe=sum(r["status"]=="safe" for r in group), paired=len(pairs),
                  mean_saving_pct=mean(delta) if delta else None,
                  median_saving_pct=median(delta) if delta else None,
                  mixedprefix_win=len(pairs)-baseline_wins-ties,
                  tied=ties, mixedprefix_loss=baseline_wins)
    for stat in ("status", "reference_status"):
        result[stat+"_counts"] = json.dumps({k:sum(r[stat]==k for r in group) for k in sorted({r[stat] for r in group})})
    for k in ("J", "peak_C", "upper_C", "complete_s", "first_safe_s", "checks", "certificates"):
        source = pairs if k in ("J", "peak_C", "upper_C") else group
        values = [float(row[k]) for row in source if row.get(k) not in (None, "")]
        result[k+"_available_n"] = len(values)
        result[k+"_mean"] = mean(values) if values else None
        result[k+"_median"] = median(values) if values else None
    return result


def main():
    OUT.mkdir(exist_ok=True)
    dev = read_receipts("development", META["revision"])
    development = [measured(spec["tag"], method, dev.get((spec["tag"], method)))
                   for spec in META["development"] for method in NEW]
    for r in development:
        if "source" in r:
            r["source"] = r["source"].format(panel="development")
    emit("development.csv", development)

    freeze = PROJECT / "freeze"
    inputs = [r for r in rows(freeze / "conditions.csv") if r["panel"] == "formal"]
    prior = {(r["tag"],r["arm"]):r for r in rows(freeze / "baseline_pairs.csv")
             if r["scope"]=="formal" and r["arm"] in LEGACY}
    costs = {(r["tag"],r["arm"]):r for r in rows(freeze / "baseline_budget_audit.csv")
             if r["scope"]=="formal" and r["arm"] in LEGACY}
    current = read_receipts("formal", META["revision"])
    serial = [measured(tag, method, r) for (tag, method), r in read_receipts("formal", META["revision"], serial=True).items()]
    for r in serial:
        r["source"] = r["source"].format(panel="formal")
    if serial:
        emit("formal_serial_checkpoint.csv", serial)
    combined = []
    for condition in inputs:
        tag = condition["tag"]
        keys = dict(reference_status=condition["status"], reference_J=condition["J"],
                    reference_peak_C=condition["peak_C"], reference_upper_C=condition["upper_C"],
                    reference_winner=condition["winner"], reference_checks=condition["screen_checks"],
                    reference_source=condition["source"], classes=condition["classes"],
                    family=condition["family"], jobs_hash=condition["jobs_hash"])
        for arm in (*LEGACY, *NEW):
            name = tag, arm
            if arm in LEGACY:
                row, cost = prior[name], costs[name]
                assert row["jobs_hash"] == cost["jobs_hash"] == keys["jobs_hash"]
                assert row["winner"] == keys["reference_winner"]
                entry = dict(tag=tag, method=arm, status=row["baseline_status"], J=row["baseline_J"],
                             peak_C=row["baseline_peak_C"], winner=row["baseline_winner"], source=row["source"],
                             check_kind=cost["inspection_kind"], checks=cost["inspections"],
                             certificates=cost["distinct_certificates"], registered_status=row["baseline_status"])
                if row["baseline_status"] == "undelivered" and condition["status"] == "proven_infeasible":
                    entry["status"] = "proven_infeasible"
            else:
                r = current.get(name)
                if r is not None and r["status"] not in ("program_error", "process_timeout"):
                    assert r["jobs_hash"] == keys["jobs_hash"] and r["requests"] == int(condition["requests"])
                entry = measured(tag, arm, r)
                if "source" in entry:
                    entry["source"] = entry["source"].format(panel="formal")
            entry.update(keys)
            entry["saving_pct"] = (100*(1-float(keys["reference_J"])/float(entry["J"]))
                                   if entry["status"] == keys["reference_status"] == "safe" else None)
            combined.append(entry)
    emit("formal_cases.csv", inputs)
    emit("formal_pairs.csv", combined)
    emit("formal_failures.csv", [r for r in combined if r["status"] != "safe" or r["reference_status"] != "safe"])
    grouped = [summary([r for r in combined if r["method"] == arm]) for arm in (*LEGACY, *NEW)]
    emit("formal_summary.csv", grouped)
    fail = Counter()
    for record in current.values():
        for arm in record.get("arms", []):
            reason = arm["reason"]
            if reason:
                fail[(record["method"], record["status"], reason.split(":", 1)[0])] += 1
    if fail:
        emit("formal_attempt_failures.csv", [dict(method=method, case_status=status,
                                                reason=reason, failed_arms=count)
            for (method, status, reason), count in sorted(fail.items())])
    strata = [dict(classes=classes, **summary([
        r for r in combined if r["method"] == arm and str(r["classes"]) == classes
    ])) for arm in (*LEGACY, *NEW) for classes in ("2", "4")]
    emit("formal_strata.csv", strata)
    if len(current) == 176:
        independent = (*LEGACY[:2], *NEW)
        safe_sets = [
            {r["tag"] for r in combined if r["method"] == arm and r["status"] == r["reference_status"] == "safe"}
            for arm in independent
        ]
        tags = set.intersection(*safe_sets)
        if tags:
            emit("formal_shared_subset.csv", [
                summary([r for r in combined if r["tag"] in tags and r["method"] == arm])
                for arm in independent
            ])
    for result in grouped:
        print(*(result[k] for k in ("method", "observed", "safe", "paired", "mean_saving_pct",
                                   "median_saving_pct", "mixedprefix_win", "tied", "mixedprefix_loss")))


if __name__=="__main__":
    main()
