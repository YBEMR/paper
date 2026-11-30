"""Issue and archive the four published ablation entry points on one delivery clock."""
import argparse
from concurrent.futures import ProcessPoolExecutor, wait
from hashlib import sha256
import importlib.util
import inspect
import os
from pathlib import Path
import shutil
from struct import unpack
import subprocess
import sys
import tempfile
import time

HERE=Path(__file__).resolve().parent
PRIOR=HERE.parent/"ch4_formal_efficiency_evaluation"


def load(name,path):
    spec=importlib.util.spec_from_file_location(name,path)
    result=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


previous=load("efficiency_runner",PRIOR/"run.py")
common=previous.common
from formal_data import CASES, REG, dump, records, read_json, table

archive=load("efficiency_archive",PRIOR/"archive_light.py")
restore_tool=load("ambient_restore",HERE.parent/"ch4_formal_ambient_evaluation/restore.py")
ARMS=("A","B","C","R")
CAPS={"A":20,"B":20,"C":20,"R":60}
INPUTS={r["id"]:r["input_sha256"] for r in CASES}
ROOT,MOUNT,PAD=previous.ROOT,previous.MOUNT,previous.PAD
OUT=HERE/"results"
archive.ARMS=ARMS
archive.CHAPTERS=set(ARMS)
archive.PLOTS={"N02","N08","N12"}
source=inspect.getsource(archive.collect_case)
for old,new in (('arm=="Ch3-60"','arm=="R"'),
                ('if improving or witness:','if improving or witness or s=="early":'),
                ('row=dict(**meta,t=t,logged_t=e["t"],stream=s,stage=stage,plan=key,J=p["J"],',
                 'row=dict(**meta,t=t,logged_t=e["t"],stream=s,stage=stage,plan=key,J=p["J"],'
                 'mapping_sha256=digest(json.dumps([v[0] for v in json.loads(plan)["rows"][1::3]],'
                 'separators=(",",":")).encode()),')):
    assert source.count(old)==1
    source=source.replace(old,new)
exec(compile(source,"<shared four-arm archive retaining the early output>","exec"),archive.__dict__)


def observe(tr,dest):
    import route
    native_make=tr.make
    def make(expand,arm,mode,*args):
        dump(dest/"quota_binding.json",dict(actual_quota=arm,mode=mode,
             expansion_source=sha256(inspect.getsource(expand).encode()).hexdigest()))
        return native_make(expand,arm,mode,*args)
    tr.make=make
    native_coord=route.Coordination.install
    def install(coordinator):
        dump(dest/"coordinator_binding.json",dict(installed=True,input_sha256=coordinator.obj["input_sha256"]))
        return native_coord(coordinator)
    route.Coordination.install=install


def dispatch(code,arm,cap,dest):
    import route
    if os.environ.get("EARLY_FIXTURE"):
        return common.unit.independent.early.dispatch(code,arm,cap,dest)
    assert cap==CAPS[arm]
    f=route.tr.f
    original=f.log
    def confirmed(path,event,**kw):
        if event!="certificate" or path.name not in ("search.jsonl","early.jsonl","refine.jsonl"):
            return original(path,event,**kw)
        with path.open("ab",buffering=0) as stream:
            t=f.T()-f.ORIGIN
            stream.write(f.raw(dict(t=t,event=event,**kw))+b"\n")
        delivered=f.T()-f.ORIGIN
        with (dest/"delivery.jsonl").open("ab",buffering=0) as stream:
            stream.write(f.raw(dict(stream=path.stem,plan=kw["point"]["plan"],logged_t=t,t=delivered))+b"\n")
    f.log=confirmed
    if code=="NEUTRAL":
        assert os.environ.get("NEUTRAL_GATE")=="1"
        observe(route.tr,dest)
        common.unit.REFS={a:a for a in ARMS}
        return common.unit.dispatch(code,arm,cap,dest)
    return common.unit.independent.dispatch(code,arm,cap,dest)


def one(case,arm,rep,order,dest,core,neutral=False):
    control=common.unit.control
    os.sched_setaffinity(0,{core})
    control.subreaper()
    before=control.spent()
    cap=CAPS[arm]
    receipt=control.monitored(dest,[case,arm,str(cap),str(dest)],cap,float("inf"),
                              {"NEUTRAL_GATE":"1"} if neutral else None)
    digest=sha256((dest/"registration/inputs/test.csv").read_bytes()).hexdigest() if neutral else INPUTS[case]
    receipt.update(case=case,arm=arm,rep=rep,order=order,cpu_s=control.spent()-before,input_sha256=digest)
    control.save(dest/"receipt.json",receipt)
    return receipt


