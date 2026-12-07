"""Run the original incumbent verifier while isolating electrical profiles."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import gzip
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from analyze5 import table
from run5 import electrical_groups


def check_batch(root, round1, files):
    sys.path[:0] = [str(round1), str(root / "formal_energy"), str(root / "four_task_tight"), str(root)]
    from verify import one
    import formal
    import benchmark
    import common
    import evaluate
    import four
    import retime
    import run_adapt

    x = four.x
    restore = [(formal, name) for name in ("setup", "solve_case", "menu", "relax")]
    restore.extend((x, name) for name in ("assignment", "release_index", "dispatch"))
    restore.extend(((evaluate, "average"), (x.cm, "matrices"), (x.px, "matrices")))
    restore.extend((module, name) for module in (x.px, common, benchmark, run_adapt, retime)
                   for name in ("dur", "act", "bs", "inc") if hasattr(module, name))
    originals = [(module, name, getattr(module, name)) for module, name in restore]
    result = []
    for path in files:
        try:
            result.append(one(root, path))
        finally:
            for module, name, value in originals:
                setattr(module, name, value)
    return result


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    for name in ("root", "round1"):
        ap.add_argument(name, type=lambda value: Path(value).resolve())
    ap.add_argument("--evidence", type=Path)
    ap.add_argument("--output", type=Path)
    ap.add_argument("--worker", nargs="+", type=Path)
    args = ap.parse_args()
    if args.worker:
        print(json.dumps(check_batch(args.root, args.round1, args.worker), allow_nan=False))
        return
    sys.path.insert(0, str(args.round1))
    from study import check_inputs
    check_inputs(args.root)
    refs = {row["tag"]: row for row in table(args.root / "freeze/conditions.csv")}
    with TemporaryDirectory(prefix="x1_certificates_") as temporary:
        files = {}
        for path in sorted(args.evidence.glob("part_*.json.gz")):
            pack = json.loads(gzip.decompress(path.read_bytes()))
            for tag, receipt in pack.items():
                assert tag not in files
                files[tag] = Path(temporary) / f"{len(files):03}.json.gz"
                files[tag].write_bytes(gzip.compress(json.dumps(receipt, allow_nan=False, separators=(",", ":")).encode()))
        groups = electrical_groups(refs, files)
        blocks = [group[i:i+12] for group in groups for i in range(0, len(group), 12)]

        def execute(tags):
            command = [sys.executable, "-B", "-X", "utf8", __file__, str(args.root), str(args.round1),
                       "--worker", *(str(files[t]) for t in tags)]
            outcome = subprocess.run(command, capture_output=True, encoding="utf-8", timeout=220)
            if outcome.returncode:
                raise RuntimeError(f"Verification failed for {tags}: {outcome.stderr}")
            result = json.loads(outcome.stdout)
            print(len(tags), sum(r["plans_checked"] for r in result), flush=True)
            return result

        with ThreadPoolExecutor(max_workers=3) as executor:
            checked = [row for batch in executor.map(execute, blocks) for row in batch]
    assert len(checked) == len(files)
    report = dict(conditions=len(checked), distinct_plans=sum(r["plans_checked"] for r in checked),
                  cases=sorted(checked, key=lambda r: r["tag"]))
    args.output.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
