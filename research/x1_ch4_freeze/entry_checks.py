"""Check the public entry, its deadline modes, and reused complete-mode evidence."""

import argparse
from collections import Counter
import csv
import json
from pathlib import Path
import subprocess
import sys

from algorithm import HERE, paths, registered, solve, solve_many, sources


def read(path):
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def verify_reused(args):
    refs = {r["tag"]: r for r in read(args.root / "freeze" / "conditions.csv")}
    selected = [r for r in read(args.round5 / "data" / "matrix.csv") if r["arm"] == "selected"]
    assert len(selected) == 109 and len({r["tag"] for r in selected}) == 109
    panels = Counter(r["panel"] for r in selected)
    assert panels == {"formal": 88, "thermal": 14, "mixed_thermal": 1, "prior_holdout": 4, "new_holdout": 2}
    for row in selected:
        ref = refs[row["tag"]]
        assert row["configuration"] == "protected_current"
        assert row["status"] == ref["status"] and row["jobs_hash"] == ref["jobs_hash"]
        assert row["winner"] == ref["winner"] and row["exact_winner"] == "1"
        if ref["J"]:
            assert float(row["final_J"]) == float(ref["J"])
    assert sum(r["safe"] == "1" for r in selected) == 104
    original = json.loads((args.round5 / "data/verification.json").read_bytes())
    assert original["conditions"] == 109 and original["distinct_plans"] == 480
    assert max(r["largest_abs_energy_diff_J"] for r in original["cases"]) == 0
    return refs


def cli(args, *arguments):
    cmd = [sys.executable, "-B", "-X", "utf8", str(HERE / "algorithm.py"), "--sources", *paths(args), *arguments]
    process = subprocess.run(cmd, capture_output=True, encoding="utf-8", timeout=90)
    if process.returncode:
        raise RuntimeError(process.stderr)
    return json.loads(process.stdout)


def summary(mode, tag, result):
    plan, cert = result["plan"], result["certificate"]
    if result["status"] == "safe":
        assert plan and cert and cert["safe"] and cert["upper"] <= result["case"]["limit_C"] + 1e-8
    else:
        assert plan is cert is None
    return dict(mode=mode, tag=tag, status=result["status"], winner=result["winner"], J=cert["J"] if cert else None,
                elapsed_s=result["elapsed_s"], budget_s=result["budget_s"], overrun_s=result["budget_overrun_s"],
                supervisor_reason=result["supervisor_reason"], cleanup_s=result["cleanup_s"])


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--sources", nargs=6)
    p.add_argument("--output", type=Path, required=True)
    args = p.parse_args()
    configured = sources(args.sources)
    cases = registered(configured)
    refs = verify_reused(configured)
    scope = paths(configured)
    checks = []

    complete = cli(configured, "--case", "D2_25")
    assert complete["winner"] == refs["D2_25"]["winner"]
    assert complete["jobs_hash"] == refs["D2_25"]["jobs_hash"]
    checks.append(summary("cli_complete", "D2_25", complete))
    failure = solve(cases["tight"], source_paths=scope)
    assert failure["status"] == "proven_infeasible" and failure["diagnosis"]["status"] == "proven_infeasible"
    checks.append(summary("api_complete_failure", "tight", failure))

    pair = ("heavy_8", "two_shift7")
    timed = solve_many([cases[tag] for tag in pair], warmup=cases["PLLI"], budget_s=5., source_paths=scope)
    assert len(timed) == len(pair) and all(r["warmup_elapsed_s"] > 0 for r in timed)
    for tag, row in zip(pair, timed):
        assert row["jobs_hash"] == refs[tag]["jobs_hash"]
        checks.append(summary("api_soft_batch", tag, row))
    supervised = cli(configured, "--case", "PHHI@49.6", "--budget", "15", "--supervised")
    assert supervised["tag"] == "PHHI@49.6" and supervised["supervisor_reason"] in ("snapshot", "completed")
    checks.append(summary("cli_supervised", "PHHI@49.6", supervised))
    empty = cli(configured, "--case", "PHHI@49.6", "--budget", ".05", "--supervised")
    assert empty["tag"] == "PHHI@49.6" and empty["supervisor_reason"] == "snapshot" and empty["plan"] is None
    checks.append(summary("cli_empty_snapshot", "PHHI@49.6", empty))

    args.output.write_text(json.dumps(dict(reused_complete_cases=109, reused_exact_safe=104, entry_checks=checks),
                                      indent=2, ensure_ascii=False)+"\n", encoding="utf-8", newline="\n")
    print("Frozen matrix and six public entry checks completed", flush=True)


if __name__ == "__main__":
    main()
