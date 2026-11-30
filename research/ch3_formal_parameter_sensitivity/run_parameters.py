"""Run admission and the registered 504 observations with the frozen formal monitor."""
import argparse
from concurrent.futures import ProcessPoolExecutor
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import traceback

from settings import SETTINGS, DEFAULT
import bindings

HERE = Path(__file__).resolve().parent
SOURCE_FILES = ("PROTOCOL.md", "settings.py", "bindings.py", "run_parameters.py", "run_parameters.sh",
                "config/inputs.json", "config/version_gate.json")
sys.path.insert(0, str(HERE.parent / "ch3_formal_energy_evaluation"))
import run_formal as formal


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def dispatch(code, name, limit, dest):
    import route
    tr, setting = route.tr, SETTINGS.get(name)
    f, m = tr.f, tr.m
    f.ORIGIN = m.CLOCK = float(os.environ["CELL_START"])
    gate = os.environ.get("NEUTRAL_GATE") == "1"
    if gate:
        reg = dest / "registration"
        reg.mkdir()
        (reg / "inputs").mkdir()
        flow = m.RUN[0].Flow("LL", 35, "NEUTRAL_LL_T35", reg)
        raw = m.u2.table(flow.p.req)
        (reg / "inputs/test.csv").write_bytes(raw)
        m.u2.REG = m.RUN[0].REG = reg
        m.u2.CASES = [dict(case=flow.label, word="LL", ambient=35, horizon_ticks=flow.p.horizon,
                          requests=len(flow.p.req), input="test.csv", input_sha256=sha256(raw).hexdigest(),
                          windows=flow.windows)]
    source_log = f.log

    def log(path, event, **fields):
        if event != "certificate" or path.name not in ("search.jsonl", "refine.jsonl"):
            return source_log(path, event, **fields)
        with path.open("ab", buffering=0) as stream:
            before = f.T() - f.ORIGIN
            stream.write(f.raw(dict(t=before, event=event, **fields)) + b"\n")
        after = f.T() - f.ORIGIN
        with (dest / "delivery.jsonl").open("ab", buffering=0) as stream:
            stream.write(f.raw(dict(stream=path.stem, plan=fields["point"]["plan"], logged_t=before, t=after)) + b"\n")

    f.log = log
    if setting is None:
        assert gate and name == "Frozen"
        return route.FROZEN_MAIN(code, "A", limit, dest)
    baseline, flow_factory = bindings.configure(tr, setting, dest)
    obj = next(o for o in m.u2.CASES if m.label(o) == code)
    f.log(dest / "start.jsonl", "begin", core=list(os.sched_getaffinity(0)))
    if gate:
        checked = flow_factory(m.RUN[0], obj, dest / "fixed_gate")
        expansion = m.RUN[0].e.expand
        original = checked.eng.dur
        assert original == setting.window
        pool, complete = expansion(checked, 0, [m.RUN[0].e.initial(checked)], "NT",
                                   f.T(), float("inf"), dict(width=setting.initial_width, actions=[], groups=[]))
        if name == "Default":
            from simplified import expand as frozen
            engine = m.RUN[0].e
            def fixed_build(expand):
                engine.expand = expand
                record = dict(width=4, actions=[], groups=[], beam=[])
                result, _ = m.RUN[0].builder("NT")
                ordered = result(checked, "NT", 4, f.T(), float("inf"), record)
                return [state["id"] for state in ordered], record
            try:
                measured_ids, measured = fixed_build(expansion)
                frozen_ids, baseline_record = fixed_build(frozen)
                assert measured_ids and measured_ids == frozen_ids
                assert measured["actions"] == baseline_record["actions"]
                assert measured["beam"] == baseline_record["beam"]
                f.save(dest / "default_regression.json", dict(candidates=len(measured["actions"]),
                    terminal_order=measured_ids, retained=measured["beam"],
                    actions_sha256=sha256(f.raw(measured["actions"])).hexdigest()))
            finally:
                engine.expand = expansion
        expected = [int(checked.release.searchsorted(i * original)) for i in range(checked.windows + 1)]
        assert complete and pool and all(len(p["config"]) == expected[1] for p in pool.values())
        checked.eng.out = dest / "fixed_gate"
        f.save(dest / "fixed_gate.json", dict(boundaries=expected, split=setting.split, quota=setting.quota_cap,
            candidates=list(pool), action_count=len(pool), requested_maps=setting.maps))
        # This diagnostic runs only during the admission budget.
        with (dest / "parameters.jsonl").open("ab", buffering=0) as stream:
            stream.write(f.raw(dict(event="fixed_gate_end")) + b"\n")
    baseline(obj, dest, limit)


