"""Run the three published algorithms with only the ambient boundary changed."""
import argparse
from concurrent.futures import ProcessPoolExecutor, wait
from hashlib import sha256
import importlib.util
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time

from ambient_physics import install

HERE = Path(__file__).resolve().parent
PRIOR = HERE.parent / "ch4_formal_efficiency_evaluation"


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


previous = load("efficiency_runner", PRIOR / "run.py")
common = previous.common
from formal_data import CASES, REG, dump, read_json, records, table

archive = load("efficiency_archive", PRIOR / "archive_light.py")
ARMS = ("Ch4", "Ch3-20", "Ch3-60")
TEMPS = (25, 35, 45)
CAPS = {arm: previous.CAPS[arm] for arm in ARMS}
ROOT, MOUNT, PAD = previous.ROOT, previous.MOUNT, previous.PAD
INPUTS = {o["id"]: o["input_sha256"] for o in CASES}
archive.ARMS = ARMS
archive.PLOTS = {"N02", "N08", "N12"}


def variant(obj, temp):
    assert obj["ambient"] == 35 and obj["case"].endswith("_T35")
    return dict(obj, ambient=temp, case=obj["case"][:-2]+str(temp))


def observe(tr, target, temp):
    import numpy as np
    import route
    native = tr.m.build
    def checked(obj, folder):
        eng, flow = native(obj, folder)
        assert obj["ambient"] == eng.p.ta == flow.p.ta == temp
        assert np.array_equal(eng.p.initial, flow.p.initial)
        tr.f.log(target/"physics.jsonl", "handoff", folder=str(folder.relative_to(target)),
                 pid=os.getpid(), ambient=temp, initial=flow.p.initial.tolist(),
                 horizon=flow.p.horizon)
        return eng, flow
    tr.m.build = checked
    native_make = tr.make
    def make(expand, arm, *args, **kwargs):
        tr.f.log(target/"physics.jsonl", "quota", arm=arm, temperature=temp)
        return native_make(expand, arm, *args, **kwargs)
    tr.make = make
    after = route.Coordination.after_record
    def resumed(self, *args):
        result = after(self, *args)
        if not self.first_seen or getattr(self, "_probe_saved", False):
            return result
        pause = records(target/"pause.jsonl")
        if len(pause) == 2:
            assert self.obj["ambient"] == temp and tr.m.build is checked
            tr.f.log(target/"physics.jsonl", "resume", pid=os.getpid(), ambient=temp,
                     plan=pause[0]["seed"], seen=pause[-1]["seen"])
            self._probe_saved = True
        return result
    route.Coordination.after_record = resumed


def dispatch(code, arm, cap, dest):
    import route
    tr = route.tr
    temp = int(os.environ["CELL_AMBIENT_C"])
    install(tr, temp)
    neutral = os.environ.get("AMBIENT_NEUTRAL") == "1"
    if neutral and (temp == 35 and os.environ.get("USE_PRIOR_NEUTRAL") == "1"):
        return previous.dispatch(code, arm, cap, dest)
    if neutral:
        reg = HERE/"config/ambient_physics_fixture"
        flow = tr.m.RUN[0].Flow("LL", temp, f"NEUTRAL_LL_T{temp}", reg)
        path = reg/"inputs/neutral.csv"
        obj = dict(id="NEUTRAL", case=f"NEUTRAL_LL_T{temp}", word="LL", ambient=temp,
                   horizon_ticks=flow.p.horizon, requests=len(flow.p.req), input=path.name,
                   input_sha256=sha256(path.read_bytes()).hexdigest(), windows=flow.windows)
        tr.m.u2.REG = tr.m.RUN[0].REG = reg
        tr.m.u2.CASES = [obj]
        tr.f.ORIGIN = float(os.environ["CELL_START"])
        observe(tr, dest, temp)
    else:
        tr.m.u2.CASES = [variant(o, temp) if o["id"] == code else o for o in tr.m.u2.CASES]
    return previous.dispatch(code, arm, cap, dest)


def one(case, temp, arm, rep, order, dest, core, neutral=False, regression=False):
    control = common.unit.control
    os.sched_setaffinity(0, {core})
    control.subreaper()
    start_cpu = control.spent()
    extra = {"CELL_AMBIENT_C": str(temp)}
    if neutral:
        extra["AMBIENT_NEUTRAL"] = "1"
    if regression:
        extra.update(NEUTRAL_GATE="1", USE_PRIOR_NEUTRAL="1")
    cap = CAPS[arm]
    receipt = control.monitored(dest, [case, arm, str(cap), str(dest)], cap, float("inf"), extra)
    receipt.update(case=case, arm=arm, rep=rep, order=order, temperature=temp,
                   cpu_s=control.spent()-start_cpu, input_sha256=(sha256((HERE/"config/ambient_physics_fixture/inputs/neutral.csv").read_bytes()).hexdigest() if neutral else INPUTS[case]))
    control.save(dest/"receipt.json", receipt)
    return receipt


