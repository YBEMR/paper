"""Developer validation and registered 88-case assessments of the independent adaptations."""
import argparse
import csv
import gzip
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
from time import perf_counter


HERE = Path(__file__).resolve().parent
PROJECT = HERE / "runtime/research/x1_ch3_progress_20261205"
META = json.loads((HERE / "protocol.json").read_bytes())
WORKER_START = perf_counter()
for KEY in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS", "NUMBA_NUM_THREADS"):
    os.environ[KEY] = "1"
sys.dont_write_bytecode = True


def rows(file):
    with file.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def case_from(row):
    case = {"id": row["case"], "counts": json.loads(row["counts"]), "plant": row["plant"],
            "scene_s": int(row["scene_s"]), "deadline_ms": int(row["deadline_ms"]),
            "tail_ms": int(row["tail_ms"]), "entry_clock": row["entry_clock"],
            "history_period": int(row["history_period"]) if row["history_period"] else None,
            "ambient_C": float(row["ambient_C"]), "limit_C": float(row["limit_C"])}
    if int(row["classes"]) == 4:
        case["profile"] = row["profile"]
    return case


def study(panel):
    all_rows = rows(PROJECT / "freeze/conditions.csv")
    if panel == "formal":
        official = [r for r in all_rows if r["panel"] == "formal"]
        if len(official) != 88 or len({r["tag"] for r in official}) != 88:
            raise ValueError("Expected 88 unique frozen formal cases")
        return [(r["tag"], case_from(r), r["jobs_hash"]) for r in official]
    by_tag = {r["tag"]: r for r in all_rows}
    result = []
    for spec in META["development"]:
        record = by_tag[spec["source"]]
        case = case_from(record)
        if "seconds" in spec:
            case["scene_s"] = spec["seconds"]
        result.append((spec["tag"], case, None if "seconds" in spec else record["jobs_hash"]))
    return result


def solve(payload):
    from independent import BudgetExceeded, cauws, niknafs
    import numpy as np
    from unittest.mock import patch

    case, data = payload["case"], payload["expected"]
    classes = len(case["counts"][0])
    for directory in ("deadline_quota", "four_task_tight", "formal_energy"):
        sys.path.insert(0, str(PROJECT / directory))
    import formal
    from formal import x, px
    from failure_certificate import explain
    from limits import evaluator
    from platform_four import activate, workload

    ambient, limit = case["ambient_C"], case["limit_C"]
    if ambient != 35:
        raise ValueError("This protocol only covers the registered 35 C cases")
    with patch.object(x.cm, "evaluate", evaluator(x.cm.evaluate, px, limit) if limit != 80 else x.cm.evaluate):
        if classes == 2:
            plant, entry, initial, history, jobs, horizon = formal.setup(case)
        else:
            reference, entry, initial, history = x.plant_entry(case)
            if case["history_period"] is None:
                entry = np.array(x.cm.old["pair"])
                initial = reference.idle(entry)
                peak = float(35 + max(initial[px.obs]))
                history = {"safe": peak < 80, "entry_peak": peak, "duration_s": 0}
            plant = activate(case["profile"])
            x.cm.matrices = px.matrices = plant.mat
            jobs, horizon = workload(case["counts"], case["scene_s"], case["deadline_ms"]*10, case["tail_ms"]*10)
        fingerprint = x.schedule_hash(jobs)
        if data is not None and fingerprint != data:
            raise ValueError(f"Frozen release-calendar identity mismatch: {fingerprint}")
        row = {**payload, "jobs_hash": fingerprint, "entry_clock": entry.tolist(),
               "initial_rise_K": initial.tolist(), "horizon_ticks": int(horizon),
               "history": history, "requests": len(jobs), "first_safe_s": None,
               "checks": 0, "certificates": 0, "arms": [], "winner": None, "certificate": None,
               "J": None, "peak_C": None, "upper_C": None}
        if not history["safe"] or history["entry_peak"] > limit + 1e-8:
            return dict(row, status="invalid_history", complete_s=perf_counter()-WORKER_START)
        proof = explain(jobs, px.dur)
        if proof["status"] == "proven_infeasible":
            return dict(row, status="proven_infeasible", witness=proof, complete_s=perf_counter()-WORKER_START)
        method = payload["method"]
        planner = {"cauws": cauws, "niknafs": niknafs}[method]
        settings = META["baseline_settings"][method]
        certificate_by_hash = {}
        plans = {}
        search = 0.
        for setting in settings:
            clock = perf_counter()
            stats = dict(solver_calls=0, model_reuse=0, thermal_resolves=0,
                         placement_checks=0, window_attempts=0)
            try:
                plan, reason = planner(jobs, horizon, entry, plant, px, initial, limit, setting,
                                       clock + payload["budget_s"] / len(settings), stats)
            except BudgetExceeded as exc:
                plan, reason = None, str(exc)
            search += perf_counter()-clock
            checks = stats["solver_calls"] if method == "cauws" else stats["placement_checks"]
            row["checks"] += checks
            arm = {"setting": setting, "reason": reason, **stats}
            if plan is not None:
                x.cm.validate(jobs, plan, horizon, entry)
                key = x.schedule_hash(plan)
                if key not in certificate_by_hash:
                    certificate_by_hash[key], _ = x.cm.evaluate(case["plant"], x.cm.ledger(jobs, plan, horizon, entry), initial)
                    plans[key] = plan.tolist()
                    row["certificates"] += 1
                cert = certificate_by_hash[key]
                arm.update(plan_hash=key, certificate=cert)
                if cert["safe"]:
                    if row["first_safe_s"] is None:
                        row["first_safe_s"] = perf_counter()-WORKER_START
                    if row["J"] is None or (cert["J"], key) < (row["J"], row["winner"]):
                        row.update(winner=key, certificate=cert, J=cert["J"],
                                   peak_C=cert["peak"], upper_C=cert["upper"])
            row["arms"].append(arm)
        return dict(row, status="safe" if row["winner"] else "no_safe_schedule_found",
                    checked_plans=plans, search_s=search, complete_s=perf_counter()-WORKER_START)


