"""Measure frozen X1 and research variants in fresh, serial processes."""
import argparse
from collections import defaultdict
import csv
from functools import wraps
import gzip
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
from time import perf_counter

HERE = Path(__file__).resolve().parent
CASES = ("PLLI", "D1_25", "PHHI", "heavy_3", "heavy_8", "ratio_8",
         "balanced_idle", "loose", "four_mix_3", "four_mix_8",
         "PHHI@49.6", "PHHI@49.55", "T1_4", "tight")
DIAGNOSTIC_CASES = ("balanced_hot", "four_Proposed", "size2_None_35_80_Proposed_1",
                    "size8_None_35_80_Proposed_1")
ARMS = ("frozen", "reuse", "cheap", "late", "early")
BUDGETS = (2, 5, 8, 10, 12, 15, 20, 40)
TRACE = None


def rows(root):
    with (root / "freeze/conditions.csv").open(encoding="utf-8", newline="") as stream:
        return {row["tag"]: row for row in csv.DictReader(stream)}


def case_input(row):
    return dict(id=row["case"], counts=json.loads(row["counts"]), plant=row["plant"],
                profile=row["profile"], deadline_ms=int(row["deadline_ms"]),
                tail_ms=int(row["tail_ms"]), scene_s=int(row["scene_s"]),
                history_period=int(row["history_period"]) if row["history_period"] else None,
                entry_clock=row["entry_clock"], ambient_C=int(float(row["ambient_C"])),
                limit_C=float(row["limit_C"]))


def check_inputs(root):
    files = json.loads((HERE / "frozen_inputs.json").read_text(encoding="utf-8"))["files"]
    for path, expected in files.items():
        raw = (root / path).read_bytes()
        actual = hashlib.sha1(f"blob {len(raw)}\0".encode() + raw).hexdigest()
        if actual != expected:
            raise ValueError(f"Frozen blob mismatch for {path}: {actual} != {expected}")


class Trace:
    def __init__(self, start):
        self.start = start
        self.events = []
        self.plans = {}
        self.best = None
        self.stack = []
        self.seconds = defaultdict(float)
        self.counts = defaultdict(int)
        self.jit = defaultdict(float)
        self.stats = {}

    def now(self):
        return perf_counter() - self.start

    def mark(self, key, phase, origin, cert, plan):
        sec = self.now()
        self.events.append(dict(t=sec, key=key, phase=phase, origin=origin, **cert))
        if cert["safe"] and (self.best is None or (cert["J"], key) < self.best):
            self.best = cert["J"], key
            self.plans[key] = plan

    def timed(self, name, function):
        @wraps(function)
        def instrument(*args, **kwargs):
            before = len(getattr(function, "signatures", ()))
            self.stack.append(0.)
            start = perf_counter()
            try:
                return function(*args, **kwargs)
            finally:
                elapsed = perf_counter() - start
                children = self.stack.pop()
                self.seconds[name] += elapsed - children
                self.counts[name] += 1
                if len(getattr(function, "signatures", ())) > before:
                    self.jit[name] += elapsed - children
                if self.stack:
                    self.stack[-1] += elapsed
        return instrument


def replace_once(source, old, new):
    if source.count(old) != 1:
        raise ValueError(f"Unexpected frozen source site {old!r}")
    return source.replace(old, new)


def baseline(formal, trace, reuse):
    original = formal.solve_case
    source = Path(formal.__file__).read_text(encoding="utf-8")
    source = source[source.index("def solve_case("):source.index("\ndef relax(")]
    for line in ('stages.append(dict(id=key,stage=stage,origin=origin))',
                 'if key not in seen:\n                    seen[key]=memo[key];stages.append(dict(id=key,stage="construct",origin=q))'):
        if line.startswith("if"):
            new = line + '\n                    _mark(key,"construct",q,memo[key],rec["plans"][key])'
        else:
            new = line + '\n                _mark(key,stage,origin,memo[key],rec["plans"][key])'
        source = replace_once(source, line, new)
    if reuse:
        source = replace_once(source, "    memo={}", "    memo={}\n    evaluated={}")
        source = replace_once(source, '            v,tr=x.cm.evaluate(case["plant"],L,ini)',
                            '            v,tr=x.cm.evaluate(case["plant"],L,ini)\n            evaluated[hsh]=(L,tr)')
        source = replace_once(source, 'p=rec["plans"][key];L=x.cm.ledger(j,p,H,entry)',
                              'p=rec["plans"][key];L,trace=evaluated[key]')
        source = replace_once(source, 'v,trace=x.cm.evaluate(case["plant"],L,ini)\n                            assert abs(v["J"]-seen[key]["J"])<1e-7',
                              '_reuse_trace()')
    def count_trace():
        trace.counts["certificate_trace_reused"] += 1
    formal.__dict__.update(_mark=trace.mark, _reuse_trace=count_trace)
    space = {}
    exec(compile(source, original.__code__.co_filename, "exec"), formal.__dict__, space)
    return space["solve_case"]