def gate(temp, arm, core, root, regression=False):
    path = root/f"T{temp}/NEUTRAL/r1-{arm}"
    receipt = one("NEUTRAL", temp, arm, 1, 1, path, core, neutral=True, regression=regression)
    assert receipt["reason"] in ("natural", "wall"), (receipt,(path/"stderr.log").read_text()[-3000:])
    certificates = {s: [e for e in records(path/(s+".jsonl")) if e["event"]=="certificate"]
                    for s in ("search","early","refine")}
    stamped = {(d["stream"], d["logged_t"], d["plan"]):d["t"] for d in records(path/"delivery.jsonl")}
    def delivered(stream):
        return [e for e in certificates[stream] if e["point"]["status"]=="SAFE" and
                stamped.get((stream,e["t"],e["point"]["plan"]), float("inf"))<=CAPS[arm]]
    import numpy as np
    first = delivered("search")[0]
    last = delivered("refine")
    assert last and all(e["stage"].endswith("/direct") for e in last)
    if arm == "Ch4":
        pause = records(path/"pause.jsonl")
        assert [r["event"] for r in pause] == ["start","resume"]
        assert pause[0]["search_delivery_s"] <= 14 and pause[0]["until"]-pause[0]["start_s"] <= 3+1e-8
        assert pause[0]["pid"] == pause[-1]["pid"] and abs(pause[-1]["search_deadline"]-17) < 1e-8
        assert 1+sum(e["event"]=="map_start" for e in records(path/"refine.jsonl")) <= 4
        assert delivered("early") and any(e["t"]>pause[-1]["t"] for e in certificates["search"])
    else:
        assert not records(path/"pause.jsonl") and not certificates["early"]
    audit = records(path/"physics.jsonl") + [e for e in records(path/"refine.jsonl") if e["event"]=="handoff"]
    expected = read_json(HERE/"config/ambient_physics.json")["temperatures"][str(temp)]["initial_C"]
    for s in certificates:
        for e in delivered(s):
            base = "search/physical" if s=="search" else e["stage"]
            proof = path/base/"evidence"/f"NEUTRAL_LL_T{temp}"/e["point"]["plan"]
            with np.load(proof/"trace.npz",allow_pickle=False) as data:
                assert np.array_equal(data["events"][0,14:18], expected)
            assert sha256((proof/"plan.json").read_bytes().strip()).hexdigest() == e["point"]["plan"]
    if not regression:
        assert any(e["event"]=="quota" and e["arm"]==("B" if arm=="Ch4" else "A") for e in audit)
        assert all(e["ambient"] == temp and e["initial"] == expected for e in audit if e["event"]=="handoff")
        assert any(e.get("folder","").startswith("map") for e in audit), audit
        if arm=="Ch4":
            assert any(e.get("folder")=="early/handoff" and e["pid"]!=pause[0]["pid"] for e in audit)
            assert any(e["event"]=="resume" and e["pid"]==pause[0]["pid"] for e in audit)
    return dict(first=first["point"], receipt=receipt, raw_bytes=previous.bytes_used(path),
                delivered={s: len(delivered(s)) for s in certificates}, bindings=audit,
                maps=[e for e in records(path/"refine.jsonl") if e["event"] in ("map_start","map_end")])


