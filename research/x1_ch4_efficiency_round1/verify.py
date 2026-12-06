"""Re-certify each distinct published incumbent with the frozen X1 evaluator."""
import argparse
import json
from pathlib import Path
import subprocess
import sys

from analyze import read
from study import HERE, check_inputs


def one(root, file):
    sys.path.insert(0, str(root))
    for part in ("formal_energy", "four_task_tight"):
        sys.path.insert(0, str(root / part))
    from final_algorithm import algorithm
    import formal
    import numpy as np

    bundle = read(file)
    runs = bundle["runs"]
    plans = bundle["plans"]
    if not plans:
        return dict(tag=bundle["tag"], plans_checked=0, largest_abs_energy_diff_J=0.)
    x = formal.x
    case = runs[0]["case"]
    assert all(run["case"] == case for run in runs)
    lookup = {}
    for run in runs:
        for event in run["events"]:
            if event["safe"] and event["key"] in plans:
                lookup.setdefault(event["key"], []).append(event)
    assert set(lookup) == set(plans)

    class Complete(Exception):
        pass

    stats = dict(tag=bundle["tag"], plans_checked=0, largest_abs_energy_diff_J=0.)
    def audit(active_case, *_args, **_kwargs):
        plant, entry, initial, hist, jobs, horizon = formal.setup(active_case)
        assert hist["safe"] and hist["entry_peak"] <= active_case["limit_C"] + 1e-8
        for run in runs:
            result = run["result"]
            assert x.schedule_hash(jobs) == result["jobs_hash"]
            assert np.array_equal(entry, result["entry"])
            assert np.allclose(initial, result["initial_rise_K"], atol=1e-9, rtol=0)
            assert horizon == result["H_ticks"]
        for key, encoded in plans.items():
            plan = np.asarray(encoded, dtype=np.int64)
            assert x.schedule_hash(plan) == key
            x.cm.validate(jobs, plan, horizon, entry)
            ledger = x.cm.ledger(jobs, plan, horizon, entry)
            cert, _ = x.cm.evaluate(active_case["plant"], ledger, initial)
            assert cert["safe"] and cert["upper"] <= active_case["limit_C"] + 1e-8
            assert cert["unc"] == 0
            mapping = x.hashlib.sha256((plan[:, 0] >= 8).tobytes()).hexdigest()
            for event in lookup[key]:
                assert event["mapping"] == mapping and event["switches"] == ledger[3]
                assert event["slack_ms"] == float(min(jobs[:, 2] - plan[:, 2] - 2) / 10)
                assert all(abs(cert[k] - event[k]) <= 1e-7 for k in ("J", "upper", "peak"))
                assert abs(ledger[2] - event["reference_J"]) <= 1e-7
                stats["largest_abs_energy_diff_J"] = max(stats["largest_abs_energy_diff_J"],
                                                         abs(cert["J"] - event["J"]))
            stats["plans_checked"] += 1
        raise Complete

    formal.solve_case = audit
    try:
        next(algorithm.records([case]))
    except Complete:
        return stats
    raise RuntimeError("Did not reach frozen worker context")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=lambda item: Path(item).resolve())
    parser.add_argument("--receipts", type=Path, default=HERE / "data" / "receipts")
    parser.add_argument("--output", type=Path, default=HERE / "data" / "verification.json")
    parser.add_argument("--one", type=Path)
    args = parser.parse_args()
    if args.one:
        print(json.dumps(one(args.root, args.one), allow_nan=False))
        return
    check_inputs(args.root)
    output = []
    for path in sorted(args.receipts.glob("*.json.gz")):
        run = subprocess.run([sys.executable, "-B", "-X", "utf8", __file__, str(args.root),
                              "--one", str(path)], capture_output=True, encoding="utf-8",
                             timeout=100)
        if run.returncode:
            raise RuntimeError(run.stderr)
        record = json.loads(run.stdout)
        output.append(record)
        print(path.name, record["plans_checked"], flush=True)
    receipt = dict(conditions=len(output), distinct_plans=sum(r["plans_checked"] for r in output),
                   cases=output)
    args.output.write_text(json.dumps(receipt, indent=2, allow_nan=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()

