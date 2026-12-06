"""Measure startup and repeat solving separately on the frozen entry point."""
import argparse
from contextlib import closing
import json
from pathlib import Path
import subprocess
import sys
from time import perf_counter

from analyze import write_csv
from study import HERE, case_input, check_inputs, rows


TAGS = ("PLLI", "heavy_8", "four_mix_8", "PHHI@49.6")


def measure(root, launch):
    case = json.load(sys.stdin)
    entry = perf_counter()
    sys.path.insert(0, str(root))
    from final_algorithm import algorithm
    started = perf_counter()
    reference = None
    durations = {}
    with closing(algorithm.records([case] * 3)) as batch:
        for label in ("first_solve_s", "warm_solve_1_s", "warm_solve_2_s"):
            start = perf_counter()
            result = algorithm.delivery(next(batch))
            durations[label] = perf_counter() - start
            identity = tuple(result[k] for k in ("jobs_hash", "status", "winner", "certificate"))
            if reference is None:
                reference = identity
            elif reference != identity:
                raise RuntimeError(f"Frozen warm solve changed {case['id']}: {label}")
    return dict(entry_s=entry-launch, entry_import_s=started-entry,
                first_delivery_s=started-launch+durations["first_solve_s"],
                **durations, status=reference[1], winner=reference[2])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=lambda p: Path(p).resolve())
    parser.add_argument("--output", type=Path, default=HERE / "data/warm_probe.csv")
    parser.add_argument("--cases", choices=TAGS, nargs="+", default=TAGS)
    parser.add_argument("--worker", type=float)
    args = parser.parse_args()
    if args.worker is not None:
        print(json.dumps(measure(args.root, args.worker), allow_nan=False))
        return
    check_inputs(args.root)
    conditions = rows(args.root)
    records = []
    for tag in args.cases:
        row = conditions[tag]
        call = [
            sys.executable, "-B", "-X", "utf8", __file__, str(args.root),
            "--worker", str(perf_counter()),
        ]
        run = subprocess.run(call, input=json.dumps(case_input(row)), encoding="utf-8",
                             capture_output=True, timeout=140)
        if run.returncode:
            raise RuntimeError(run.stderr)
        record = json.loads(run.stdout)
        if record["winner"] != (row["winner"] or None) or record["status"] != row["status"]:
            raise RuntimeError(f"Frozen archive mismatch for {tag}")
        records.append(dict(tag=tag, **record))
        print(tag, record["first_delivery_s"], record["warm_solve_1_s"], flush=True)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    write_csv(args.output, records)


if __name__ == "__main__":
    main()
