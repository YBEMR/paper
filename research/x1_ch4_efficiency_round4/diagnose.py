"""Trace the third-round candidate funnel, with offline full-flow retiming."""

import argparse
import gzip
import json
from pathlib import Path
import subprocess
import sys
from time import perf_counter
from unittest.mock import patch


CASES = ("D2_25", "four_mix_8", "ratio_8", "ratio6_new")


def modules(args):
    sys.path.insert(0, str(args.round3))
    import run
    return (run, *run.base_modules(args))


def trace(args, request, start):
    r3, rnd, study = modules(args)
    import formal
    import solver

    pool, live = [], []
    original = solver.CandidateSearch.collect
    worker = rnd.worker

    def inventory(generator, *a, **kw):
        candidates = original(generator, *a, **kw)
        pool.extend(dict(key=p.key, mapping=p.mapping, forecast=p.forecast, native_order=i)
                    for i, p in enumerate(candidates, 1))
        return candidates

    def record(root, round1, payload, launch):
        if payload["arm"] == "complete":
            with patch.object(rnd, "worker", worker):
                out, _ = r3.trial(args, rnd, payload, launch)
        else:
            out = worker(root, round1, payload, launch)
        live.extend(out["runs"])
        return out

    with patch.object(solver.CandidateSearch, "collect", inventory), patch.object(rnd, "worker", record):
        out, encode = r3.audit(args, rnd, study, request, start)
    assert len(live) == 1
    row = live[0]
    out.update(pool=pool, timed_events=row["events"], timed_stats=row["search_stats"], live_result=row["result"])
    return out, encode


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    for name in ("root", "round1", "round2", "round3"):
        ap.add_argument(name, type=lambda item: Path(item).resolve())
    ap.add_argument("--cases", nargs="+", choices=CASES, default=CASES)
    ap.add_argument("--sources", nargs="+", choices=("frozen", "complete"), default=("frozen", "complete"))
    ap.add_argument("--output", type=Path, required=True)
    ap.add_argument("--worker", type=float)
    args = ap.parse_args()
    if args.worker is not None:
        out, encode = trace(args, json.load(sys.stdin), args.worker)
        raw = json.dumps(out, default=encode, allow_nan=False, separators=(",", ":")).encode()
        temporary = args.output.with_suffix(".tmp")
        temporary.write_bytes(gzip.compress(raw, mtime=0))
        temporary.replace(args.output)
        print(args.output.name, len(out["pool"]), len(out["cases"]), out["dp_calls"], flush=True)
        return
    _, _, study = modules(args)
    study.check_inputs(args.root)
    cases = study.rows(args.root)
    args.output.mkdir(parents=True, exist_ok=True)
    for tag in args.cases:
        for source in args.sources:
            target = args.output / f"{tag}__{source}.json.gz"
            if target.exists():
                continue
            cmd = [sys.executable, "-B", "-X", "utf8", __file__, *map(str, (args.root, args.round1, args.round2, args.round3)),
                   "--output", str(target), "--worker", str(perf_counter())]
            payload = dict(arm=source, mode="cold", repeat=1, budget=None, cases=[dict(tag=tag, case=study.case_input(cases[tag]))])
            subprocess.run(cmd, input=json.dumps(payload), encoding="utf-8", check=True, timeout=300)


if __name__ == "__main__":
    main()