def install(formal, four, trace, reuse):
    import retime
    from mapspace.search import MapSearch
    from mapping_diversity import policy
    x = formal.x
    cm = x.cm

    if reuse:
        source = Path(formal.rank_pairs.__code__.co_filename).read_text(encoding="utf-8")
        source = source[source.index("def rank_pairs("):source.index("\ndef one(")]
        source = replace_once(source, "    pieces=[]", "    pieces=[]; cache={}")
        source = replace_once(source, "            p,b=average(q)",
                              "            if q in cache:\n                rows.append(cache[q]); continue\n            p,b=average(q)")
        source = replace_once(source, "            rows.append((M,(p.sum()+.3)*seconds,physical))",
                              "            cache[q]=(M,(p.sum()+.3)*seconds,physical)\n            rows.append(cache[q])")
        patched = {}
        exec(compile(source, formal.rank_pairs.__code__.co_filename, "exec"),
             formal.rank_pairs.__globals__, patched)
        formal.rank_pairs = patched["rank_pairs"]

        source = Path(retime.__file__).read_text(encoding="utf-8")
        source = source[source.index("@njit"):source.index("\ndef retime(")]
        source = replace_once(source, "n=len(kinds);nf=hi-lo;B=351", "n=len(kinds);nf=hi-lo")
        source = replace_once(source, "assert 0<widths[i]<=B", "assert 0<widths[i]<=351\n    B=np.max(widths)")
        exec(compile(source, retime.__file__, "exec"), retime.__dict__)

    for module, attrs in (
        (cm, {"replay": "replay", "validate": "validate", "ledger": "ledger", "kernel": "thermal_kernel"}),
        (x, {"quotas": "quota", "ref_fast": "reference_energy", "retime": "retime"}),
        (four, {"frontier": "quota", "bounded_frontier": "quota_kernel"}),
        (retime, {"retime_dp": "dp"}),
        (MapSearch, {"map_candidates": "direct_candidates"}),
        (policy, {"screen": "screen", "potential": "nomination"}),
        (formal, {"rank_pairs": "rank_pairs"}),
    ):
        for attr, name in attrs.items():
            setattr(module, attr, trace.timed(name, getattr(module, attr)))

    # Applied only while building a one-second menu. Preserve recipe multiplicity.
    for module in (formal, four):
        menu = getattr(module, "menu")
        @wraps(menu)
        def measured_menu(*args, _menu=menu, **kwargs):
            replay = cm.replay
            ref_fast = x.ref_fast
            if not reuse:
                return _menu(*args, **kwargs)
            replays, scores = {}, {}
            def replay_once(j, modes, horizon, entry):
                key = modes.tobytes()
                if key in replays:
                    trace.counts["menu_replay_reused"] += 1
                    return replays[key]
                value = replay(j, modes, horizon, entry)
                replays[key] = value
                return value
            def score_once(j, plan, horizon, entry):
                key = id(plan)
                if key in scores:
                    trace.counts["menu_score_reused"] += 1
                    return scores[key]
                value = ref_fast(j, plan, horizon, entry)
                scores[key] = value
                return value
            cm.replay, x.ref_fast = replay_once, score_once
            try:
                return _menu(*args, **kwargs)
            finally:
                cm.replay, x.ref_fast = replay, ref_fast
        module.menu = trace.timed("menu", measured_menu)



