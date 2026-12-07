"""Independent frozen, soft-limited, and supervised deadline trials."""

import argparse
import gzip
import json
from pathlib import Path
import subprocess
import sys
from time import perf_counter, sleep
from unittest.mock import patch
from uuid import uuid4

from diagnose import modules


HERE = Path(__file__).resolve().parent
ARMS = ("frozen", "complete", "native_mix", "wide_mix", "native_old", "native_price", "native_exact")
DEV = ("loose", "D2_25", "PHHI@49.6", "ratio_8", "ratio6_new", "four_mix_8")
HOLDOUT = ("D1_30", "same_flow_23", "two_5_reverse", "four_5_reverse")
CONTROL = ("PHHI@49.55", "tight", "PHHW@72")
GROUPS = (("loose", "four_mix_8", "same_flow_23", "four_5_reverse", "tight"),
          ("D2_25", "PHHI@49.6", "ratio_8", "ratio6_new", "D1_30", "two_5_reverse", "PHHI@49.55", "PHHW@72"))
COLD = ("loose", "D2_25", "PHHI@49.6", "same_flow_23")
# This is a supervisor dispatch margin, not an optimizer tuning threshold.
DISPATCH_MARGIN = .015


class SoftBoundary(Exception):
    pass


def snapshot(path, value, serial):
    temp = path.with_suffix(".tmp")
    temp.write_bytes(json.dumps(value, default=serial, allow_nan=False, separators=(",", ":")).encode())
    try:
        temp.replace(path)
    except PermissionError:
        # An NTFS reader can briefly hold the previous complete snapshot open.
        pass


def worker(args, request, launch):
    r3, rnd, study = modules(args)
    import formal
    import progressive
    import quality

    x = formal.x
    arm = request["arm"]
    observations = quality.ObservedCost()
    baseline = study.baseline
    trace_base = study.Trace
    upcoming = iter(request["cases"])
    process_trace = 0
    debug = args.snapshot

    class Trace(trace_base):
        def __init__(self, start):
            nonlocal process_trace
            super().__init__(start)
            if process_trace:
                self.registration = next(upcoming)
                self.budget = self.registration.get("budget", request["budget"])
                if request["mode"] != "cold" and process_trace == 1:
                    self.budget = None
            else:
                self.registration, self.budget = None, None
            process_trace += 1
            self.stop = float("inf") if self.budget is None else start+self.budget
            self.state = None
            self.interruptible = False

        def guard(self):
            if self.interruptible and perf_counter() >= self.stop:
                raise SoftBoundary

        def timed(self, name, function):
            timed = super().timed(name, function)
            def guarded(*a, **kw):
                self.guard()
                return timed(*a, **kw)
            return guarded

        def checkpoint(self):
            if debug is None or self.state is None:
                return
            key = self.best[1] if self.best else None
            cert = next((e for e in reversed(self.events) if e["key"] == key), None)
            result = {k: v for k, v in self.state.items() if k != "jobs"}
            result.update(status="invalid_history" if not result["history"]["safe"] else
                          ("safe" if key else "no_safe_schedule_found"), winner=key, certificate=cert,
                          diagnosis={}, search=None)
            row = dict(tag=self.registration["tag"], case=self.state["case"], result=result,
                       elapsed_s=self.now(), arm=arm, mode="cold", budget_s=self.budget,
                       repeat=request["repeat"], sequence=0, warm=False, search_stats=self.stats,
                       calls=self.counts, stage_exclusive_s=self.seconds, first_specialization_s=self.jit,
                       events=self.events, evidence=self.plans)
            snapshot(debug, row, x.cm.serial)

        def mark(self, key, phase, origin, cert, plan):
            self.guard()
            before = self.best
            super().mark(key, phase, origin, cert, plan)
            if self.best != before:
                self.checkpoint()

    def saved_setup(trace, fn):
        def remember(case):
            plant, entry, initial, history, jobs, horizon = state = fn(case)
            if history["entry_peak"] > case["limit_C"] + 1e-8:
                history = dict(history, safe=False)
            trace.state = dict(case=case, jobs=jobs, jobs_hash=x.schedule_hash(jobs), H_ticks=horizon,
                               history=history, entry=entry, initial_rise_K=initial)
            trace.checkpoint()
            return state
        return remember

    def budgeted_baseline(formal, monitor, reuse):
        core = baseline(formal, monitor, reuse)

        def bounded(case, *a, **kw):
            trace = monitor.trace
            if trace.budget is None:
                return core(case, *a, **kw)
            trace.interruptible = True
            try:
                with patch.object(formal, "setup", saved_setup(trace, formal.setup)):
                    # Set the guard after the registered entry setup if it has not run yet.
                    trace.interruptible = False
                    original_setup = formal.setup
                    def setup_and_arm(c):
                        result = original_setup(c)
                        trace.interruptible = True
                        return result
                    with patch.object(formal, "setup", setup_and_arm):
                        return core(case, *a, **kw)
            except SoftBoundary:
                best = trace.best[1] if trace.best else None
                certs = {e["key"]: e for e in trace.events}
                trace.stats["stop_reason"] = "frozen_budget_boundary"
                trace.stats["tuning"] = trace.counts.get("retime", 0)
                return dict(trace.state, plans=trace.plans, certificates=certs,
                            methods={"Proposed": dict(winner=best, timeout=True, certs=len(certs))})
            finally:
                trace.interruptible = False
        return bounded

    def substitute(case, formal, four, trace, _arm, stop, _start, warm):
        with patch.object(formal, "setup", saved_setup(trace, formal.setup)):
            return quality.solve(case, formal, four, trace, arm, stop, warm, observations)

    with patch.object(study, "Trace", Trace), patch.object(study, "baseline", budgeted_baseline):
        if arm == "frozen":
            out = rnd.worker(args.root, args.round1, request, launch)
        elif arm == "complete":
            out, _ = r3.trial(args, rnd, request, launch)
        else:
            with patch.object(progressive, "solve_case", substitute):
                out = rnd.worker(args.root, args.round1, dict(request, arm="combined"), launch)
    for row, entry in zip(out["runs"], request["cases"]):
        if not row.get("warmup"):
            row["arm"] = arm
            row["repeat"] = entry.get("trial_repeat", request["repeat"])
    return out, x.cm.serial