def gate(arm,core,folder):
    import route
    import numpy as np
    r=one("NEUTRAL",arm,1,1,folder,core,True)
    assert r["reason"] in ("natural","wall"),(r,(folder/"stderr.log").read_text()[-2200:])
    quota=read_json(folder/"quota_binding.json")
    assert quota["actual_quota"]==("B" if arm in ("B","C") else "A") and quota["mode"]=="light"
    coordinator=folder/"coordinator_binding.json"
    assert coordinator.exists()==(arm=="C")
    if coordinator.exists():assert read_json(coordinator)["input_sha256"]==r["input_sha256"]
    streams={k:records(folder/(k+".jsonl")) for k in ("search","early","refine")}
    pause=records(folder/"pause.jsonl")
    first=next(e for e in streams["search"] if e["event"]=="certificate" and e["point"]["status"]=="SAFE")
    direct=[e for e in streams["refine"] if e["event"]=="certificate" and e["point"]["status"]=="SAFE"]
    assert direct and all(e["stage"].endswith("/direct") for e in direct)
    root=folder/"search/physical/evidence/NEUTRAL_LL_T35"
    if arm=="C":
        start,resume=pause
        assert start["event"]=="start" and resume["event"]=="resume"
        assert start["seed"]==first["point"]["plan"] and start["pid"]==resume["pid"]
        assert start["seen"]==resume["seen"] and abs(resume["search_deadline"]-17)<1e-8
        assert start["search_delivery_s"]<=14 and start["until"]-start["start_s"]<=3+1e-8
        assert any(e["t"]>resume["t"] and e["event"]=="certificate" for e in streams["search"])
        assert any(e["event"]=="certificate" and e["point"]["status"]=="SAFE" for e in streams["early"])
        ids=[route.online.v2.identity(read_json(root/e["seed"]/"plan.json"))
             for e in streams["refine"] if e["event"]=="map_start"]
        used=route.online.v2.identity(read_json(root/start["seed"]/"plan.json"))
        assert len(set(ids+[used]))==1+len(ids)<=4
    else:
        assert not pause and not streams["early"]
    stamps={(e["stream"],e["logged_t"],e["plan"]):e["t"] for e in records(folder/"delivery.jsonl")}
    for stage,events in streams.items():
        for e in events:
            if e["event"]!="certificate":
                continue
            assert stamps[stage,e["t"],e["point"]["plan"]]>=e["t"]
            path=root if stage=="search" else folder/e["stage"]/"evidence/NEUTRAL_LL_T35"
            plan,cert,trace,_=archive.checked(path/e["point"]["plan"],e["point"],dict(requests=120,horizon_ticks=23010))
    return dict(receipt=r,quota=quota,coordinator=coordinator.exists(),first=first["point"],pause=pause,
                raw_bytes=previous.bytes_used(folder))


def legacy(work):
    import route
    early=common.unit.independent.early
    before=early.ROOT
    try:
        early.ROOT=work/"legacy"
        code=inspect.getsource(early.check_gate)
        old='resume["search_deadline"]==17'
        assert code.count(old)==1
        context=dict(early.__dict__)
        exec(compile(code.replace(old,'abs(resume["search_deadline"]-17)<1e-8'),
                     "<frozen anomaly gate with numerical clock tolerance>","exec"),context)
        context["check_gate"]()
        result=read_json(early.ROOT/"admission.json")
    finally:
        early.ROOT=before
    assert result["passed"]
    result["fixture_source_sha256"]=sha256(Path(inspect.getsourcefile(early.check_gate)).read_bytes()).hexdigest()
    result["coordinator_source_sha256"]=sha256(Path(inspect.getsourcefile(route.Coordination)).read_bytes()).hexdigest()
    dump(HERE/"config/exception_admission.json",result)


def lane(index,core,base,reserve):
    case=CASES[index]["id"]
    for block in range(3):
        rep=(index+block)%3+1
        for offset in range(4):
            arm=ARMS[(index+rep+(-offset if rep==2 else offset))%4]
            if min(shutil.disk_usage(MOUNT).free,shutil.disk_usage(ROOT).free)<PAD+reserve:
                return
            dest=base/case/f"r{rep}-{arm}"
            r=one(case,arm,rep,4*block+offset+1,dest,core)
            print(case,rep,arm,r["reason"],round(r["wall"],2),flush=True)
            if r["reason"] not in ("natural","wall"):
                return