def worker(root, arm, launch, destination, budget=None):
    case = json.load(sys.stdin)
    trace = Trace(launch)
    trace.stats["python_entry_s"] = trace.now()
    sys.path.insert(0, str(root))
    for sub in ("formal_energy", "four_task_tight"):
        sys.path.insert(0, str(root / sub))
    from final_algorithm import algorithm
    import formal
    import four
    import multirank
    from compact import search
    from mapping_diversity import policy
    import numpy
    import scipy
    import numba
    trace.stats["import_s"] = trace.now() - trace.stats["python_entry_s"]
    install(formal, four, trace, arm == "reuse")
    multirank.rank_scenes = trace.timed("rank_scenes", multirank.rank_scenes)
    prior_screen = search.FrozenRecipeRepresentatives.screen
    search.FrozenRecipeRepresentatives.screen = staticmethod(trace.timed("frozen_screen", prior_screen))
    method = baseline(formal, trace, arm == "reuse") if arm in ("frozen", "reuse") else None
    if method is None:
        from prototype import solve_case
        def method(c, *args, **kwargs):
            return solve_case(c, formal, four, search, trace, arm,
                              launch + (max(BUDGETS) if budget is None else budget))

    def solve(c, *args, **kwargs):
        x = formal.x
        evaluate = x.cm.evaluate
        setup = formal.setup
        lower = formal.relax
        x.cm.evaluate = trace.timed("evaluate", evaluate)
        formal.setup = trace.timed("setup", setup)
        formal.relax = trace.timed("lower", lower)
        trace.stats["solve_start_s"] = trace.now()
        try:
            return method(c, *args, **kwargs)
        finally:
            x.cm.evaluate, formal.setup, formal.relax = evaluate, setup, lower

    formal.solve_case = solve
    trace.stats["ready_s"] = trace.now()
    result = algorithm.solve_one(case)
    elapsed = trace.now()
    clock_safe = [e for e in trace.events if e["safe"]]
    candidate = result.get("plan")
    if candidate is not None:
        official = result["winner"]
        assert trace.best == (result["certificate"]["J"], official)
        assert formal.x.schedule_hash(candidate) == official
    else:
        assert not clock_safe
    relevant_modules = sorted({str(Path(f).resolve().relative_to(root)).replace("\\", "/")
                               for module in tuple(sys.modules.values())
                               if (f := getattr(module, "__file__", None)) and Path(f).is_relative_to(root)})
    record = dict(arm=arm, case=case, elapsed_s=elapsed, stage_exclusive_s=trace.seconds,
                  first_specialization_s=trace.jit, calls=trace.counts, meta=trace.stats,
                  libraries=dict(python=sys.version.split()[0], numpy=numpy.__version__,
                                 scipy=scipy.__version__, numba=numba.__version__),
                  source_modules=relevant_modules, events=trace.events, evidence=trace.plans,
                  result={key: value for key, value in result.items() if key not in ("plan", "jobs")})
    destination.write_bytes(gzip.compress(json.dumps(record, default=formal.x.cm.serial, allow_nan=False,
                                                      separators=(",", ":")).encode(), mtime=0))
    print(arm, case["id"], result["status"], round(elapsed, 2), len(trace.events), flush=True)


def batch(args):
    check_inputs(args.root)
    conditions = rows(args.root)
    args.output.mkdir(parents=True, exist_ok=True)
    for repeat in range(1, args.repeat + 1):
        ordered_cases = args.cases if repeat % 2 else list(reversed(args.cases))
        for index, tag in enumerate(ordered_cases):
            arms = args.arm if (index + repeat) % 2 else list(reversed(args.arm))
            for arm in arms:
                dest = args.output / f"{tag}__{arm}__{repeat}.json.gz"
                if dest.exists():
                    continue
                command = [sys.executable, "-B", "-X", "utf8", __file__, str(args.root),
                           "--worker", arm, str(perf_counter()), str(dest)]
                payload = json.dumps(case_input(conditions[tag]))
                subprocess.run(command, input=payload, encoding="utf-8", check=True, timeout=140)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=lambda value: Path(value).resolve())
    p.add_argument("--arm", choices=ARMS, nargs="+", default=list(ARMS))
    p.add_argument("--cases", choices=CASES + DIAGNOSTIC_CASES, nargs="+", default=list(CASES))
    p.add_argument("--repeat", type=int, default=1)
    p.add_argument("--output", type=Path, default=HERE / "runs")
    p.add_argument("--worker-budget", type=float, help=argparse.SUPPRESS)
    p.add_argument("--worker", nargs=3, metavar=("ARM", "LAUNCH", "FILE"))
    args = p.parse_args()
    if args.worker:
        arm, launch, destination = args.worker
        worker(args.root, arm, float(launch), Path(destination), args.worker_budget)
    else:
        batch(args)


if __name__ == "__main__":
    main()

