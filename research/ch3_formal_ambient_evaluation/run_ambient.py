"""Two-temperature batch using the published single-cell solver and its post-write clock."""
import argparse
from concurrent.futures import ProcessPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import traceback

HERE = Path(__file__).resolve().parent
PREVIOUS = HERE.parent / "ch3_formal_energy_evaluation"
sys.path.insert(0, str(PREVIOUS))
import run_formal as original

BASE = Path(os.environ["WARM_ROOT"]).resolve()
TEMPERATURES = (25, 45)
METHODS = tuple(original.METHODS)
RUN_FILES = ("run_ambient.py", "run_ambient.sh", "ambient_physics.py")


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False)+"\n", encoding="utf8")
    tmp.replace(path)


def read(path):
    return json.loads(path.read_bytes())


def variant(obj, temp):
    label, old = obj["case"].rsplit("_T", 1)
    assert old == "35" and obj["ambient"] == 35
    return dict(obj, case=f"{label}_T{temp}", ambient=temp)


def schedule(index):
    for rep in (1, 2, 3):
        for place, method in enumerate(original.ordered_methods(index, rep)):
            order = TEMPERATURES if (index+rep-1+place)%2 == 0 else TEMPERATURES[::-1]
            for temp in order:
                yield rep, method, temp


def instrument_bindings(tr, dest):
    from simplified import expand
    native_make = tr.make
    native_baseline = tr.paired.baseline
    seen = {}
    def make(native, arm, *args, **kwargs):
        assert native is expand and arm == "A"
        seen["center"] = "simplified.expand"
        return native_make(native, arm, *args, **kwargs)
    def baseline(obj, target, cap):
        assert target == dest and cap == 60
        assert tr.f.refine is tr.cold.refine_safe
        assert tr.paired.online.refine_hot is tr.cold.direct
        assert seen["center"] == "simplified.expand"
        write(dest/"binding.json", dict(**seen, safe="cold.refine_safe", hot="cold.direct",
                                        cap=cap, case=obj["case"], temperature=obj["ambient"]))
        return native_baseline(obj,target,cap)
    tr.make = make
    tr.paired.baseline = baseline


def ambient_dispatch(code, method, cap, dest):
    import route
    import ambient_physics
    tr = route.tr
    temp = int(os.environ["CELL_AMBIENT_C"])
    assert temp in (25,35,45) and cap == original.CAP and "NEUTRAL_GATE" not in os.environ
    if code == "NEUTRAL":
        reg = original.unit.ROOT / "neutral_input"
        obj = read(reg/"case.json")
        tr.m.u2.REG = tr.m.RUN[0].REG = reg
    else:
        obj = next(o for o in tr.m.u2.CASES if o["id"] == code)
    obj = variant(obj, temp)
    tr.m.u2.CASES = [obj]
    ambient_physics.install(tr, temp)
    if code == "NEUTRAL" and method == "Proposed":
        instrument_bindings(tr, dest)
    # The 35 C study's dispatch instruments the original certificate writer and
    # calls exactly the same seven search entries. No paid initial solution is shared.
    original.dispatch(code, method, cap, dest)


def run_cell(code, temp, method, rep, core, order, local_order, root, input_hash):
    os.environ["CELL_AMBIENT_C"] = str(temp)
    dest = root/f"T{temp}"/code/f"r{rep}-{method}"
    record = original.monitored(code, method, rep, dest, core, order)
    record.update(ambient=temp,temp_order=local_order,input_sha256=input_hash)
    write(dest/"receipt.json",record)
    return dest, record


def lane(obj, core):
    unit = original.unit
    code = obj["id"]
    counts = {temp:0 for temp in TEMPERATURES}
    issued = list(schedule(obj["index"]))
    assert len(issued) == len(set(issued)) == 42
    for order,(rep,method,temp) in enumerate(issued,1):
        counts[temp] += 1
        _, record = run_cell(code,temp,method,rep,core,order,counts[temp],
                             unit.ROOT/"formal",obj["input_sha256"])
        print(code, temp, rep, method, record["reason"], round(record["wall"],2), flush=True)
    write(unit.ROOT/"lanes"/f"{code}.json", dict(counts=counts, cells=42, core=core, cpu_s=unit.control.spent()))


def neutral_input():
    import route
    tr = route.tr
    reg = original.unit.ROOT/"neutral_input"
    (reg/"inputs").mkdir(parents=True)
    obj = dict(id="NEUTRAL",case="NEUTRAL_LL_T35",word="LL",ambient=35,input="neutral.csv")
    flow = tr.m.RUN[0].Flow(obj["word"],35,obj["case"],reg)
    raw = tr.m.u2.table(flow.p.req)
    (reg/"inputs"/obj["input"]).write_bytes(raw)
    obj.update(horizon_ticks=flow.p.horizon,requests=len(flow.p.req),input_sha256=tr.f.digest(raw),windows=flow.windows)
    write(reg/"case.json",obj)
    return obj