def prepare(root, cores):
    items = formal.prepare(root, cores)
    from route import tr
    bindings.KERNEL = bindings.warm_fifo(tr)
    tr.main = dispatch
    expected = json.loads((HERE / "config/inputs.json").read_bytes())
    assert [dict(id=r["id"], input=r["input"], input_sha256=r["input_sha256"],
                 word=r["word"], horizon_ticks=r["horizon_ticks"], requests=r["requests"])
            for r in items] == expected
    for entry in expected:
        assert digest(formal.unit.REG / "inputs" / entry["input"]) == entry["input_sha256"]
    return items


def delivered(dest):
    rows = {}
    for stream in ("search", "refine"):
        for row in formal.unit_log(dest / (stream + ".jsonl")):
            if row["event"] == "certificate":
                rows[stream, row["point"]["plan"], row["t"]] = row
    for stamp in formal.unit_log(dest / "delivery.jsonl"):
        row = rows[stamp["stream"], stamp["plan"], stamp["logged_t"]]
        assert stamp["t"] >= stamp["logged_t"]
        yield stamp, row


def admission(name, core):
    dest = formal.unit.ROOT / "admission" / name
    receipt = formal.monitored("NEUTRAL", name, 1, dest, core, 1, neutral=True)
    assert receipt["reason"] in ("natural", "wall"), (receipt, (dest / "stderr.log").read_text()[-2000:])
    safe = []
    from route import tr
    selected = SETTINGS.get(name, DEFAULT)
    for stamp, row in delivered(dest):
        point = row["point"]
        if point["status"] != "SAFE" or stamp["t"] > 60:
            continue
        stage = "search/physical" if stamp["stream"] == "search" else row["stage"]
        if stamp["stream"] == "search" and stamp["t"] > selected.split and safe and safe[0][0]["t"] < selected.split:
            continue
        path = dest / stage / "evidence" / "NEUTRAL_LL_T35" / point["plan"]
        assert sha256((path / "plan.json").read_bytes().strip()).hexdigest() == point["plan"]
        assert point == tr.m.endpoint(tr.f.read(path / "certificate.json"))
        assert (path / "trace.npz").stat().st_size
        safe.append((stamp, stage))
    assert safe and any(s.endswith("/direct") for _, s in safe), (name, safe[-2:])
    observed = {}
    if name != "Frozen":
        stages = formal.unit_log(dest / "search.jsonl")
        assert next(r["width"] for r in stages if r.get("task") == "construct") == selected.initial_width
        layers = [r for r in formal.unit_log(dest / "parameters.jsonl") if r["event"] == "layer"]
        assert layers and max(r["max_selected"] for r in layers) <= selected.quota_cap
        assert any(r["planned"] == 20000 // selected.window and r["window"] == r["planned"] for r in layers)
        maps = [r for r in formal.unit_log(dest / "refine.jsonl") if r["event"] == "map_start"]
        assert maps and max(r["rank"] for r in maps) <= selected.maps
        observed = dict(initial_width=selected.initial_width, observed_maps=[r["rank"] for r in maps],
                        max_evaluated=max(r["max_selected"] for r in layers),
                        layers=layers[0]["planned"], max_propagations=max(r["propagation_calls"] for r in layers))
    return dict(first_safe=safe[0][0]["plan"], direct_safe=[s["plan"] for s, stage in safe if stage.endswith("/direct")],
                receipt=receipt, observed=observed)


def lane(index, core, qualified):
    code = formal.unit.CASES[index]
    base = formal.unit.ROOT / "formal" / code
    base.mkdir(parents=True, exist_ok=False)
    names = list(SETTINGS)
    order = 0
    for repeat in (1, 2, 3):
        start = index + 5 * (repeat - 1)
        direction = -1 if repeat == 2 else 1
        for j in range(len(names)):
            name = names[(start + direction * j) % len(names)]
            order += 1
            dest = base / f"r{repeat}-{name}"
            if name not in qualified:
                formal.unit.control.save(dest / "blocked.json", dict(case=code, arm=name, rep=repeat, order=order))
                continue
            result = formal.monitored(code, name, repeat, dest, core, order)
            print(code, repeat, name, result["reason"], round(result["wall"], 2), flush=True)
    formal.unit.control.save(base / "account.json", dict(cells=order, cpu_s=formal.unit.control.spent()))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("check", "preflight", "formal"))
    parser.add_argument("--freeze")
    parser.add_argument("--preflight-variant", choices=("Frozen", *SETTINGS))
    args = parser.parse_args()
    launch = args.action == "formal"
    base = formal.BASE
    base.mkdir(exist_ok=True)
    root = base if launch else base / f"{args.action}-{time.time_ns()}"
    selected = formal.cores()
    original_affinity = os.sched_getaffinity(0)
    start = time.perf_counter()
    hashes = {name: digest(HERE / name) for name in SOURCE_FILES}
    if launch:
        assert args.freeze
        proof = json.loads((base / "admission_pass.json").read_bytes())
        assert proof["sha256"] == hashes and "Default" in proof["qualified"]
        for name in (*SOURCE_FILES, "config/admission_pass.json"):
            expect = subprocess.check_output(["git", "-C", str(HERE.parents[1]), "show",
                args.freeze + ":" + (HERE / name).relative_to(HERE.parents[1]).as_posix()])
            assert expect == (HERE / name).read_bytes(), name
        assert json.loads((HERE/"config/admission_pass.json").read_bytes()) == proof
        (base / "issued.lock").touch(exist_ok=False)
    else:
        root.mkdir(exist_ok=False)
    items = prepare(root, selected)
    if args.action == "check":
        print("Frozen input hashes and FIFO epoch kernel verified:", len(items), selected, flush=True)
        return
    control = formal.unit.control
    cpu = control.spent()
    control.save(root / "preparation_account.json", dict(cpu_s=cpu, wall_s=time.perf_counter()-start,
                                                        cores=selected, formal=launch))
    os.sched_setaffinity(0, original_affinity)
    if not launch:
        names = [args.preflight_variant] if args.preflight_variant else ["Frozen", *SETTINGS]
        results, errors = {}, {}
        for i in range(0, len(names), len(selected)):
            group = names[i:i+len(selected)]
            with ProcessPoolExecutor(len(group), mp_context=formal.FORK) as pool:
                jobs = {name: pool.submit(admission, name, core) for name, core in zip(group, selected)}
                for name, future in jobs.items():
                    try:
                        results[name] = future.result()
                        print(name, "admitted", flush=True)
                    except Exception:
                        errors[name] = traceback.format_exc()
                        print(name, "blocked", errors[name][-900:], flush=True)
        if args.preflight_variant:
            control.save(root / "probe.json", dict(results=results, errors=errors))
            if errors:
                raise RuntimeError(errors)
            return
        assert {"Frozen", "Default"} <= results.keys(), errors
        assert results["Frozen"]["first_safe"] == results["Default"]["first_safe"]
        assert set(results["Frozen"]["direct_safe"]) & set(results["Default"]["direct_safe"])
        report = dict(qualified=[k for k in SETTINGS if k in results], blocked=errors, results=results,
                      sha256=hashes, cpu_s=control.spent(), wall_s=time.perf_counter()-start, root=str(root))
        control.save(base / "admission_pass.json", report)
        (HERE / "config/admission_pass.json").write_bytes((base / "admission_pass.json").read_bytes())
        return
    errors = {}
    started = time.perf_counter()
    try:
        for i in range(0, len(items), len(selected)):
            group = range(i, min(i+len(selected), len(items)))
            with ProcessPoolExecutor(len(group), mp_context=formal.FORK) as pool:
                jobs = {j: pool.submit(lane, j, core, proof["qualified"]) for j, core in zip(group, selected)}
                for j, future in jobs.items():
                    try:
                        future.result()
                    except Exception:
                        errors[formal.unit.CASES[j]] = traceback.format_exc()
    finally:
        control.save(root / "formal_account.json", dict(source=args.freeze, cores=selected, errors=errors,
            cpu_s=control.spent()-cpu, elapsed_parallel_s=time.perf_counter()-started, nominal=30240))
    if errors:
        raise RuntimeError(errors)


if __name__ == "__main__":
    main()
