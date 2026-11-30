"""Run the three published algorithms with only the registered request composition changed."""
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

from registered import HERE, REG, LEVELS, FORMAL, REGISTRATION, verify_reference
from registered import read_csv
from mix_adapter import bound, expected_counts
import mix_gate

PRIOR = HERE.parent / "ch4_formal_efficiency_evaluation"


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


previous = load("efficiency_runner", PRIOR / "run.py")
common = previous.common
from formal_data import CASES, dump, read_json, records, table
from restore import read_archive, restore

archive = load("efficiency_archive", PRIOR / "archive_light.py")
ARMS = ("Ch4", "Ch3-20", "Ch3-60")
CAPS = {arm: previous.CAPS[arm] for arm in ARMS}
ROOT, MOUNT, PAD = previous.ROOT, previous.MOUNT, previous.PAD
INPUTS = {f"A{o['mix_pct']}/{o['id']}": o["input_sha256"] for o in FORMAL}
archive.REG = REG
archive.ARMS = ARMS
archive.PLOTS = {"N02", "N08", "N12"}


def observe(tr, target, obj, rows):
    import route
    wanted = obj["input_sha256"]
    native = tr.m.build
    def checked(unit, folder):
        eng, flow = native(unit, folder)
        assert unit == obj and eng.p.req == flow.p.req == rows
        assert eng.p.ta == flow.p.ta == 35
        tr.f.log(target/"physics.jsonl","handoff",folder=str(folder.relative_to(target)),
                 pid=os.getpid(), mix_pct=obj["mix_pct"], requests=len(rows), input_sha256=wanted,
                 initial=flow.p.initial.tolist(),horizon=flow.p.horizon)
        return eng, flow
    tr.m.build = checked
    native_make = tr.make
    def make(expand, arm, *args, **kwargs):
        step = native_make(expand,arm,*args,**kwargs)
        expected = expected_counts(obj["word"],obj["mix_pct"])
        seen = set()
        def expansion(flow, j, *args, **kwargs):
            if j not in seen:
                from simplified import window_types
                _,na,nb = window_types(flow,j)
                assert (na,nb)==expected[j] and flow.p.req==rows
                tr.f.log(target/"physics.jsonl","quota",arm=arm,window=j,A=na,B=nb,
                         mix_pct=obj["mix_pct"],input_sha256=wanted)
                seen.add(j)
            return step(flow,j,*args,**kwargs)
        return expansion
    tr.make = make
    after = route.Coordination.after_record
    def resumed(self, *args):
        result = after(self, *args)
        if not self.first_seen or getattr(self,"_probe_saved",False):
            return result
        pause = records(target/"pause.jsonl")
        if len(pause)==2:
            api = tr.m.RUN[0]
            assert self.obj==obj and tr.m.build is checked
            assert api.e.p1.Problem.__init__.__globals__["requests"](obj["case"])==rows
            tr.f.log(target/"physics.jsonl","resume",pid=os.getpid(),mix_pct=obj["mix_pct"],
                     input_sha256=wanted,requests=len(rows),seen=pause[-1]["seen"])
            self._probe_saved = True
        return result
    route.Coordination.after_record = resumed


def dispatch(code, arm, cap, dest):
    import route
    tr = route.tr
    pct = int(os.environ["CELL_MIX_PCT"])
    obj = REGISTRATION[code,pct]
    if code=="NEUTRAL" and pct==0 and os.environ.get("USE_PRIOR_NEUTRAL")=="1":
        return previous.dispatch(code,arm,cap,dest)
    with bound(tr,obj,REG) as rows:
        if code=="NEUTRAL":
            tr.f.ORIGIN=float(os.environ["CELL_START"])
            observe(tr,dest,obj,rows)
        previous.dispatch(code,arm,cap,dest)

def one(case, pct, arm, rep, order, dest, core, regression=False):
    control = common.unit.control
    os.sched_setaffinity(0, {core})
    control.subreaper()
    start_cpu = control.spent()
    extra = {"CELL_MIX_PCT": str(pct)}
    if regression:
        extra.update(NEUTRAL_GATE="1", USE_PRIOR_NEUTRAL="1")
    cap = CAPS[arm]
    receipt = control.monitored(dest, [case, arm, str(cap), str(dest)], cap, float("inf"), extra)
    receipt.update(case=case, arm=arm, rep=rep, order=order, mix_pct=pct,
                   cpu_s=control.spent()-start_cpu, input_sha256=REGISTRATION[case,pct]["input_sha256"])
    control.save(dest/"receipt.json", receipt)
    return receipt