def packed(path, value, serial=None):
    raw = json.dumps(value, default=serial, allow_nan=False, separators=(",", ":")).encode()
    temp = path.with_suffix(".tmp")
    temp.write_bytes(gzip.compress(raw, mtime=0))
    temp.replace(path)


def read_packed(path):
    return json.loads(gzip.decompress(path.read_bytes()))


def hard_result(child, final, latest, launch, request):
    """Return the latest available complete snapshot before the dispatch boundary."""
    budget = request["budget"]
    boundary = launch + budget - DISPATCH_MARGIN
    selected, revision = None, None
    while perf_counter() < boundary:
        status = child.poll()
        if status == 0 and final.exists():
            finished = read_packed(final)
            if perf_counter() < boundary:
                return finished, "completed", perf_counter()-launch
            break
        if status not in (None, 0):
            raise RuntimeError(f"Worker exited early with status {child.returncode}")
        try:
            if latest.exists():
                version = latest.stat().st_mtime_ns
                if version != revision:
                    current = json.loads(latest.read_bytes())
                    if perf_counter() < boundary:
                        selected, revision = current, version
        except (FileNotFoundError, PermissionError):
            pass
        sleep(max(0., min(.005, boundary-perf_counter())))
    elapsed = perf_counter()-launch
    if selected is None:
        entry = request["cases"][0]
        selected = dict(tag=entry["tag"], case=entry["case"], result={"status": "no_safe_schedule_found"},
                        arm=request["arm"], mode="cold", budget_s=budget, repeat=request["repeat"], sequence=0,
                        warm=False, search_stats={}, calls={}, stage_exclusive_s={}, first_specialization_s={},
                        events=[], evidence={})
    selected["elapsed_s"] = elapsed
    return dict(runs=[selected], libraries={}), "snapshot", elapsed


