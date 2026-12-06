"""Serial cold, warm, and continuous-flow experiments for the Chapter 4 prototypes."""

import argparse
from contextlib import closing
import gzip
import json
import os
from pathlib import Path
import subprocess
import sys
from time import perf_counter


HERE = Path(__file__).resolve().parent
ROUND1 = ("frozen", "reuse", "cheap", "late", "early")
ROUND2 = ("restart", "progressive", "adaptive", "hot", "combined", "approx")
CASES = ("loose", "PHHI@49.6", "PHHI@49.55", "ratio_8", "four_mix_8", "tight")


def load(root, round1):
    sys.path[:0] = [str(round1), str(root / "formal_energy"), str(root / "four_task_tight"), str(root)]
    import study
    return study


def exact_dp(study, retime):
    """Crop states outside both device-order envelopes, preserving old tie order."""
    original = retime.retime_dp
    source = Path(retime.__file__).read_text(encoding="utf-8")
    source = source[source.index("@njit"):source.index("\ndef retime(")]
    source = study.replace_once(source, "n=len(kinds);nf=hi-lo;B=351", "n=len(kinds);nf=hi-lo")
    source = study.replace_once(source, "    for i in range(n):\n        starts[i]", "    minimum=np.empty(n,np.int64); ends=np.empty(n,np.int64)\n    for i in range(n):\n        starts[i]")
    source = study.replace_once(source, "        assert 0<widths[i]<=B", """        assert 0<widths[i]<=351
        minimum[i]=starts[i]-ready[i]
        ends[i]=starts[i]+widths[i]-1
    for i in range(1,n):
        starts[i]=max(starts[i],starts[i-1]+minimum[i])
    for i in range(n-2,-1,-1):
        ends[i]=min(ends[i],ends[i+1]-minimum[i+1])
    for i in range(n):
        widths[i]=ends[i]-starts[i]+1
        assert widths[i]>0
    B=np.max(widths)""")
    namespace = {}
    exec(compile(source, retime.__file__, "exec"), retime.__dict__, namespace)
    return original, namespace["retime_dp"]


class Meter:
    """Route the first-round timing wrappers to a fresh trace per solve."""
    def __init__(self, trace):
        self.trace = trace

    def timed(self, name, function):
        active = None
        measured = None
        def call(*args, **kwargs):
            nonlocal active, measured
            if active is not self.trace:
                active = self.trace
                measured = active.timed(name, function)
            return measured(*args, **kwargs)
        return call

    def mark(self, *args):
        self.trace.mark(*args)

    @property
    def counts(self):
        return self.trace.counts


