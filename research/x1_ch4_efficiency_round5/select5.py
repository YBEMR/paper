"""Record a test configuration from the completed development screen."""

import argparse
import hashlib
import json
from pathlib import Path

from analyze5 import table
from run5 import DEV, SCREEN


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("screen", type=Path)
    ap.add_argument("output", type=Path)
    args = ap.parse_args()
    path = args.screen / "summary.csv"
    data = table(path)
    warm = {r["arm"]: r for r in data if r["batch"] == "screen_sweep" and r["budget_s"] == "1.5"}
    assert set(warm) == set(SCREEN) and all(int(r["runs"]) == 2*len(DEV) for r in warm.values())
    cold = {r["arm"]: r for r in data if r["batch"] == "cold_screen"}
    assert len(cold) == 3 and all(int(r["runs"]) == 4 for r in cold.values())
    fixed = {r["arm"]: r for r in data if r["batch"] == "screen_sweep" and not r["budget_s"]}
    assert fixed["protected_fixed"]["hit_0pct"] == fixed["protected_fixed"]["reference_count"]
    baseline, simplified = warm["native_mix"], warm["current_only"]
    contract = ("safe", "hit_1pct", "returned_hit_1pct")
    not_worse = all(int(simplified[key]) >= int(baseline[key]) for key in contract)
    simplified_no_slower = float(simplified["median_time_1pct_s"]) <= float(baseline["median_time_1pct_s"])
    simplify = not_worse and int(simplified["overruns"]) <= int(baseline["overruns"]) and simplified_no_slower
    result = dict(configuration="protected_current" if simplify else "protected_fixed",
                  source="completed development screen, before matrix and formal timings",
                  selection_input_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                  complete_mode="native seed order and original four legacy nominations after full certification",
                  soft_mode=dict(price_slots=1, legacy_slots=3, trigger_after_certificates=2,
                                 cost_estimate="current_trial" if simplify else "current_and_previous_flow",
                                 first_cold_retime_reserve_s=2.5),
                  implementation=dict(reuse=True, dp_time_envelope=True),
                  comparisons={arm: {k: warm[arm][k] for k in (*contract, "overruns", "median_time_1pct_s")}
                               for arm in ("native_mix", "current_only", "zero_price", "deferred",
                                           "legacy_only", "two_plus_two", "trigger_one", "trigger_four")},
                  cold={arm: {k: row[k] for k in ("safe", "hit_1pct", "returned_hit_1pct", "overruns", "max_overrun_s")}
                        for arm, row in cold.items()})
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2, allow_nan=False)+"\n", encoding="utf-8", newline="\n")
    print(result["configuration"], flush=True)


if __name__ == "__main__":
    main()