def supervised(command, request, target, launch):
    nonce = uuid4().hex[:10]
    latest, final, log = (target.with_name(target.stem + nonce + suffix)
                          for suffix in (".checkpoint.json", ".child.gz", ".log"))
    with log.open("w", encoding="utf-8") as errors:
        child = subprocess.Popen([*command, "--snapshot", str(latest), "--output", str(final)],
                                 stdin=subprocess.PIPE, stdout=errors, stderr=errors, text=True, encoding="utf-8")
        try:
            child.stdin.write(json.dumps(request))
            child.stdin.close()
            result, reason, elapsed = hard_result(child, final, latest, launch, request)
        finally:
            if child.poll() is None:
                child.kill()
            child.wait(timeout=10)
    for row in result["runs"]:
        row["worker_elapsed_s"] = row["elapsed_s"] if reason == "completed" else None
        row["elapsed_s"] = elapsed
        row["supervisor_reason"] = reason
        row["cleanup_s"] = perf_counter()-launch-elapsed
    packed(target, result)
    print(target.name, reason, round(elapsed, 3), flush=True)


def batches(args, study):
    registrations = study.rows(args.root)

    def entry(tag, budget=None):
        return dict(tag=tag, case=study.case_input(registrations[tag]), budget=budget)

    budgets = args.budgets or [None]
    if args.fixed:
        budgets = [None, *budgets]
    if args.kind == "flow":
        for group, names in enumerate(GROUPS, 1):
            tags = [t for t in names if not args.cases or t in args.cases]
            if not tags:
                continue
            for arm in args.arms if group % 2 else args.arms[::-1]:
                sequence = [entry(tags[0])]
                for rep in range(1, args.repeat+1):
                    for limit in budgets if rep % 2 else budgets[::-1]:
                        sequence.extend(dict(entry(tag, limit), trial_repeat=rep)
                                        for tag in (tags if rep % 2 else tags[::-1]))
                yield f"group{group}__{arm}", dict(arm=arm, mode="flow", repeat=1, budget=None, cases=sequence)
        return
    cases = args.cases or COLD
    for rep in range(1, args.repeat+1):
        for index, tag in enumerate(cases if rep % 2 else cases[::-1]):
            for arm in args.arms if (index+rep) % 2 else args.arms[::-1]:
                for limit in budgets:
                    label = "search" if limit is None else f"{limit:g}s"
                    yield f"{tag}__{arm}__{label}__{rep}", dict(arm=arm, mode="cold", repeat=rep, budget=limit,
                                                              cases=[entry(tag, limit)])


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    for path in ("root", "round1", "round2", "round3"):
        ap.add_argument(path, type=lambda item: Path(item).resolve())
    ap.add_argument("--output", type=Path, required=True)
    ap.add_argument("--kind", choices=("flow", "cold", "hard"), default="flow")
    ap.add_argument("--arms", nargs="+", choices=ARMS, default=ARMS[:4])
    ap.add_argument("--cases", nargs="+", choices=DEV+HOLDOUT+CONTROL)
    ap.add_argument("--budgets", type=float, nargs="+")
    ap.add_argument("--fixed", action="store_true")
    ap.add_argument("--repeat", type=int, default=2)
    ap.add_argument("--worker", type=float)
    ap.add_argument("--snapshot", type=Path)
    args = ap.parse_args()
    if args.worker is not None:
        request = json.load(sys.stdin)
        result, encode = worker(args, request, args.worker)
        packed(args.output, result, encode)
        print(args.output.name, [(r["tag"], round(r["elapsed_s"], 2), r["result"]["status"]) for r in result["runs"]], flush=True)
        return
    if args.repeat < 1 or any(not 0 < budget < float("inf") for budget in args.budgets or ()):
        ap.error("Budgets and repeat counts must be positive and finite")
    if args.kind == "hard" and (not args.budgets or args.fixed):
        ap.error("Hard supervision requires a positive wall budget")
    _, _, study = modules(args)
    study.check_inputs(args.root)
    args.output.mkdir(parents=True, exist_ok=True)
    for name, request in batches(args, study):
        target = args.output / (name + ".json.gz")
        if target.exists():
            continue
        launch = perf_counter()
        command = [sys.executable, "-B", "-X", "utf8", __file__, *map(str, (args.root, args.round1, args.round2, args.round3)),
                   "--worker", str(launch)]
        if args.kind == "hard":
            supervised(command, request, target, launch)
        else:
            subprocess.run([*command, "--output", str(target)], input=json.dumps(request), encoding="utf-8",
                           check=True, timeout=480)


if __name__ == "__main__":
    main()
