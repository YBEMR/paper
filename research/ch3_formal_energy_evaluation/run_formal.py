"""Execute the frozen seven methods. Each formal cell can be issued only once."""
import argparse
from concurrent.futures import ProcessPoolExecutor
import hashlib
import importlib.util
import json
import multiprocessing
import os
from pathlib import Path
import subprocess
import sys
import time
import traceback
from types import FunctionType, SimpleNamespace

HERE = Path(__file__).resolve().parent
CAP = 60
METHODS = {"Proposed": "Ch3-60", "Zhou": "Zhou-P1", "Li": "Li-P1", "GA": "GA",
           "C2": "C2", "ZQ": "ZQ", "LQ": "LQ"}
BASE = Path(os.environ["WARM_ROOT"]).resolve()
FORK = multiprocessing.get_context("fork")


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_runtime(root):
    os.environ["WARM_ROOT"] = str(root)
    path = HERE.parent / "ch4_unified_efficiency/run.py"
    spec = importlib.util.spec_from_file_location("unified_efficiency", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def cores():
    physical = {}
    for cpu in sorted(os.sched_getaffinity(0)):
        path = Path(f"/sys/devices/system/cpu/cpu{cpu}/topology/thread_siblings_list")
        physical.setdefault(path.read_text().strip(), cpu)
    return list(physical.values())[:6]


def ordered_methods(index, rep):
    methods = list(METHODS)
    start = index + 2 * (rep - 1)
    sign = -1 if rep == 2 else 1
    return [methods[(start + sign * j) % len(methods)] for j in range(len(methods))]


def dispatch(code, method, cap, dest):
    import route
    f = route.tr.f
    original = f.log

    def logged(path, event, **fields):
        if event != "certificate" or path.name not in ("search.jsonl", "refine.jsonl"):
            return original(path, event, **fields)
        # The physical writer has returned. Write the original online record first,
        # then timestamp its completed write, independently of the algorithm's clock.
        with path.open("ab", buffering=0) as stream:
            logged_t = f.T() - f.ORIGIN
            stream.write(f.raw(dict(t=logged_t, event=event, **fields)) + b"\n")
        delivered = f.T() - f.ORIGIN
        with (dest / "delivery.jsonl").open("ab", buffering=0) as out:
            out.write(f.raw(dict(stream=path.stem, plan=fields["point"]["plan"],
                                 logged_t=logged_t, t=delivered)) + b"\n")

    f.log = logged
    unit.dispatch(code, METHODS[method], cap, dest)


def prepare(root, selected):
    global unit
    unit = load_runtime(root)
    tr = unit.warm.prepare(selected)
    import route
    from literature import HeatProbe
    bench = unit.load_bench()
    assert route.FROZEN_MAIN is tr.main and bench.f is tr.f and bench.m is tr.m
    HeatProbe(tr.m.RUN[0].template().p).peak()
    native = unit.control.monitored
    unit.control.monitored = FunctionType(
        native.__code__, dict(native.__globals__, subprocess=SimpleNamespace(Popen=unit.warm.WarmChild)),
        native.__name__, native.__defaults__)
    tr.main = dispatch
    items = json.loads((unit.REG / "cases.json").read_bytes())["cases"]
    assert tuple(obj["id"] for obj in items) == unit.CASES
    for obj in items:
        assert tr.m.label(obj) == obj["id"]
        assert sha(unit.REG / "inputs" / obj["input"]) == obj["input_sha256"]
    tr.m.u2.CASES = items
    tr.m.u2.REG = tr.m.RUN[0].REG = unit.REG
    return items


def monitored(code, method, rep, dest, core, position, neutral=False):
    control = unit.control
    os.sched_setaffinity(0, {core})
    control.subreaper()
    before = control.spent()
    # Equal wall-clock allowance for all methods. Kernel CPU accounting and the
    # process-family monitor are measured separately from the nominal allowance.
    result = control.monitored(dest, [code, method, str(CAP), str(dest)], CAP,
                               float("inf"), {"NEUTRAL_GATE": "1"} if neutral else None)
    result.update(case=code, arm=method, rep=rep, cpu_s=control.spent() - before, order=position)
    control.save(dest / "receipt.json", result)
    return result


def admission(method, core):
    dest = unit.ROOT / "admission" / method
    r = monitored("NEUTRAL", method, 1, dest, core, 1, neutral=True)
    if r["reason"] not in ("natural", "wall"):
        raise ValueError((r, (dest / "stderr.log").read_text()[-1400:]))
    events = []
    for name in ("search", "refine"):
        for line in unit_log(dest / (name + ".jsonl")):
            if line["event"] == "certificate":
                events.append((name, line))
    index = {(name, row["point"]["plan"], row["t"]): row for name, row in events}
    safe = []
    for stamped in unit_log(dest / "delivery.jsonl"):
        assert stamped["t"] >= stamped["logged_t"]
        row = index[stamped["stream"], stamped["plan"], stamped["logged_t"]]
        point = row["point"]
        if point["status"] != "SAFE" or stamped["t"] > CAP:
            continue
        stage = "search/physical" if stamped["stream"] == "search" else row["stage"]
        physical = dest / stage / "evidence/NEUTRAL_LL_T35" / point["plan"]
        assert hashlib.sha256((physical / "plan.json").read_bytes().strip()).hexdigest() == point["plan"]
        import route
        assert route.tr.m.endpoint(route.tr.f.read(physical / "certificate.json")) == point
        assert (physical / "trace.npz").stat().st_size > 0
        safe.append((stamped, row.get("stage", "search")))
    assert safe, method
    if method == "GA":
        assert safe[0][1] == "C2" and any(s == "GA" for _, s in safe)
    if method == "Proposed":
        assert any(s.endswith("/direct") for _, s in safe), safe[-1]
    return dict(method=method, first=safe[0][0], certificates=len(events), safe=len(safe), receipt=r)


def unit_log(path):
    if path.exists():
        return [json.loads(line) for line in path.read_bytes().splitlines(keepends=True)
                if line.endswith(b"}\n")]
    return []


def lane(index, core):
    code = unit.CASES[index]
    directory = unit.ROOT / "formal" / code
    directory.mkdir(parents=True, exist_ok=False)
    order = 0
    for rep in (1, 2, 3):
        for method in ordered_methods(index, rep):
            order += 1
            dest = directory / f"r{rep}-{method}"
            result = monitored(code, method, rep, dest, core, order)
            print(code, rep, method, result["reason"], round(result["wall"], 2), flush=True)
    unit.control.save(directory / "account.json", dict(cells=order, cpu_s=unit.control.spent()))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("preflight", "formal"))
    parser.add_argument("--freeze", help="immutable protocol and execution commit")
    args = parser.parse_args()
    formal = args.action == "formal"
    BASE.mkdir(exist_ok=True)
    root = BASE if formal else BASE / f"preflight-{time.time_ns()}"
    if formal:
        assert (BASE / "admission_pass.json").is_file() and args.freeze
        cwd = HERE.parents[1]
        for path in ("run_formal.py", "run_formal.sh", "PROTOCOL.md"):
            relative = str((HERE / path).relative_to(cwd))
            expected = subprocess.check_output(["git", "-C", str(cwd), "show", args.freeze + ":" + relative])
            assert expected.replace(b"\r\n", b"\n") == (HERE / path).read_bytes().replace(b"\r\n", b"\n"), path
        proof = json.loads((BASE / "admission_pass.json").read_bytes())
        assert proof["runner_sha256"] == sha(HERE / "run_formal.py")
        (BASE / "issued.lock").touch(exist_ok=False)
    else:
        root.mkdir(exist_ok=False)
    allowed = os.sched_getaffinity(0)
    selected = cores()
    assert selected
    start = time.perf_counter()
    items = prepare(root, selected)
    prep = unit.control.spent()
    unit.control.save(root / "preparation_account.json",
                      dict(cpu_s=prep, wall_s=time.perf_counter()-start, cores=selected,
                           formal=formal, input_hashes={o["id"]: o["input_sha256"] for o in items}))
    os.sched_setaffinity(0, allowed)
    if not formal:
        results = {}
        names = list(METHODS)
        for start_index in range(0, len(names), len(selected)):
            group = names[start_index:start_index+len(selected)]
            with ProcessPoolExecutor(len(group), mp_context=FORK) as pool:
                jobs = {name: pool.submit(admission, name, selected[j]) for j, name in enumerate(group)}
                for name, job in jobs.items():
                    results[name] = job.result()
        assert results["GA"]["first"]["plan"] == results["C2"]["first"]["plan"]
        report = dict(passed=True, cells=results, root=str(root), cpu_s=unit.control.spent(),
                      wall_s=time.perf_counter()-start, runner_sha256=sha(HERE/"run_formal.py"))
        unit.control.save(root / "admission.json", report)
        unit.control.save(BASE / "admission_pass.json", report)
        print("Seven neutral checks passed", flush=True)
        return
    errors = {}
    started = time.perf_counter()
    try:
        for begin in range(0, len(items), len(selected)):
            group = range(begin, min(len(items), begin+len(selected)))
            with ProcessPoolExecutor(len(group), mp_context=FORK) as pool:
                jobs = {i: pool.submit(lane, i, selected[j]) for j, i in enumerate(group)}
                for i, job in jobs.items():
                    try:
                        job.result()
                    except Exception:
                        errors[unit.CASES[i]] = traceback.format_exc()
    finally:
        unit.control.save(root/"formal_account.json", dict(
            cpu_s=unit.control.spent()-prep, elapsed_parallel_s=time.perf_counter()-started,
            nominal=252*CAP, cores=selected, source=args.freeze, errors=errors))
    if errors:
        raise RuntimeError(errors)


if __name__ == "__main__":
    main()