def worker(root, round1, request, launch):
    study = load(root, round1)
    arrival = perf_counter()
    from final_algorithm import algorithm
    import formal
    import benchmark
    import common
    import four
    import evaluate
    import multirank
    import numba
    import numpy as np
    import retime
    import run_adapt
    import scipy
    from compact import search
    import progressive
    import prototype

    arm = request["arm"]
    mode = request["mode"]
    x = formal.x
    restore = [(formal, "setup"), (formal, "relax"), (formal, "menu"), (x, "assignment"),
               (x, "release_index"), (x, "dispatch"), (evaluate, "average")]
    if len(request["cases"][0]["case"]["counts"][0]) == 4:
        # The four-class setup temporarily installs 4-row arrays. The next
        # registered entry-history setup expects the original 2-row bindings.
        restore.extend((module, name) for module in (x.px, common, benchmark, run_adapt, retime)
                       for name in ("dur", "act", "bs", "inc") if hasattr(module, name))
    if arm in ("combined", "approx", "dp_audit"):
        original_dp, fast_dp = exact_dp(study, retime)
        retime.retime_dp = fast_dp
        if arm == "dp_audit":
            def check_dp(*args):
                before = perf_counter()
                original, cost = original_dp(*args)
                meter.trace.seconds["dp_original_audit"] += perf_counter() - before
                before = perf_counter()
                faster, fast_cost = fast_dp(*args)
                meter.trace.seconds["dp_reduced_audit"] += perf_counter() - before
                assert np.array_equal(faster, original) and fast_cost == cost
                kinds, ready, dead, _, horizon, lo, hi, _, _ = args
                dz = x.px.dur[kinds, lo:hi].min(axis=1)
                lower = ready + dz
                upper = np.minimum(dead - 2, horizon - 2)
                meter.counts["dp_states_original"] += int((hi-lo) * np.sum(upper-lower+1))
                for index in range(1, len(kinds)):
                    lower[index] = max(lower[index], lower[index-1] + dz[index])
                for index in range(len(kinds)-2, -1, -1):
                    upper[index] = min(upper[index], upper[index+1] - dz[index+1])
                meter.counts["dp_states_reduced"] += int((hi-lo) * np.sum(upper-lower+1))
                return faster, fast_cost
            retime.retime_dp = check_dp
    meter = Meter(study.Trace(launch))
    study.install(formal, four, meter, arm == "reuse")
    multirank.rank_scenes = meter.timed("rank_scenes", multirank.rank_scenes)
    screen = search.FrozenRecipeRepresentatives.screen
    search.FrozenRecipeRepresentatives.screen = staticmethod(meter.timed("frozen_screen", screen))
    original = formal.solve_case
    base = study.baseline(formal, meter, arm == "reuse") if arm in ("frozen", "reuse") else None
    ready = perf_counter()
    runs = []
    for index, entry in enumerate(request["cases"]):
        case = entry["case"]
        budget = entry.get("budget", request["budget"])
        warm = mode != "cold" and index > 0
        start = perf_counter() if warm else launch
        stop = start + budget if budget is not None and (warm or mode == "cold") else float("inf")
        trace = meter.trace = study.Trace(start)
        trace.stats.update(import_s=ready-arrival if not warm else 0., worker_ready_s=ready-launch)
        originals = [(obj, name, getattr(obj, name)) for obj, name in restore]

        def choose(c, *args, **kwargs):
            raw_evaluate = x.cm.evaluate
            x.cm.evaluate = trace.timed("evaluate", raw_evaluate)
            try:
                if base is not None:
                    return base(c, *args, **kwargs)
                if arm in ROUND1:
                    return prototype.solve_case(c, formal, four, search, trace, arm, stop)
                implementation = "combined" if arm == "dp_audit" else arm
                return progressive.solve_case(c, formal, four, trace, implementation, stop, start, warm)
            finally:
                x.cm.evaluate = raw_evaluate

        formal.solve_case = choose
        try:
            with closing(algorithm.records([case])) as batch:
                delivered = algorithm.delivery(next(batch))
        finally:
            formal.solve_case = original
            for obj, name, value in originals:
                setattr(obj, name, value)
        elapsed = trace.now()
        if delivered["winner"]:
            assert trace.best == (delivered["certificate"]["J"], delivered["winner"])
        else:
            assert trace.best is None
        result = {k: v for k, v in delivered.items() if k not in ("jobs", "plan")}
        record = dict(tag=entry["tag"], case=case, result=result, elapsed_s=elapsed,
                      arm=arm, mode=mode, budget_s=budget, repeat=request["repeat"], sequence=index,
                      warm=warm, search_stats=trace.stats, calls=trace.counts,
                      stage_exclusive_s=trace.seconds, first_specialization_s=trace.jit,
                      events=trace.events, evidence=trace.plans)
        if mode == "cold" or index > 0:
            runs.append(record)
        else:
            runs.append(dict(tag=entry["tag"], warmup=True, elapsed_s=elapsed, result=result))
    return dict(runs=runs, libraries=dict(python=sys.version.split()[0], numpy=np.__version__,
                                        scipy=scipy.__version__, numba=numba.__version__))