def gate(pct, arm, core, root, regression=False):
    obj = REGISTRATION["NEUTRAL",pct]
    path = root/f"A{pct}/NEUTRAL/r1-{arm}"
    receipt = one("NEUTRAL", pct, arm, 1, 1, path, core, regression=regression)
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
    expected = read_json(REG.parent/"config/mix_physics.json")["levels"][str(pct)]["initial_C"]
    for s in certificates:
        for e in delivered(s):
            base = "search/physical" if s=="search" else e["stage"]
            proof = path/base/"evidence"/obj["case"]/e["point"]["plan"]
            with np.load(proof/"trace.npz",allow_pickle=False) as data:
                assert np.array_equal(data["events"][0,14:18], expected)
            raw=(proof/"plan.json").read_bytes()
            assert sha256(raw.strip()).hexdigest()==e["point"]["plan"] and len(read_json(proof/"plan.json")["rows"])==3*obj["requests"]
    if not regression:
        assert any(e["event"]=="quota" and e["arm"]==("B" if arm=="Ch4" else "A") for e in audit)
        assert all(e["mix_pct"] == pct and e["initial"] == expected and e["requests"]==obj["requests"]
                   and e["input_sha256"]==obj["input_sha256"] for e in audit if e["event"]=="handoff")
        assert any(e.get("folder","").startswith("map") for e in audit), audit
        if arm=="Ch4":
            assert any(e.get("folder")=="early/handoff" and e["pid"]!=pause[0]["pid"] for e in audit)
            assert any(e["event"]=="resume" and e["pid"]==pause[0]["pid"] for e in audit)
    return dict(first=first["point"],receipt=receipt,input_sha256=obj["input_sha256"],requests=obj["requests"],
                raw_bytes=previous.bytes_used(path),
                delivered={s: len(delivered(s)) for s in certificates}, bindings=audit,
                maps=[e for e in records(path/"refine.jsonl") if e["event"] in ("map_start","map_end")])


