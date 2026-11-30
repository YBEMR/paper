"""Use the frozen functions with checked, process-local parameter substitutions."""
from dataclasses import asdict
from hashlib import sha256
import inspect
from pathlib import Path
import textwrap
from types import MethodType


def variant(function, edits=(), bindings=None, audit=None):
    original = textwrap.dedent(inspect.getsource(function))
    source = original
    for old, new, count in edits:
        assert source.count(old) == count, (function.__name__, old, source.count(old), count)
        source = source.replace(old, new)
    path = inspect.getsourcefile(function)
    namespace = dict(function.__globals__, **(bindings or {}))
    result = {}
    exec(compile(source, path, "exec"), namespace, result)
    if audit is not None:
        audit.append(dict(function=function.__name__, source=path,
                          module_sha256=sha256(Path(path).read_bytes()).hexdigest(),
                          original=sha256(original.encode()).hexdigest(),
                          active=sha256(source.encode()).hexdigest(),
                          edits=[dict(old=a, new=b, occurrences=n) for a, b, n in edits]))
    return result[function.__name__]


def warm_fifo(tr):
    from numba import njit
    from mechanism import Case
    ledger = Case.ledger
    fifo = ledger.__globals__["fifo"]
    alternative = variant(fifo.py_func, [
        ("@njit(cache=True)\n", "", 1),
        ("closed, moments, causal):", "closed, moments, causal, information):", 1),
        ("//10000)*10000 if causal", "//information)*information if causal", 2),
    ])
    kernel = njit(alternative)
    flow = tr.m.RUN[0].template()
    config = tr.m.np.frombuffer(bytes(len(flow.release)), dtype=tr.m.np.uint8)
    for flag in (True, False):
        kernel(config, *flow.args, 0, flow.p.horizon, 2500, True, flag, True, 2500)
    return kernel, sha256(Path(inspect.getsourcefile(fifo.py_func)).read_bytes()).hexdigest()


def planner(tr, native, setting, dest, audit):
    from mechanism import Case

    window = setting.window
    info = setting.information
    step = setting.heat_step
    funcs = native.__globals__
    context = dict(plan_ticks=window, heat_ticks=step, quota_cap=setting.quota_cap)

    if window != 10000:
        context["window_types"] = variant(funcs["window_types"], bindings={"WINDOW": window}, audit=audit)
        # Relative availability uses the planning window. Load planes retain physical seconds.
        context["load_planes"] = variant(funcs["load_planes"],
            [("j*WINDOW", "j*plan_ticks", 1)], context, audit)
        context["synthesize"] = variant(funcs["synthesize"],
            [("1.3", "capacity_s", 3)], {"capacity_s": (window + 3000) / 10000}, audit)
        candidates = variant(Case.candidates, bindings={"WINDOW": window}, audit=audit)
    else:
        candidates = Case.candidates

    flow_source = tr.m.u2.make_flow
    kernel, kernel_source = KERNEL

    def make_flow(api, obj, path):
        flow = flow_source(api, obj, path)
        count, remainder = divmod(flow.p.horizon - 3010, window)
        boundaries = flow.release.searchsorted(tr.m.np.arange(count + 1) * window)
        assert not remainder and boundaries[0] == 0 and boundaries[-1] == len(flow.release)
        assert (tr.m.np.diff(boundaries) > 0).all()
        assert obj["input_sha256"] == sha256((tr.m.u2.REG / "inputs" / obj["input"]).read_bytes()).hexdigest()
        flow.eng.dur = window
        flow.windows = count
        if window != 10000:
            flow.candidates = MethodType(candidates, flow)
        if info != 10000:
            def ledger(config, left, right, width, closed, moments=True, causal=True):
                code = tr.m.np.frombuffer(config, dtype=tr.m.np.uint8)
                return kernel(code, *flow.args, left, right, width, closed, moments, causal, info)
            flow.ledger = ledger
        return flow

    tr.m.u2.make_flow = make_flow
    if info != 10000:
        frequency_globals = tr.m.solve.__globals__
        make_dp_input = frequency_globals["data_for"]
        frequency_globals["data_for"] = variant(make_dp_input,
             [("//10000*10000", "//information*information", 2)], {"information": info}, audit)
        audit.append(dict(function="fifo", original_module_sha256=kernel_source,
                          active_information_ticks=info, epoch_occurrences=2))

    edits = []
    if window != 10000:
        edits += [("j * WINDOW", "j * plan_ticks", 1), ("lo + WINDOW", "lo + plan_ticks", 1)]
    if step != 2500:
        edits += [(", 2500, final", ", heat_ticks, final", 1), ("np.minimum(2500, right-lo-2500*", "np.minimum(heat_ticks, right-lo-heat_ticks*", 1)]
    if window != 10000 or step != 2500:
        edits += [("means[:4].mean(axis=0)", "np.average(means, axis=0, weights=widths)", 1)]

    def record(values):
        tr.f.log(dest / "parameters.jsonl", "layer", **values)

    # Collect per-group counts and phase durations in memory, flushing at layer boundaries.
    edits += [
        ("    pool = {}", """    pool = {}
    groups = slots = evaluated = propagated = 0
    candidates_s = replay_s = heat_s = 0.
    min_slots = 11
    max_slots = 0
    generated = 0
    histogram = [0] * 11
    def progress(complete):
        record(dict(width=log["width"], window=j+1, planned=c.windows,
                    complete=complete, groups=groups, native_slots=generated,
                    selected=slots, min_selected=min_slots if groups else 0,
                    max_selected=max_slots, histogram=histogram, ledger_calls=evaluated,
                    propagation_calls=propagated, valid=len(pool),
                    candidates_s=candidates_s, replay_s=replay_s, heat_s=heat_s))
""", 1),
        ('            if clock() >= deadline:', '            if clock() >= deadline:\n                progress(False)', 1),
        ('            original =', '            began = clock()\n            original =', 1),
        ('            for x, y in chosen:', '''            native_count = len(chosen)
            assert 1 <= native_count <= 10 and chosen[0] == center
            chosen = chosen[:quota_cap]
            count = len(chosen)
            generated += native_count
            slots += count
            min_slots = min(min_slots, count)
            max_slots = max(max_slots, count)
            histogram[count] += 1
            candidates_s += clock() - began
            for x, y in chosen:''', 1),
        ("                ledger = c.ledger", "                began = clock()\n                ledger = c.ledger", 1),
        ("                if not ledger[0]:", "                evaluated += 1\n                replay_s += clock() - began\n                if not ledger[0]:", 1),
        ("                means = ledger[8]", "                began = clock()\n                means = ledger[8]\n                propagated += len(means) + int(not final)", 1),
        ("                drain =", "                heat_s += clock() - began\n                drain =", 1),
        ('            log["groups"].append', '            groups += 1\n            if groups % 32 == 0:\n                progress(False)\n            log["groups"].append', 1),
        ("    return pool, True", "    progress(True)\n    return pool, True", 1),
    ]
    tr.m.RUN[0].e.expand = variant(native, edits, dict(context, record=record), audit)
    return make_flow