def save(path, result):
    path.parent.mkdir(parents=True, exist_ok=True)
    encoded = json.dumps(result, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode()
    temporary = path.with_suffix(".tmp")
    temporary.write_bytes(gzip.compress(encoded, mtime=0))
    temporary.replace(path)


def run(panel, methods, tags):
    cases = study(panel)
    if tags:
        unknown = set(tags) - {tag for tag, _, _ in cases}
        if unknown:
            raise ValueError(f"Unknown case tags: {unknown}")
        cases = [item for item in cases if item[0] in tags]
    budget = META["native_search_budget_s" if panel == "formal" else "development_search_budget_s"]
    hashes = {p: hashlib.sha256((HERE / p).read_bytes()).hexdigest()
              for p in ("independent.py", "run_audit.py", "protocol.json", "runtime_files.json")}
    for tag, case, expected in cases:
        for method in methods:
            file = HERE / f"results_v{META['revision']}" / panel / method / f"{tag}.json.gz"
            payload = dict(tag=tag, case=case, expected=expected, method=method, budget_s=budget, hashes=hashes)
            if file.exists():
                archived = json.loads(gzip.decompress(file.read_bytes()))
                if any(archived.get(k) != v for k, v in payload.items()):
                    raise RuntimeError(f"Refusing to overwrite mismatched existing result {file}")
                continue
            start = perf_counter()
            try:
                child = subprocess.run([sys.executable, "-X", "utf8", __file__, "--worker"],
                                       input=json.dumps(payload), text=True, encoding="utf-8", capture_output=True,
                                       timeout=budget+45)
                result = json.loads(child.stdout) if child.returncode == 0 else dict(
                    payload, status="program_error", diagnostic=child.stderr[-4000:])
            except subprocess.TimeoutExpired:
                result = dict(payload, status="process_timeout")
            result["process_wall_s"] = perf_counter()-start
            save(file, result)
            print(tag, method, result["status"], result.get("J"), round(result["process_wall_s"], 2), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--panel", choices=("development", "formal"), default="development")
    parser.add_argument("--method", choices=("cauws", "niknafs"), action="append")
    parser.add_argument("--tag", action="append")
    parser.add_argument("--worker", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.worker:
        result = solve(json.load(sys.stdin))
        from common import serial
        print(json.dumps(result, default=serial, allow_nan=False))
    else:
        run(args.panel, args.method or ("cauws", "niknafs"), args.tag)


if __name__ == "__main__":
    main()
