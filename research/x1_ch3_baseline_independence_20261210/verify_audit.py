"""Exact small schedule check and formal admission from verified development receipts."""
import argparse
import gzip
from itertools import product
from time import perf_counter
import json

from run_audit import HERE, META, PROJECT, rows, solve, study


def exact_checks():
    import numpy as np
    from independent import DEVICE, fit_block, insert

    jobs = np.array([[0, 0, 13, 0, 2], [1, 1, 18, 0, 3]])
    durations = np.full((2, 12), 1000)
    durations[0, [0, 1, 8]] = [5, 2, 4]
    durations[1, [0, 1, 8]] = [9, 3, 5]
    energy = np.full((2, 12), 1000.)
    energy[0, [0, 1, 8]] = [3., 4., 6.]
    energy[1, [0, 1, 8]] = [1., 2., 3.]
    available = np.array([0, 0])
    clocks = np.array([0, 8])
    for old in ((), (9,)):
        for capped in (False, True):
            weights = np.broadcast_to(DEVICE, (1, 2, 12))
            heat = (weights, [0.]) if capped else None
            choices = []
            for i, job in enumerate(jobs):
                options = []
                for f in (0, 1, 8):
                    begin = max(job[4], available[DEVICE[f]] + 5*(f != clocks[DEVICE[f]]))
                    for s in range(begin, job[2]-1-durations[i, f]):
                        e = s+durations[i, f]
                        if all(abs(e-t) >= 2 for t in old):
                            options.append((f, s, e))
                choices.append(options)
            costs = []
            for a, b in product(*choices):
                if abs(a[2]-b[2]) < 2 or (capped and DEVICE[a[0]]+DEVICE[b[0]]):
                    continue
                if DEVICE[a[0]] == DEVICE[b[0]]:
                    left, right = sorted((a,b), key=lambda r:r[1])
                    if left[2]+5*(left[0] != right[0]) > right[1]:
                        continue
                costs.append(energy[0,a[0]]+energy[1,b[0]])
            plan, optimal, _ = fit_block(jobs, durations, energy, available, clocks, old, heat, perf_counter()+8)
            assert costs and optimal and sum(energy[i,f] for i,(f,_,_) in enumerate(plan)) == min(costs)
            assert abs(plan[0,2]-plan[1,2]) >= 2
            assert all(abs(e-t) >= 2 for _,_,e in plan for t in old)

    model = np.zeros(12), np.zeros_like(energy), energy, np.zeros((1,2)), np.ones(1)
    for late, pace in ((True, 0.), (False, 4.)):
        slots = {"placement_checks": 0}
        a = insert(0, jobs, [(0,0),(0,8)], [], 0, model, durations, slots, late, pace)
        b = insert(1, jobs, [(0,0),(0,8)], [a], 1, model, durations, slots, late, pace)
        assert a and b and abs(a[3]-b[3]) >= 2 and slots["placement_checks"] >= 2
    # Prove that all formal inputs remain those of the freeze, including non-safe cases.
    official = study("formal")
    assert len(official) == 88
    assert len({payload[0] for payload in official}) == 88
    frozen = rows(PROJECT / "freeze/conditions.csv")
    assert sum(r["panel"] == "formal" and r["status"] == "safe" for r in frozen) == 85
    print("Exact timetable, mode, switch, CPU-post and heat-row tests passed.")


def receipts(method):
    folder = HERE / f"results_v{META['revision']}" / "development" / method
    return {f.name[:-8]: json.loads(gzip.decompress(f.read_bytes())) for f in folder.glob("*.json.gz")}


def admission(method):
    records = receipts(method)
    assert set(records) == {r["tag"] for r in META["development"]}, (method, "development receipts missing")
    safe_classes = {len(r["case"]["counts"][0]) for r in records.values() if r["status"] == "safe"}
    assert safe_classes == {2,4}, (method, "missing ordinary two/four-class certificate", safe_classes)
    assert records["dev_invalid_history"]["status"] == "invalid_history"
    assert all(r["status"] in ("safe", "no_safe_schedule_found", "invalid_history", "proven_infeasible")
               for r in records.values())
    reference = records["dev_light"]
    assert reference["history"]["entry_peak"] < reference["peak_C"]
    query = {k: reference[k] for k in ("tag", "method", "expected", "case", "budget_s", "hashes")}
    query["case"] = dict(reference["case"], limit_C=(reference["history"]["entry_peak"] + reference["peak_C"])/2)
    import numpy as np
    from unittest.mock import patch
    saved = np.asarray(reference["checked_plans"][reference["winner"]], dtype=np.int64)
    # Isolate the final certifier: the same validated actions must be thermally unsafe.
    with patch(f"independent.{method}", return_value=(saved, None)):
        result = solve(query)
    assert result["status"] == "no_safe_schedule_found"
    assert any(a.get("certificate") and not a["certificate"]["safe"] for a in result["arms"])
    print(method, "formal admission passed including a real unsafe schedule certificate.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--admit", choices=("cauws", "niknafs"))
    args = parser.parse_args()
    exact_checks()
    if args.admit:
        admission(args.admit)