def collect(base,obj,output):
    archive.OUT=output
    c=obj["id"]
    archive.collect_case(base,obj)
    audit=output/"audit"/f"{c}.json"
    rows=read_json(audit)
    for row in rows["cells"]:
        arm,rep=row["arm"],row["rep"]
        folder=base/c/f"r{rep}-{arm}"
        detailpath=output/"audit"/c/(folder.name+".json")
        detail=read_json(detailpath)
        rc=read_json(folder/"receipt.json")
        assert detail["receipt"]==rc and rc["input_sha256"]==obj["input_sha256"]
        search,early,tail=(records(folder/(k+".jsonl")) for k in ("search","early","refine"))
        pause=detail["pause"]
        cap=min(rc["wall"],rc["bound"])
        assert not pause or arm=="C"
        certs=[p for p in rows["certificates"] if p["arm"]==arm and p["rep"]==rep]
        steps=[p for p in rows["steps"] if p["arm"]==arm and p["rep"]==rep]
        pools=[e for e in search if e["event"]=="end" and e.get("task")=="construct" and e["t"]<=cap]
        layers=records(folder/"layers.jsonl")
        complete=[e for e in layers if e["complete"]]
        selected=[e for e in tail if e["event"]=="end" and e.get("task")=="selection"]
        assert len(selected)<=1
        tail_nominated=selected[0]["seeds"] if selected else []
        tail_starts=sum(e["event"]=="map_start" for e in tail)
        tail_ends=sum(e["event"]=="map_end" for e in tail)
        assert tail_ends<=tail_starts<=len(tail_nominated)
        if pause:
            assert tail_starts+1<=4 and len(tail_nominated)+1<=4
        first=next((e["t"] for e in pools if e["terminals"]>0),None)
        start=pause[0] if pause else None
        end=pause[-1] if pause and pause[-1]["event"]=="resume" else None
        seed=next((e for e in certs if start and e["stream"]=="search" and e["plan"]==start["seed"]),None)
        outputs=[p for p in certs if p["stream"]=="early" and p["eligible"] and p["status"]=="SAFE"]
        post=min(outputs,key=lambda p:p["hi"],default=None)
        stage_done=any(e["event"]=="stage_end" for e in early)
        elapsed=(end["elapsed_s"] if end else min(cap,start["until"])-start["start_s"]) if start else None
        timeout=bool(start and not stage_done and elapsed>=start["until"]-start["start_s"]-.04)
        if rc["reason"] not in ("natural","wall"):
            row.update(safe=0,outcome="execution integrity failure")
        if not row["safe"]:
            beginnings=sum(e["event"]=="begin" and e.get("task")=="search_cert" for e in search)
            issued=[r for r in certs if r["eligible"]]
            row["failure_detail"]=(
                "execution integrity failure" if rc["reason"] not in ("natural","wall") else
                "construction cutoff or empty pool" if first is None else
                "certification cutoff" if beginnings>sum(r["stream"]=="search" for r in issued) else
                "tested candidates classified HOT" if issued and all(r["status"]=="HOT" for r in issued) else
                "other physical rejection or unresolved terminal candidates")
        data=dict(first_complete_pool_s=first,finished_constructs=len(pools),
            full_window_expansions=len(complete),furthest_window=max((e["j"]+1 for e in complete),default=0),
            terminal_candidates=sum(e["terminals"] for e in pools),search_certificates=sum(p["stream"]=="search" for p in certs),
            all_certificates=len(certs),search_kernel_s=sum(e.get("kernel_s",0) for e in search if e["event"]=="certificate"),
            dp_kernel_s=sum(e.get("kernel_s",0) for e in early+tail if e["event"]=="end" and e.get("task")=="dp_cert"),
            early_started=int(bool(start)),early_completed=int(stage_done),early_timeout=int(timeout),early_resumed=int(bool(end)),
            early_elapsed_s=elapsed,early_pre_J=seed["J"] if seed else None,early_post_J=post["J"] if post else None,
            early_post_plan=post["plan"] if post else None,early_pre_plan=seed["plan"] if seed else None,
            early_direct_saving_J=seed["J"]-post["J"] if seed and post else None,
            early_final_incumbent=int(bool(steps and steps[-1]["stream"]=="early")),
            tail_nominated=len(tail_nominated),tail_started=tail_starts,tail_completed=tail_ends,
            hot_nominated=int(bool(selected and selected[0].get("eligible"))),
            hot_started=sum(e["event"]=="map_start" and e["kind"]=="HOT" for e in tail))
        counts=folder/"counts.bin"
        if counts.is_file():
            fields=("quota_groups","quota_slots","quota_checks","quota_propagations")
            data.update(dict(zip(fields,unpack("4q",counts.read_bytes()),strict=True)))
        row.update(data)
        detail.update(search_construct_events=pools,tail_selection=selected,mechanism=data,
                      completed_expansions_by_window={i:sum(l["j"]==i-1 for l in complete)
                          for i in range(1,obj["windows"]+1)})
        dump(detailpath,detail)
    dump(audit,rows)
    return audit,output/"evidence"/f"{c}.tar.gz"