def lane(index, core, base, reserve):
    case = CASES[index]["id"]
    for rep in (1,2,3):
        direction = -1 if rep==2 else 1
        for offset in range(9):
            j = (index+2*(rep-1)+direction*offset)%9
            temp = TEMPS[j//3]
            arm = ARMS[(j%3+j//3)%3]
            if shutil.disk_usage(MOUNT).free < PAD+reserve:
                return
            dest = base/f"T{temp}"/case/f"r{rep}-{arm}"
            receipt = one(case,temp,arm,rep,9*(rep-1)+offset+1,dest,core)
            print(case,temp,rep,arm,receipt["reason"],round(receipt["wall"],2),flush=True)
            if receipt["reason"] not in ("natural","wall"):
                return


def collect(base, case, temp, output):
    archive.OUT = output/f"T{temp}"
    archive.collect_case(base/f"T{temp}", variant(case,temp))
    audit = archive.OUT/"audit"/(case["id"]+".json")
    rows = read_json(audit)
    dest = base/f"T{temp}"/case["id"]
    for row in rows["cells"]:
        rc = read_json(dest/f"r{row['rep']}-{row['arm']}"/"receipt.json")
        assert rc["temperature"]==temp
        assert rc["input_sha256"]==case["input_sha256"] or (case["id"]=="NEUTRAL" and rc["input_sha256"] is None)
        audit_path = archive.OUT/"audit"/case["id"]/f"r{row['rep']}-{row['arm']}.json"
        detail = read_json(audit_path)
        assert detail["receipt"] == rc
        if rc["reason"] not in ("natural", "wall"):
            row.update(outcome="execution integrity failure", safe=0)
    for row in rows["stage_ledger"]:
        folder = dest/f"r{row['rep']}-{row['arm']}"
        early = records(folder/"early.jsonl")
        pause = records(folder/"pause.jsonl")
        original = next((r for r in rows["certificates"] if pause and r["arm"]==row["arm"]
                         and r["rep"]==row["rep"] and r["plan"]==pause[0]["seed"] and
                         r["stream"]=="search"), None)
        candidates = [r for r in rows["certificates"] if r["arm"]==row["arm"] and
                      r["rep"]==row["rep"] and r["stream"]=="early" and r["status"]=="SAFE"
                      and r["eligible"]]
        best = min(candidates,key=lambda r:r["hi"],default=None)
        row.update(early_completed=any(e["event"]=="stage_end" for e in early),
                   early_elapsed_s=pause[-1].get("elapsed_s") if pause else None,
                   direct_saving_J=max(0.,original["J"]-best["J"]) if original and best else None)
    for typ in archive.FILES:
        for row in rows[typ]:
            row["temperature"] = temp
    if any(r["stop"] not in ("natural","wall") for r in rows["cells"]):
        for row in rows["unstarted"]:
            row["reason"]="preceding run integrity failure or disk reserve"
    dump(audit, rows)
    return audit,archive.OUT/"evidence"/(case["id"]+".tar.gz")


def archive_batch(base, cases, runtime, output, cleanup=True):
    assert base.parent == ROOT/"issued" and base.name.startswith("wave-")
    raw = previous.bytes_used(base)
    before = shutil.disk_usage(MOUNT).free
    start = time.perf_counter()
    paths = [p for case in cases for temp in TEMPS for p in collect(base,case,temp,output)]
    hashes = {p.relative_to(output).as_posix(): sha256(p.read_bytes()).hexdigest() for p in paths}
    assert all(sha256((output/k).read_bytes()).hexdigest()==v for k,v in hashes.items())
    entry = dict(wave=base.name, cases=[o["id"] for o in cases], raw_allocated_bytes=raw,
                 free_before_archive_bytes=before, archive_sha256=hashes,
                 archive_wall_s=time.perf_counter()-start, **runtime)
    marker = output/"audit"/(base.name+".json")
    dump(marker,entry)
    if cleanup:
        shutil.rmtree(base)
    entry.update(cleaned_raw_bytes=raw if cleanup else 0,
                 free_after_cleanup_bytes=shutil.disk_usage(MOUNT).free)
    dump(marker,entry)
    print("archived",base.name,entry["cases"],flush=True)
    return entry


def finish(ledger, remaining, source, prep):
    import formal_data
    output = HERE/"results"
    formal_data.TABLES = output/"tables"
    merged = {k:[] for k in archive.FILES}
    for entry in ledger:
        for case in entry["cases"]:
            for temp in TEMPS:
                rows = read_json(output/f"T{temp}/audit/{case}.json")
                for k in merged:
                    merged[k].extend(rows[k])
    merged["unstarted"].extend(dict(case=case["id"],temperature=temp,arm=arm,rep=rep,
        reason="insufficient disk reserve") for case in remaining for temp in TEMPS
        for arm in ARMS for rep in (1,2,3))
    keys = [(r["case"],r["temperature"],r["arm"],r["rep"]) for r in merged["cells"]+merged["unstarted"]]
    assert len(keys)==len(set(keys))==324
    for k,rows in merged.items():
        table(k,rows,("case","temperature","arm","rep","reason"))
    total = sum(p.stat().st_size for p in output.rglob("*") if p.is_file())
    dump(output/"storage_ledger.json",dict(waves=ledger,nominal_core_seconds=10800,registered=324,
        started=len(merged["cells"]),unstarted=len(merged["unstarted"]),source=source,
        preparation_cpu_s=prep,archive_bytes_before_figures=total,
        raw_peak_bytes=max((r["raw_allocated_bytes"] for r in ledger),default=0),
        cleaned_raw_bytes=sum(r["cleaned_raw_bytes"] for r in ledger)))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action",choices=("preflight","formal"))
    parser.add_argument("--freeze")
    opt = parser.parse_args()
    assert read_json(HERE/"config/ambient_physics.json")["passed"]
    allowed = os.sched_getaffinity(0)
    cores = common.cores()[:4]
    assert len(cores)==4 and shutil.disk_usage(MOUNT).free>PAD and shutil.disk_usage(ROOT.parent).free>PAD
    ROOT.mkdir(exist_ok=True)
    if opt.action=="formal":
        for filename in ("source_audit.json","hot_preflight.json","archive_preflight.json"):
            assert read_json(HERE/"config"/filename)["passed"]
        proof = read_json(HERE/"config/admission.json")
        assert proof["passed"] and proof["cores"]==cores and proof["inputs"]==INPUTS
        assert opt.freeze
        for name in ("run.py","run.sh","ambient_physics.py","PROTOCOL.md","config/admission.json",
                     "config/ambient_physics.json","config/hot_preflight.json","config/archive_preflight.json",
                     "config/source_audit.json"):
            path = HERE/name
            rel = path.relative_to(HERE.parents[1]).as_posix()
            assert subprocess.check_output(["git","-C",str(HERE.parents[1]),"show",f"{opt.freeze}:{rel}"])==path.read_bytes(),name
        work = ROOT/"issued"
    else:
        work = ROOT/f"preflight-{time.time_ns()}"
    work.mkdir(exist_ok=False)
    start = time.perf_counter()
    assert common.prepare(work,cores)==CASES
    common.unit.warm.control.ROOT = work
    common.unit.tr = __import__("route").tr
    common.unit.tr.main = dispatch
    assert all(sha256((REG/"inputs"/o["input"]).read_bytes()).hexdigest()==INPUTS[o["id"]] for o in CASES)
    os.sched_setaffinity(0,allowed)
    control = common.unit.control
    prep = control.spent()
    if opt.action=="preflight":
        results = {}
        inputs = [(temp,arm,False) for temp in TEMPS for arm in ARMS]+[(35,"Ch4",True)]
        for i in range(0,len(inputs),len(cores)):
            with ProcessPoolExecutor(len(cores),mp_context=common.FORK) as pool:
                jobs = [(temp,arm,old,pool.submit(gate,temp,arm,core,work/("original" if old else "live"),old))
                        for (temp,arm,old),core in zip(inputs[i:i+len(cores)],cores)]
                for t,a,old,job in jobs:
                    results["original" if old else f"{t}-{a}"] = job.result()
                    print("admitted",t,a,"original" if old else "ambient",flush=True)
        assert results["original"]["first"]==results["35-Ch4"]["first"]
        estimate = max(r["raw_bytes"] for r in results.values())*27*3
        width = min(len(cores),(min(shutil.disk_usage(MOUNT).free,shutil.disk_usage(ROOT).free)-PAD)//estimate)
        assert width>=1
        dump(HERE/"config/admission.json",dict(passed=True,cores=cores,wave_size=width,
            estimated_bytes_per_flow=estimate,cells=results,root=str(work),
            host_free_bytes=shutil.disk_usage(MOUNT).free,inputs=INPUTS,
            wall_s=time.perf_counter()-start,cpu_s=control.spent()))
        return
    reserve = proof["estimated_bytes_per_flow"]
    width = proof["wave_size"]
    ledger = []
    for i in range(0,len(CASES),width):
        cases = CASES[i:i+width]
        free = shutil.disk_usage(MOUNT).free
        if min(free,shutil.disk_usage(ROOT).free)<PAD+len(cases)*reserve:
            return finish(ledger,CASES[i:],opt.freeze,prep)
        base = work/f"wave-{i//width+1:02d}"
        base.mkdir()
        begin = time.perf_counter()
        cpu = control.spent()
        samples = [free]
        with ProcessPoolExecutor(len(cases),mp_context=common.FORK) as pool:
            pending = {pool.submit(lane,i+j,cores[j],base,reserve//27) for j in range(len(cases))}
            while pending:
                done,pending = wait(pending,timeout=3)
                samples.append(shutil.disk_usage(MOUNT).free)
                for job in done:
                    job.result()
        runtime = dict(cpu_s=control.spent()-cpu,wall_s=time.perf_counter()-begin,
                       free_at_start_bytes=free,minimum_host_free_bytes=min(samples),space_samples=len(samples))
        ledger.append(archive_batch(base,cases,runtime,HERE/"results"))
    finish(ledger,[],opt.freeze,prep)


if __name__=="__main__":
    main()
