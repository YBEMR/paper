"""One-factor interventions installed in an isolated child of the frozen runner."""
import hashlib
import inspect
import json
import linecache
import os
from time import perf_counter

ARMS = ("Full", "No-Analytic-Quota", "No-Thermal-Risk", "Energy-Only-Beam",
        "No-Global-DVFS", "No-Thermal-DVFS", "Clustered-Assignment",
        "Single-Safe-Map", "Safe-Maps-Only")


def transform(fn, edits, **bindings):
    source = inspect.getsource(fn)
    for old, new in edits:
        assert source.count(old) == 1, (fn.__name__, old)
        source = source.replace(old, new)
    name = "<ablation-" + hashlib.sha256(source.encode()).hexdigest() + ">"
    linecache.cache[name] = (len(source), None, source.splitlines(True), name)
    ns = dict(fn.__globals__, **bindings)
    exec(compile(source, name, "exec"), ns)
    if bindings:
        return ns[fn.__name__]
    from types import FunctionType
    return FunctionType(ns[fn.__name__].__code__, fn.__globals__, fn.__name__, fn.__defaults__)


def log(dest, name, **fields):
    raw = json.dumps(dict(t=perf_counter()-float(os.environ["CELL_START"]), **fields),
                     separators=(",", ":"), default=lambda value: value.item())
    with (dest / (name+".jsonl")).open("a") as f:
        f.write(raw+"\n")


def expansion(tr, native, arm, mode="bare", record=None, live=None, dest=None):
    edits = []
    if arm == "No-Thermal-Risk":
        edits.append(("                risk = peak if final", "                load_risk = risk\n                risk = peak if final"))
        edits.append(("                drain =", "                if not final: risk = load_risk\n                drain ="))
    if dest is not None:
        edits.extend([
            ("        for (g, n), group in", "        group_start = clock()\n        for (g, n), group in"),
            ("            load = load_planes", "            action_start = len(log['actions'])\n            load = load_planes"),
            ("            for x, y in chosen:", "            eval_start = clock()\n            for x, y in chosen:"),
            ('            log["groups"].append', """            actions = log['actions'][action_start:]
            group_note(log.get('width'), j+1, parent['id'], g, n, len(original), actions,
                       eval_start-group_start, clock()-eval_start)
            group_start = clock()
            log["groups"].append""")])
    def group_note(width, window, parent, g, n, slots, actions, gen_s, eval_s):
        stats = dict(duplicate=0, timing=0, valid=0)
        for a in actions:
            stats[a[9]] += 1
        log(dest, "candidate_groups", width=width, window=window, parent=parent, g=g, n=n,
            slots=slots, **stats, generation_s=gen_s, evaluation_s=eval_s)
    wrapped = transform(native, edits, group_note=group_note) if edits else native
    return tr.make(wrapped, "B" if arm=="No-Analytic-Quota" else "A", mode, record, live)


def keep_states(diverse, ordered, width, energy_only=False):
    if energy_only:
        return ordered[:width]
    parents = diverse(ordered, False)
    if width > len(parents):
        picked = {s["id"] for s in parents}
        parents += [s for s in ordered if s["id"] not in picked][:width-len(parents)]
    return parents


def clustered(types, a, b, g, n, x, y):
    import numpy as np
    mapped = np.full(len(types), g, np.uint8)
    for typ, quota in ((0, x), (1, y)):
        mapped[np.flatnonzero(types == typ)[:quota]] = 10+n
    return mapped.tobytes()


def install(tr, arm, dest):
    assert arm in ARMS
    api = tr.m.RUN[0]
    frozen_make = tr.make
    from types import SimpleNamespace
    factory = SimpleNamespace(make=frozen_make)
    def make(native, selector, mode, record, live):
        assert selector == "A" and mode == "light"
        return expansion(factory, native, arm, mode, record, live, dest)
    tr.make = make
    def observe_states(ordered, width, window, sort_s):
        start = perf_counter()
        chosen = keep_states(api.e.diverse, ordered, width, arm=="Energy-Only-Beam")
        keys = ("id", "parent", "energy", "peak", "risk", "drain", "slack", "action")
        log(dest, "beam", width=width, window=window, pool=len(ordered), sort_s=sort_s, retain_s=perf_counter()-start,
            states=[{k:s[k] for k in keys} for s in chosen])
        return chosen
    before = inspect.getsource(api.e.build)
    start = before.index("        parents = diverse")
    end = before.index('        stage["beam"]', start)
    api.e.build = transform(api.e.build, [("        ordered = sorted", "        sort_start = clock()\n        ordered = sorted"),
                            (before[start:end], "        parents = observe_states(ordered, width, j+1, clock()-sort_start)\n")],
                            observe_states=observe_states)
    if arm=="Clustered-Assignment":
        api.Flow.extension = staticmethod(clustered)
    if arm=="No-Global-DVFS":
        tr.f.search = transform(tr.f.search, [('if version=="integrated" and T()<ORIGIN+55:',
                                               'if version=="no_post" and T()<ORIGIN+55:')])
        tr.paired.baseline = transform(tr.paired.baseline, [('if any(e["event"]', 'if False and any(e["event"]')])
    online = tr.paired.online
    if arm in ("Single-Safe-Map", "Safe-Maps-Only"):
        # Keep the frozen SAFE representative ranking; avoid HOT screening in these arms.
        def select(events,physical,horizon):
            if arm=="Single-Safe-Map":
                seeds=[tr.f.best(events,55)]
            else:
                from functools import lru_cache
                @lru_cache(maxsize=None)
                def mapping(key):
                    return online.v2.identity(tr.f.read(physical/key/"plan.json"))
                seeds,_=online.v2.representatives(events,55,mapping)
            return seeds, dict(eligible=False, displaced=None, seeds=[s["point"]["plan"] for s in seeds])
        online.select = select
    original = tr.m.optimize
    def optimize(eng,flow,cfg,parent,folder,tag,thermal):
        assert tag=="direct" and thermal
        guided=arm!="No-Thermal-DVFS"
        point=tr.m.endpoint(parent[2])
        log(dest,"optimization",event="begin",rank=folder.name,seed=point["plan"],
            status=point["status"],thermal=guided,objective="thermal_integral" if guided else "E35")
        result=original(eng,flow,cfg,parent,folder,tag,guided)
        log(dest,"optimization",event="end",rank=folder.name,seed=point["plan"],
            point=tr.m.endpoint(result[2]) if result is not None else None)
        return result
    tr.m.optimize=optimize
    native_solve = original.__globals__["solve"]
    def solve(eng,cfg,reserve,trace):
        begin=perf_counter()
        log(dest,"optimization",event="solve_begin",rank=eng.out.parent.name,
            reserve_ticks=reserve,thermal=trace is not None)
        result=native_solve(eng,cfg,reserve,trace)
        log(dest,"optimization",event="solve_end",rank=eng.out.parent.name,
            reserve_ticks=reserve,thermal=trace is not None,elapsed=perf_counter()-begin)
        return result
    original.__globals__["solve"]=solve
    log(dest,"bindings",arm=arm,selector="B" if arm=="No-Analytic-Quota" else "A",
        rank="load" if arm=="No-Thermal-Risk" else "thermal",
        beam="energy" if arm=="Energy-Only-Beam" else "diverse", cluster=arm=="Clustered-Assignment",
        post=arm!="No-Global-DVFS", thermal_dp=arm!="No-Thermal-DVFS",
        maps=arm if arm in ("Single-Safe-Map","Safe-Maps-Only") else "frozen")