def archive_batch(base,cases,runtime):
    assert base.parent==ROOT/"issued" and base.name.startswith("wave-")
    raw=previous.bytes_used(base)
    free=shutil.disk_usage(MOUNT).free
    begin=time.perf_counter()
    files=[p for case in cases for p in collect(base,case,OUT)]
    hashes={p.relative_to(OUT).as_posix():sha256(p.read_bytes()).hexdigest() for p in files}
    recovered=[]
    for case in cases:
        c=case["id"]
        rows=read_json(OUT/"audit"/f"{c}.json")
        data=restore_tool.read_archive(OUT/"evidence"/f"{c}.tar.gz")
        selected=next((r for r in rows["steps"]+rows["certificates"] if f"plans/{r['plan']}.json" in data
                      and f"certificates/{r['certificate_sha256']}.json" in data),None)
        if selected:
            restore_tool.restore(data,selected,case["word"],35)
            recovered.append(dict(case=c,plan=selected["plan"],status=selected["status"]))
    assert all(sha256((OUT/k).read_bytes()).hexdigest()==v for k,v in hashes.items())
    entry=dict(wave=base.name,cases=[o["id"] for o in cases],raw_allocated_bytes=raw,
               free_before_archive_bytes=free,archive_sha256=hashes,restored=recovered,
               archive_wall_s=time.perf_counter()-begin,**runtime)
    marker=OUT/"audit"/(base.name+".json")
    dump(marker,entry)
    shutil.rmtree(base)
    entry.update(cleaned_raw_bytes=raw,free_after_cleanup_bytes=shutil.disk_usage(MOUNT).free)
    dump(marker,entry)
    print("archived",base.name,entry["cases"],flush=True)
    return entry


def finish(ledger,remaining,source,prep):
    import formal_data
    formal_data.TABLES=OUT/"tables"
    merged={k:[] for k in archive.FILES}
    for entry in ledger:
        for case in entry["cases"]:
            rows=read_json(OUT/"audit"/f"{case}.json")
            for k in merged:
                merged[k].extend(rows[k])
    merged["unstarted"].extend(dict(case=case["id"],arm=a,rep=r,reason="insufficient disk reserve")
        for case in remaining for a in ARMS for r in (1,2,3))
    keys=[(r["case"],r["arm"],r["rep"]) for r in merged["cells"]+merged["unstarted"]]
    assert len(keys)==len(set(keys))==144
    for k,rows in merged.items():
        table(k,rows,("case","arm","rep","reason"))
    dump(OUT/"storage_ledger.json",dict(waves=ledger,nominal_core_seconds=4320,registered=144,
         started=len(merged["cells"]),unstarted=len(merged["unstarted"]),source=source,
         preparation_cpu_s=prep,raw_peak_bytes=max((r["raw_allocated_bytes"] for r in ledger),default=0),
         cleaned_raw_bytes=sum(r["cleaned_raw_bytes"] for r in ledger)))


