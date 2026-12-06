"""Deliver a certified prototype schedule from an X1 case JSON."""
import argparse
import gzip
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter

from study import BUDGETS, HERE, check_inputs


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=lambda value: Path(value).resolve())
    parser.add_argument("case", type=Path)
    parser.add_argument("--arm", choices=("cheap", "late", "early"), required=True)
    parser.add_argument("--budget", type=float, required=True)
    args = parser.parse_args()
    if not 0 < args.budget <= max(BUDGETS):
        parser.error(f"Budget must be in (0, {max(BUDGETS)}] seconds")
    check_inputs(args.root)
    case = args.case.read_text(encoding="utf-8")
    with TemporaryDirectory(prefix="x1_ch4_schedule_") as temp:
        record = Path(temp) / "worker.json.gz"
        command = [sys.executable, "-B", "-X", "utf8", str(HERE / "study.py"), str(args.root),
                   "--worker", args.arm, str(perf_counter()), str(record),
                   "--worker-budget", str(args.budget)]
        subprocess.run(command, input=case, encoding="utf-8", check=True, stdout=sys.stderr)
        with gzip.open(record, mode="rt", encoding="utf-8") as handle:
            run = json.load(handle)
    safe = [e for e in run["events"] if e["safe"] and e["t"] <= args.budget]
    winner = min(safe, key=lambda e: (e["J"], e["key"]), default=None)
    status = run["result"]["status"]
    if winner is None and status == "safe":
        status = "no_safe_schedule_found"
    print(json.dumps(dict(case=run["case"], arm=args.arm, budget_s=args.budget, status=status,
                          solver_s=run["elapsed_s"], certificate=winner,
                          plan=run["evidence"][winner["key"]] if winner else None),
                     allow_nan=False))


if __name__ == "__main__":
    main()