def admission(temp,method,core,input_hash):
    import numpy as np
    import route
    dest,r = run_cell("NEUTRAL",temp,method,1,core,1,1,original.unit.ROOT/"admission",input_hash)
    if r["reason"] not in ("natural","wall"):
        raise RuntimeError((r,(dest/"stderr.log").read_text()[-2000:]))
    if method == "Proposed":
        assert read(dest/"binding.json")["temperature"] == temp
    logs = {name:original.unit_log(dest/(name+".jsonl")) for name in ("search","refine")}
    index = {(name,e["point"]["plan"],e["t"]):e for name, events in logs.items()
             for e in events if e["event"]=="certificate"}
    assert any(e.get("task")=="instance" and e["event"]=="end" for e in logs["search"])
    valid,stages,statuses = [],set(),set()
    initial = None
    for mark in original.unit_log(dest/"delivery.jsonl"):
        e = index[mark["stream"],mark["plan"],mark["logged_t"]]
        assert mark["t"] >= mark["logged_t"]
        if mark["t"] > min(r["bound"],r["wall"]):
            continue
        stage = "search/physical" if mark["stream"]=="search" else e["stage"]
        folder = dest/stage/"evidence"/f"NEUTRAL_LL_T{temp}"/mark["plan"]
        assert hashlib.sha256((folder/"plan.json").read_bytes().strip()).hexdigest()==mark["plan"]
        cert = read(folder/"certificate.json")
        assert route.tr.m.endpoint(cert) == e["point"]
        if initial is None:
            with np.load(folder/"trace.npz") as ar:
                initial = ar["events"][0,14:18].tolist()
        statuses.add(e["point"]["status"])
        if e["point"]["status"]=="SAFE":
            stages.add(e.get("stage","search"))
            valid.append(mark)
    if temp == 35:
        assert valid, (temp,method)
        if method=="GA":
            assert {"GA","C2"} <= stages
        if method=="Proposed":
            assert any(stage.endswith("/direct") for stage in stages), sorted(stages)
    return dict(first=valid[0] if valid else None, initial_C=initial, safe=len(valid), statuses=sorted(statuses),
                safe_stages=sorted(stages),certificates=len(index),receipt=r)


def preflight(items, selected, root, start):
    neutral = neutral_input()
    jobs = [(temp,method) for temp in (25,35,45) for method in METHODS]
    checks = {temp:{} for temp in (25,35,45)}
    errors = {}
    for begin in range(0,len(jobs),len(selected)):
        group = jobs[begin:begin+len(selected)]
        with ProcessPoolExecutor(len(group),mp_context=original.FORK) as pool:
            futures = {(temp,method):pool.submit(admission,temp,method,selected[k],neutral["input_sha256"])
                       for k,(temp,method) in enumerate(group)}
            for (temp,method),job in futures.items():
                try:
                    checks[temp][method] = job.result()
                except Exception:
                    errors[f"T{temp}/{method}"] = traceback.format_exc()
    if not errors:
        old = read(PREVIOUS/"config/admission_pass.json")["cells"]
        for method in METHODS:
            assert checks[35][method]["first"]["plan"]==old[method]["first"]["plan"],method
        for temp,table in checks.items():
            if table["GA"]["first"] and table["C2"]["first"]:
                assert table["GA"]["first"]["plan"]==table["C2"]["first"]["plan"]
    report = dict(passed=not errors,checks=checks,errors=errors,cases=len(items),cores=selected,
                  cpu_s=original.unit.control.spent(),wall_s=time.perf_counter()-start,root=str(root),
                  files={name:original.sha(HERE/name) for name in RUN_FILES})
    write(root/"admission.json",report)
    if errors:
        raise RuntimeError(errors)
    write(BASE/"admission_pass.json",report)
    write(HERE/"config/ambient_admission.json",report)


def check_freeze(commit):
    if not commit:
        raise ValueError("formal run requires immutable --freeze commit")
    proof = read(BASE/"admission_pass.json")
    assert proof["passed"] and read(HERE/"config/ambient_physics.json")["passed"]
    assert proof["files"] == {name:original.sha(HERE/name) for name in RUN_FILES}
    repo = HERE.parents[1]
    for name in (*RUN_FILES, "PROTOCOL.md","config/ambient_admission.json","config/ambient_physics.json"):
        path = HERE/name
        frozen = subprocess.check_output(["git","-C",str(repo),"show",f"{commit}:{path.relative_to(repo)}"])
        assert frozen.replace(b"\r\n",b"\n")==path.read_bytes().replace(b"\r\n",b"\n"),name


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action",choices=("preflight","formal"))
    parser.add_argument("--freeze")
    args = parser.parse_args()
    BASE.mkdir(parents=True,exist_ok=True)
    formal = args.action=="formal"
    root = BASE if formal else BASE/f"preflight-{time.time_ns()}"
    if formal:
        check_freeze(args.freeze)
        (BASE/"issued.lock").touch(exist_ok=False)
    else:
        root.mkdir()
    available = os.sched_getaffinity(0)
    selected = original.cores()
    start = time.perf_counter()
    items = original.prepare(root,selected)
    import route
    route.tr.main = ambient_dispatch
    os.sched_setaffinity(0,available)
    prepared = original.unit.control.spent()
    write(root/"preparation_account.json",dict(cpu_s=prepared,wall_s=time.perf_counter()-start,
          input_hashes={o["id"]:o["input_sha256"] for o in items},cores=selected))
    if not formal:
        preflight(items, selected, root, start)
        print("Neutral admission passed for seven methods and three ambient temperatures",flush=True)
        return
    began = time.perf_counter()
    errors = {}
    try:
        for begin in range(0,len(items),len(selected)):
            group = items[begin:begin+len(selected)]
            with ProcessPoolExecutor(len(group),mp_context=original.FORK) as pool:
                futures = {o["id"]:pool.submit(lane,o,selected[k]) for k,o in enumerate(group)}
                for code,job in futures.items():
                    try:
                        job.result()
                    except Exception:
                        errors[code] = traceback.format_exc()
            print("wave closed",begin//len(selected)+1,flush=True)
    finally:
        write(root/"formal_account.json",dict(cpu_s=original.unit.control.spent()-prepared,
              elapsed_parallel_s=time.perf_counter()-began,nominal=504*60,
              cores=selected,source=args.freeze,errors=errors))
    if errors:
        raise RuntimeError(errors)

if __name__ == "__main__":
    main()