def configure(tr, setting, dest):
    audit = []
    native = tr.init()
    make_flow = planner(tr, native, setting, dest, audit)
    f, m, paired = tr.f, tr.m, tr.paired
    online, hot = paired.online, paired.hot
    f.refine = tr.cold.refine_safe
    online.refine_hot = tr.cold.direct
    initial_width = setting.initial_width

    def bind(origin, cut, builder):
        # Inject width and peak telemetry into the frozen timed loop before its clock binding.
        saved = m.RUN[2].timed_run
        source = inspect.getsource(saved)
        old = "    width=4"
        assert source.count(old) == 1
        source = source.replace(old, f"    width={initial_width}")
        for old, new in (
            ("    start=perf_counter();deadline=start+budget", "    start=clock_start;deadline=until()"),
            ("            cert,_=c.certify", "            prediction(width, rank, s)\n            cert,_=c.certify"),
            ("end=perf_counter()", "end=perf_counter();deadline=until()"),
        ):
            assert source.count(old) == 1
            source = source.replace(old, new)

        def prediction(width, rank, state):
            f.log(dest / "parameters.jsonl", "prediction", width=width, rank=rank,
                  candidate=state["id"], peak_C=float(state["peak"]), risk_C=float(state["risk"]))

        ns = dict(saved.__globals__, clock_start=origin, until=cut, builder=builder, prediction=prediction)
        exec(compile(source, inspect.getsourcefile(saved), "exec"), ns)
        return ns["timed_run"]

    f.bind = bind
    f.search = variant(f.search, [("55", str(setting.split), 3)], {"bind": bind}, audit)
    maximum = setting.maps
    representatives = variant(online.v2.representatives,
        [("][:3]", "][:maximum-1]", 1)], {"maximum": maximum}, audit)
    # A per-process copy keeps the original module from changing in the warm parent.
    from types import SimpleNamespace
    v2 = SimpleNamespace(identity=online.v2.identity, representatives=representatives)
    census = variant(hot.census, [(" > 55", " > split", 1)], {"split": setting.split}, audit)
    online.select = variant(online.select, [
        ("events,55,mapping", "events,split,mapping", 1),
        ('seeds[3]["point"] if len(seeds)>3', 'seeds[maximum-1]["point"] if len(seeds)>=maximum', 1),
        ("seeds[:3]+[winner]", "seeds[:maximum-1]+[winner]", 1),
    ], dict(v2=v2, census=census, split=setting.split, maximum=maximum), audit)
    online.refine = variant(online.refine,
        [("rank=4 if is_hot else i", "rank=maximum if is_hot else i", 1)],
        dict(maximum=maximum, select=online.select, refine_hot=tr.cold.direct), audit)
    baseline = variant(paired.baseline, [("split = limit-5", "split = search_split", 1)],
                       dict(search_split=setting.split), audit)
    f.save(dest / "bindings.json", dict(setting=asdict(setting), substitutions=audit,
        refine_safe=inspect.getsourcefile(f.refine), direct=inspect.getsourcefile(online.refine_hot),
        runner=inspect.getsourcefile(m.RUN[2].timed_run)))
    return baseline, make_flow