def batches(args, study):
    rows = study.rows(args.root)
    entries = {tag: dict(tag=tag, case=study.case_input(row)) for tag, row in rows.items()}
    for repeat in range(1, args.repeat + 1):
        cases = args.cases if repeat % 2 else args.cases[::-1]
        for index, tag in enumerate(cases):
            if args.mode == "flow":
                break
            arms = args.arms if (index + repeat) % 2 else args.arms[::-1]
            for arm in arms:
                for budget in args.budgets:
                    if args.mode == "cold":
                        sequences = [[entries[tag]]]
                    else:
                        sequences = [[entries[tag]] * (args.warm_count + 1)]
                    for seq in sequences:
                        yield tag, dict(arm=arm, cases=seq, repeat=repeat, mode=args.mode, budget=budget)
        if args.mode == "flow":
            for index, sequence in enumerate(args.sequence):
                tags = sequence.split(",")
                measured = tags if repeat % 2 else tags[::-1]
                seq = [entries[tags[0]], *(entries[tag] for tag in measured)]
                profiles = {(len(e["case"]["counts"][0]), e["case"]["plant"], e["case"]["profile"]) for e in seq}
                if len(profiles) != 1:
                    raise ValueError(f"A continuous stream batch must share the electrical profile: {tags}")
                for arm in (args.arms if (index + repeat) % 2 else args.arms[::-1]):
                    if args.mix_budgets:
                        budgets = args.budgets if repeat % 2 else args.budgets[::-1]
                        opts = [None, *budgets] if args.include_fixed else budgets
                        mixed = [seq[0], *(dict(entry, budget=b) for b in opts for entry in seq[1:])]
                        yield f"group{index + 1}_mixed", dict(arm=arm, cases=mixed, repeat=repeat,
                                                               mode=args.mode, budget=None)
                        continue
                    for budget in args.budgets:
                        yield f"group{index + 1}", dict(arm=arm, cases=seq, repeat=repeat, mode=args.mode, budget=budget)


def run_batch(args):
    study = load(args.root, args.round1)
    study.check_inputs(args.root)
    args.output.mkdir(parents=True, exist_ok=True)
    for tag, request in batches(args, study):
        label = "search" if request["budget"] is None else f'{request["budget"]:g}s'
        destination = args.output / f'{tag}__{request["arm"]}__{label}__{request["repeat"]}.json.gz'
        if destination.exists():
            continue
        cmd = [sys.executable, "-B", "-X", "utf8", __file__, str(args.root), str(args.round1),
               "--worker", str(perf_counter()), str(destination)]
        subprocess.run(cmd, input=json.dumps(request), encoding="utf-8", check=True, timeout=240)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=lambda p: Path(p).resolve())
    parser.add_argument("round1", type=lambda p: Path(p).resolve())
    parser.add_argument("--mode", choices=("cold", "warm", "flow"), default="warm")
    parser.add_argument("--arms", choices=ROUND1 + ROUND2 + ("dp_audit",), nargs="+", default=["combined"])
    parser.add_argument("--cases", nargs="+", default=CASES)
    parser.add_argument("--sequence", nargs="+")
    parser.add_argument("--mix-budgets", action="store_true")
    parser.add_argument("--include-fixed", action="store_true")
    parser.add_argument("--budgets", nargs="+", type=float, default=[None])
    parser.add_argument("--repeat", type=int, default=1)
    parser.add_argument("--warm-count", type=int, default=2)
    parser.add_argument("--output", type=Path, default=HERE / "raw")
    parser.add_argument("--worker", nargs=2, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.worker:
        launch, destination = args.worker
        request = json.load(sys.stdin)
        result = worker(args.root, args.round1, request, float(launch))
        from common import serial
        output = Path(destination)
        temp = output.with_suffix(".tmp")
        temp.write_bytes(gzip.compress(json.dumps(result, default=serial, allow_nan=False,
                                                  separators=(",", ":")).encode(), mtime=0))
        os.replace(temp, output)
        print(output.name, [(r["tag"], round(r["elapsed_s"], 2), r["result"]["status"]) for r in result["runs"]], flush=True)
    else:
        if args.mode == "flow" and not args.sequence:
            parser.error("--mode flow requires --sequence")
        if args.repeat < 1 or args.warm_count < 1 or any(b is not None and b <= 0 for b in args.budgets):
            parser.error("Repeat counts and budgets must be positive")
        run_batch(args)


if __name__ == "__main__":
    main()