def preflight(work,cores,start):
    legacy(work)
    folder=work/"admission"
    with ProcessPoolExecutor(4,mp_context=common.FORK) as pool:
        jobs={a:pool.submit(gate,a,core,folder/"NEUTRAL"/f"r1-{a}") for a,core in zip(ARMS,cores)}
        results={a:f.result() for a,f in jobs.items()}
    assert results["B"]["quota"]==results["C"]["quota"] and results["A"]["quota"]==results["R"]["quota"]
    reg=folder/"NEUTRAL/r1-A/registration"
    input_sha=results["A"]["receipt"]["input_sha256"]
    assert {r["receipt"]["input_sha256"] for r in results.values()}=={input_sha}
    obj=dict(id="NEUTRAL",case="NEUTRAL_LL_T35",ambient=35,word="LL",input="test.csv",
             input_sha256=input_sha,horizon_ticks=23010,requests=120,windows=2)
    with tempfile.TemporaryDirectory() as tmp:
        target=Path(tmp)
        archive.REG=reg
        audit,pack=collect(folder,obj,target)
        restored=restore_tool.read_archive(pack)
        rows=read_json(audit)["steps"]
        latest={r["arm"]:r for r in rows}
        assert set(latest)==set(ARMS)
        for row in latest.values():
            restore_tool.restore(restored,row,"LL",35)
        shutil.copyfile(pack,HERE/"config/neutral_evidence.tar.gz")
    estimate=max(r["raw_bytes"] for r in results.values())*12*3
    free=min(shutil.disk_usage(MOUNT).free,shutil.disk_usage(ROOT).free,shutil.disk_usage(HERE.parents[1]/".git/objects").free)
    width=min(4,(free-PAD)//estimate)
    assert width>=1
    dump(HERE/"config/admission.json",dict(passed=True,cores=cores,wave_size=width,estimated_bytes_per_flow=estimate,
        inputs=INPUTS,normal=results,restored_methods=list(latest),host_free_bytes=shutil.disk_usage(MOUNT).free,
        wsl_free_bytes=shutil.disk_usage(ROOT).free,wall_s=time.perf_counter()-start))
    print("All four pathways, the legacy anomaly cases and archive recovery passed",flush=True)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("action",choices=("preflight","formal"))
    p.add_argument("--freeze")
    args=p.parse_args()
    allowed=os.sched_getaffinity(0)
    cores=common.cores()[:4]
    assert len(cores)==4
    ROOT.mkdir(exist_ok=True)
    formal=args.action=="formal"
    if formal:
        assert args.freeze and read_json(HERE/"config/source_audit.json")["passed"]
        proof=read_json(HERE/"config/admission.json")
        assert proof["passed"] and proof["cores"]==cores and proof["inputs"]==INPUTS
        assert read_json(HERE/"config/exception_admission.json")["passed"]
        for name in ("run.py","run.sh","PROTOCOL.md","config/admission.json",
                     "config/exception_admission.json","config/source_audit.json"):
            path=HERE/name
            rel=path.relative_to(HERE.parents[1]).as_posix()
            assert subprocess.check_output(["git","-C",str(HERE.parents[1]),"show",f"{args.freeze}:{rel}"])==path.read_bytes(),name
    work=ROOT/("issued" if formal else f"preflight-{time.time_ns()}")
    work.mkdir(exist_ok=False)
    start=time.perf_counter()
    assert common.prepare(work,cores)==CASES
    common.unit.warm.control.ROOT=work
    common.unit.tr=__import__("route").tr
    common.unit.tr.main=dispatch
    assert all(sha256((REG/"inputs"/o["input"]).read_bytes()).hexdigest()==INPUTS[o["id"]] for o in CASES)
    os.sched_setaffinity(0,allowed)
    control=common.unit.control
    prep=control.spent()
    if not formal:
        return preflight(work,cores,start)
    reserve=proof["estimated_bytes_per_flow"]
    width=proof["wave_size"]
    ledger=[]
    for i in range(0,len(CASES),width):
        cases=CASES[i:i+width]
        free=shutil.disk_usage(MOUNT).free
        if min(free,shutil.disk_usage(ROOT).free)<PAD+len(cases)*reserve:
            return finish(ledger,CASES[i:],args.freeze,prep)
        base=work/f"wave-{i//width+1:02d}"
        base.mkdir()
        begin=time.perf_counter()
        cpu=control.spent()
        samples=[free]
        with ProcessPoolExecutor(len(cases),mp_context=common.FORK) as pool:
            pending={pool.submit(lane,i+j,cores[j],base,reserve//12) for j in range(len(cases))}
            while pending:
                done,pending=wait(pending,timeout=3)
                samples.append(shutil.disk_usage(MOUNT).free)
                for job in done:
                    job.result()
        runtime=dict(cpu_s=control.spent()-cpu,wall_s=time.perf_counter()-begin,free_at_start_bytes=free,
                     minimum_host_free_bytes=min(samples),space_samples=len(samples))
        ledger.append(archive_batch(base,cases,runtime))
    finish(ledger,[],args.freeze,prep)


if __name__=="__main__":
    main()