def lane(index, core, base, reserve):
    case = CASES[index]["id"]
    for block in range(3):
        rep=(index+block)%3+1
        direction = -1 if rep==2 else 1
        for offset in range(9):
            j = (index+2*(rep-1)+direction*offset)%9
            pct = LEVELS[j//3]
            arm = ARMS[(j%3+j//3)%3]
            if shutil.disk_usage(MOUNT).free < PAD+reserve:
                return
            dest = base/f"A{pct}"/case/f"r{rep}-{arm}"
            receipt = one(case,pct,arm,rep,9*block+offset+1,dest,core)
            print(case,pct,rep,arm,receipt["reason"],round(receipt["wall"],2),flush=True)
            if receipt["reason"] not in ("natural","wall"):
                return


def collect(base, case, pct, output):
    archive.OUT = output/f"A{pct}"
    obj = REGISTRATION[case["id"],pct]
    archive.collect_case(base/f"A{pct}",obj)
    audit = archive.OUT/"audit"/(case["id"]+".json")
    rows = read_json(audit)
    dest = base/f"A{pct}"/case["id"]
    for row in rows["cells"]:
        rc = read_json(dest/f"r{row['rep']}-{row['arm']}"/"receipt.json")
        assert rc["mix_pct"]==pct and rc["input_sha256"]==obj["input_sha256"]
        audit_path = archive.OUT/"audit"/case["id"]/f"r{row['rep']}-{row['arm']}.json"
        detail = read_json(audit_path)
        assert detail["receipt"] == rc
        if rc["reason"] not in ("natural", "wall"):
            row.update(outcome="execution integrity failure",safe=0)
        if not row["safe"]:
            path=dest/f"r{row['rep']}-{row['arm']}"
            logs=records(path/"search.jsonl")
            matching=[r for r in rows["certificates"] if r["arm"]==row["arm"] and r["rep"]==row["rep"]]
            row["failure_detail"]=(
                "execution fault" if rc["reason"] not in ("natural","wall") else
                "safe certificate missed delivery cutoff" if any(r["status"]=="SAFE" for r in matching) else
                "certified thermal rejection" if any(r["eligible"] and r["status"]=="HOT" for r in matching) else
                "other physical rejection" if any(r["eligible"] for r in matching) else
                "no certificate before cutoff" if any(e.get("task")=="search_cert" for e in logs) else
                "search ended without constructing a terminal schedule" if rc["reason"]=="natural" else
                "no terminal schedule before wall time")
            row["last_search_event"]=logs[-1]["event"] if logs else None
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
        counts=folder/"counts.bin"
        if counts.is_file():
            from struct import unpack
            row.update(dict(zip(("quota_groups","quota_slots","quota_checks","quota_propagations"),
                                unpack("4q",counts.read_bytes()),strict=True)))
        row.update(early_completed=any(e["event"]=="stage_end" for e in early),
                   early_elapsed_s=pause[-1].get("elapsed_s") if pause else None,
                   direct_saving_J=max(0.,original["J"]-best["J"]) if original and best else None)
    for typ in archive.FILES:
        for row in rows[typ]:
            row["mix_pct"] = pct
            row["requests"] = obj["requests"]
    if any(r["stop"] not in ("natural","wall") for r in rows["cells"]):
        for row in rows["unstarted"]:
            row["reason"]="preceding run integrity failure or disk reserve"
    dump(audit, rows)
    witness = archive.OUT/"evidence"/(case["id"]+".tar.gz")
    return audit,witness


def archive_batch(base, cases, runtime, output, cleanup=True):
    assert base.parent == ROOT/"issued" and base.name.startswith("wave-")
    raw = previous.bytes_used(base)
    before = shutil.disk_usage(MOUNT).free
    start = time.perf_counter()
    paths = [p for case in cases for pct in LEVELS for p in collect(base,case,pct,output)]
    restored = {}
    for pct in LEVELS:
        for case in cases:
            c=case["id"]
            audit=output/f"A{pct}"/"audit"/f"{c}.json"
            rows=read_json(audit)
            data=read_archive(output/f"A{pct}"/"evidence"/f"{c}.tar.gz")
            points=rows["steps"]+rows["certificates"]
            row=next((r for r in points if f"plans/{r['plan']}.json" in data and
                      f"certificates/{r['certificate_sha256']}.json" in data),None)
            if row:
                restore(data,row,REGISTRATION[c,pct])
                restored[str(pct)]=dict(case=c, plan=row["plan"],status=row["status"],trace_sha256=row["trace_sha256"])
                break
    hashes = {p.relative_to(output).as_posix(): sha256(p.read_bytes()).hexdigest() for p in paths}
    assert all(sha256((output/k).read_bytes()).hexdigest()==v for k,v in hashes.items())
    entry = dict(wave=base.name, cases=[o["id"] for o in cases], raw_allocated_bytes=raw,
                 free_before_archive_bytes=before, archive_sha256=hashes,
                 restored=restored,archive_wall_s=time.perf_counter()-start, **runtime)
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
            for pct in LEVELS:
                rows = read_json(output/f"A{pct}/audit/{case}.json")
                for k in merged:
                    merged[k].extend(rows[k])
    merged["unstarted"].extend(dict(case=case["id"],mix_pct=pct,arm=arm,rep=rep,
        reason="insufficient disk reserve") for case in remaining for pct in LEVELS
        for arm in ARMS for rep in (1,2,3))
    keys = [(r["case"],r["mix_pct"],r["arm"],r["rep"]) for r in merged["cells"]+merged["unstarted"]]
    assert len(keys)==len(set(keys))==324
    for k,rows in merged.items():
        table(k,rows,("case","mix_pct","arm","rep","reason"))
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
    assert verify_reference()
    allowed = os.sched_getaffinity(0)
    cores = common.cores()[:4]
    assert len(cores)==4 and shutil.disk_usage(MOUNT).free>PAD and shutil.disk_usage(ROOT.parent).free>PAD and shutil.disk_usage(HERE.parents[1]/".git/objects").free>PAD
    ROOT.mkdir(exist_ok=True)
    if opt.action=="formal":
        for filename in ("source_audit.json","hot_preflight.json","archive_preflight.json","input_audit.json"):
            assert read_json(HERE/"config"/filename)["passed"]
        proof = read_json(HERE/"config/admission.json")
        assert proof["passed"] and proof["cores"]==cores and proof["inputs"]==INPUTS
        assert opt.freeze
        for name in ("run.py","run.sh","registered.py","restore.py","PROTOCOL.md","config/admission.json",
                     "config/references.json","config/input_audit.json","config/hot_preflight.json",
                     "config/archive_preflight.json","config/source_audit.json"):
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
    assert len(INPUTS)==36
    os.sched_setaffinity(0,allowed)
    control = common.unit.control
    prep = control.spent()
    if opt.action=="preflight":
        results = {}
        frozen = read_json(REG.parent/"config/mix_input_gate.json")
        historical = {r["case"]:r for r in frozen["cases"]}
        tr=common.unit.tr
        checked = []
        for obj in FORMAL:
            row=mix_gate.constructor_check(tr,obj,REG,work/"constructors"/obj["case"])
            assert row==historical[obj["case"]],obj["case"]
            checked.append(row)
        native=mix_gate.regression(tr,REGISTRATION["NEUTRAL",0],REG,work/"comparison")
        durations={(r["stage"],r["domain"],int(r["opp_index"])):int(r["duration_ticks"])
                   for r in read_csv(REG.parent/"config/diagnostic_profiles.csv")}
        domains={2:"gpu",3:"npu"}
        from fractions import Fraction
        profiles={(r["stage"],r["domain"],int(r["opp_index"])):tuple(
                   Fraction(r[k]) for k in ("idle_W","idle_slope","busy_W","busy_slope"))
                  for r in read_csv(REG.parent/"config/diagnostic_profiles.csv")}
        for ratio in LEVELS:
            neutral=REGISTRATION["NEUTRAL",ratio]
            with bound(tr,neutral,REG) as requests:
                _,flow=tr.m.build(neutral,work/"profiles"/neutral["case"])
                for i,row in enumerate(requests):
                    key=row["kind"]+".main"
                    for unit,opp in flow.p.options[3*i+1]:
                        lookup=key,domains[unit],opp
                        assert flow.p.dur(3*i+1,unit,opp)==durations[lookup],lookup
                        assert profiles[lookup]==flow.p.exact[key,unit,opp],lookup
        assert native==frozen["candidate_regression"]
        dump(HERE/"config/input_audit.json",dict(passed=True,rows=checked,standard_candidate_regression=native,
             verified_csvs=len(FORMAL),profiles_checked=True,reference_runtime_comparison=read_json(REG.parent/"config/mix_runtime.json")["comparison"]))
        inputs = [(pct,arm,False) for pct in LEVELS for arm in ARMS]+[(0,"Ch4",False),(0,"Ch4",True)]
        for i in range(0,len(inputs),len(cores)):
            with ProcessPoolExecutor(len(cores),mp_context=common.FORK) as pool:
                jobs = [(pct,arm,old,pool.submit(gate,pct,arm,core,work/("original" if old else "live"),old))
                        for (pct,arm,old),core in zip(inputs[i:i+len(cores)],cores)]
                for t,a,old,job in jobs:
                    results["original" if old else f"{t}-{a}"] = job.result()
                    print("admitted",t,a,"original" if old else "registered",flush=True)
        assert results["original"]["first"]==results["0-Ch4"]["first"]
        estimate = max(r["raw_bytes"] for r in results.values())*27*3
        width = min(len(cores),(min(shutil.disk_usage(MOUNT).free,shutil.disk_usage(ROOT).free)-PAD)//estimate)
        assert width>=1
        dump(HERE/"config/admission.json",dict(passed=True,cores=cores,wave_size=width,
            estimated_bytes_per_flow=estimate,cells=results,root=str(work),
            host_free_bytes=shutil.disk_usage(MOUNT).free,wsl_free_bytes=shutil.disk_usage(ROOT).free,
            git_disk_free_bytes=shutil.disk_usage(HERE.parents[1]/".git/objects").free,inputs=INPUTS,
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
                       free_at_start_bytes=free,minimum_host_free_bytes=min(samples),space_samples=len(samples),
                       wsl_free_bytes_before_archive=shutil.disk_usage(ROOT).free,
                       git_disk_free_bytes_before_archive=shutil.disk_usage(HERE.parents[1]/".git/objects").free)
        ledger.append(archive_batch(base,cases,runtime,HERE/"results"))
    finish(ledger,[],opt.freeze,prep)


if __name__=="__main__":
    main()
