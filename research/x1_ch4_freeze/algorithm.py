"""Frozen Chapter 4 solver entry for registered X1 conditions."""

import argparse
from contextlib import redirect_stdout
from importlib import import_module
import json
import math
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter


HERE = Path(__file__).resolve().parent
NAMES = ("root", "round1", "round2", "round3", "round4", "round5")
SIBLINGS = ("x1_ch3_progress_20261205", *(f"x1_ch4_efficiency_round{i}" for i in range(1, 6)))
CONFIG = "protected_current"


def sources(values=None):
    paths = values if values is not None else [HERE.parent / name for name in SIBLINGS]
    if len(paths) != len(NAMES):
        raise ValueError("Expected the Chapter 3 root and five Chapter 4 round paths")
    result = argparse.Namespace(**{name: Path(path).resolve() for name, path in zip(NAMES, paths)}, selected=CONFIG)
    return result


def paths(args):
    return [str(getattr(args, name)) for name in NAMES]


def runtime(args):
    sys.path.insert(0, str(args.round5))
    import run5
    return run5, run5.load(args)


def request_worker(args, request, launch, snapshot=None, setup=None):
    run5, r4 = runtime(args)
    if setup is not None:
        r4.modules(args)
        import_module("formal")  # Initialize the frozen model's support-module paths.
        setup(request["arm"])
    args.snapshot = snapshot
    return run5.worker(args, r4, request, launch)


def registered(args):
    sys.path.insert(0, str(args.round1))
    from study import case_input, check_inputs, rows

    check_inputs(args.root)
    return {name: case_input(row) for name, row in rows(args.root).items()}


def entry(name, case, budget):
    if budget is not None and (not math.isfinite(budget) or budget <= 0):
        raise ValueError("The wall budget must be finite and positive")
    counts = case["counts"]
    if case.get("ambient_C", 35) != 35 or len(counts) < 2 or len(counts[0]) not in (2, 4):
        raise ValueError("Expected the registered 35 C X1 model, with at least two scenes and two or four task classes")
    if any(len(row) != len(counts[0]) for row in counts):
        raise ValueError("All scenes must use the same task class dimension")
    return dict(tag=name, case=case, budget=budget)


def command(args, script, launch):
    return [sys.executable, "-B", "-X", "utf8", str(script), "--sources", *paths(args), "--worker", repr(launch)]


def launch_request(args, request, output, *, supervised=False, script=Path(__file__)):
    start = perf_counter()
    worker = command(args, script, start)
    payload = json.dumps(request, allow_nan=False)
    if supervised:
        _, r4 = runtime(args)
        with redirect_stdout(sys.stderr):
            r4.supervised(worker, request, output, start)
    else:
        subprocess.run([*worker, "--output", str(output)], input=payload, encoding="utf-8", check=True)
    import gzip

    return json.loads(gzip.decompress(output.read_bytes()))


def delivery(row):
    result = dict(row["result"])
    winner = result.get("winner")
    plan = row["evidence"].get(winner)
    if winner:
        assert result["status"] == "safe" and result["certificate"]["safe"] and plan is not None
        assert result["certificate"]["upper"] <= row["case"]["limit_C"] + 1e-8
    else:
        assert plan is None
    elapsed, budget = row["elapsed_s"], row["budget_s"]
    result.update(algorithm=CONFIG, tag=row["tag"], case=row["case"], winner=winner,
                  certificate=result.get("certificate"), plan=plan,
                  elapsed_s=elapsed, budget_s=budget,
                  budget_overrun_s=max(0., elapsed-budget) if budget is not None else 0.,
                  supervisor_reason=row.get("supervisor_reason"), cleanup_s=row.get("cleanup_s"))
    return result


def solve(case, *, budget_s=None, supervised=False, source_paths=None):
    """Solve one registered-format case in a fresh worker and return its certificate."""
    args = sources(source_paths)
    if supervised and budget_s is None:
        raise ValueError("Supervision requires a wall budget")
    item = entry(case["id"], case, budget_s)
    task = dict(arm=CONFIG, mode="cold", repeat=1, budget=budget_s, cases=[item])
    with TemporaryDirectory(prefix="x1_ch4_") as folder:
        records = launch_request(args, task, Path(folder) / "solve.json.gz", supervised=supervised)
    return delivery(records["runs"][0])


def electrical_profile(item):
    case = item["case"]
    return len(case["counts"][0]), case["profile"] or case["plant"].split("-")[-1]


def solve_many(cases, *, warmup, budget_s=None, source_paths=None):
    """Solve several flows in one electrical-profile worker after explicit prewarming."""
    if not cases:
        return []
    args = sources(source_paths)
    prime = entry(warmup["id"], warmup, None)
    items = [entry(case["id"], case, budget_s) for case in cases]
    if any(electrical_profile(item) != electrical_profile(prime) for item in items):
        raise ValueError("The warm-up and all measured cases must share an electrical profile")
    task = dict(arm=CONFIG, mode="flow", repeat=1, budget=None, cases=[prime, *items])
    with TemporaryDirectory(prefix="x1_ch4_") as folder:
        records = launch_request(args, task, Path(folder) / "batch.json.gz")
    warm_seconds = records["runs"][0]["elapsed_s"]
    return [dict(delivery(row), warmup_elapsed_s=warm_seconds) for row in records["runs"] if not row.get("warmup")]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sources", nargs=6, metavar="PATH")
    parser.add_argument("--budget", type=float, metavar="SECONDS")
    parser.add_argument("--supervised", action="store_true")
    parser.add_argument("--warmup", metavar="REGISTERED_CASE")
    parser.add_argument("--out", type=Path)
    inputs = parser.add_mutually_exclusive_group(required=True)
    inputs.add_argument("--case", nargs="+")
    inputs.add_argument("--config", type=Path)
    inputs.add_argument("--worker", type=float, help=argparse.SUPPRESS)
    parser.add_argument("--output", type=Path, help=argparse.SUPPRESS)
    parser.add_argument("--snapshot", type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args()
    configured = sources(args.sources)
    if args.worker is not None:
        _, r4 = runtime(configured)
        out, encode = request_worker(configured, json.load(sys.stdin), args.worker, args.snapshot)
        r4.packed(args.output, out, encode)
        return
    catalog = registered(configured)
    try:
        cases = [catalog[name] for name in args.case] if args.case else [json.loads(args.config.read_bytes())]
        if args.warmup:
            if args.supervised:
                parser.error("Supervision is available for a fresh single-case process")
            result = solve_many(cases, warmup=catalog[args.warmup], budget_s=args.budget, source_paths=paths(configured))
        else:
            if len(cases) != 1:
                parser.error("Multiple cases require --warmup")
            result = solve(cases[0], budget_s=args.budget, supervised=args.supervised, source_paths=paths(configured))
        if args.case:
            for requested, row in zip(args.case, result if isinstance(result, list) else [result]):
                row["tag"] = requested
    except (ValueError, KeyError) as error:
        parser.error(str(error))
    encoded = json.dumps(result, ensure_ascii=False, allow_nan=False, indent=2) + "\n"
    if args.out:
        args.out.write_text(encoded, encoding="utf-8", newline="\n")
    else:
        print(encoded, end="")


if __name__ == "__main__":
    main()
