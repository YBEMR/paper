"""Issue and archive the nine independent formal parameter settings on one delivery clock."""
import argparse
from concurrent.futures import ProcessPoolExecutor, wait
from hashlib import sha256
import importlib.util
import inspect
import os
from pathlib import Path
import shutil
from struct import unpack
from dataclasses import asdict
from parameters import CLOCKS, NATIVE, bind, compile_variant
import subprocess
import sys
import tempfile
import time
from types import FunctionType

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
ARMS=tuple(CLOCKS)
INPUTS={r["id"]:r["input_sha256"] for r in CASES}
ROOT,MOUNT,PAD=previous.ROOT,previous.MOUNT,previous.PAD
OUT=HERE/"results"


def free_volumes():
    return dict(project_volume_free_bytes=shutil.disk_usage(MOUNT).free,
                system_volume_free_bytes=shutil.disk_usage("/mnt/c").free,
                wsl_volume_free_bytes=shutil.disk_usage(ROOT).free)

archive.ARMS=ARMS
archive.CHAPTERS=set(ARMS)
archive.PLOTS={"N02","N08","N12"}
source=inspect.getsource(archive.collect_case)
for old,new in (
                ('rc["bound"]-(5 if arm=="Ch3-60" else 3)','rc["search_split_s"]'),
                ('cut=(5,10,15,20,30,60) if rc["bound"]==60 else (5,10,15,20)',
                 'cut=tuple(s for s in (5,10,15,20,30,60) if s<=rc["bound"])'),
                ('"disk reserve within wave"','"not issued (see wave storage or execution ledger)"'),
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


def neutral(route,dest):
    tr=route.tr
    reg=dest/"registration"
    (reg/"inputs").mkdir(parents=True)
    label="NEUTRAL_LL_T35"
    flow=tr.m.RUN[0].Flow("LL",35,label,reg)
    raw=tr.m.u2.table(flow.p.req)
    (reg/"inputs/test.csv").write_bytes(raw)
    tr.m.u2.REG=tr.m.RUN[0].REG=reg
    tr.m.u2.CASES=[dict(case=label,word="LL",ambient=35,horizon_ticks=flow.p.horizon,
        requests=len(flow.p.req),input="test.csv",input_sha256=tr.f.digest(raw),windows=flow.windows)]


def dispatch(code,arm,cap,dest):
    import route
    clock=CLOCKS[arm]
    assert cap==clock.total
    f=route.tr.f
    original=f.log
    def confirmed(path,event,**kw):
        if event=="resume" and path.name=="pause.jsonl":
            kw["quota_checks_at_resume"]=unpack("4q",(dest/"counts.bin").read_bytes()[:32])[1]
        if event!="certificate" or path.name not in ("search.jsonl","early.jsonl","refine.jsonl"):
            return original(path,event,**kw)
        with path.open("ab",buffering=0) as stream:
            t=f.T()-f.ORIGIN
            stream.write(f.raw(dict(t=t,event=event,**kw))+b"\n")
        delivered=f.T()-f.ORIGIN
        with (dest/"delivery.jsonl").open("ab",buffering=0) as stream:
            stream.write(f.raw(dict(stream=path.stem,plan=kw["point"]["plan"],logged_t=t,t=delivered))+b"\n")
    f.log=confirmed
    diagnostic=os.environ.get("PARAMETER_DIAGNOSTIC")
    if code=="NEUTRAL":
        assert os.environ.get("NEUTRAL_GATE")=="1"
        neutral(route,dest)
    adapted=arm not in NATIVE or diagnostic=="adapted-default"
    audit=bind(route,clock) if adapted else {}
    if code=="NEUTRAL":
        observe(route.tr,dest)
        dump(dest/"binding.json",dict(adapted=adapted,clock=asdict(clock),sources=audit))
        if diagnostic in ("clipped","untriggered"):
            shift=12.5 if diagnostic=="clipped" else 14.05
            os.environ["CELL_START"]=str(time.perf_counter()-shift)
    if diagnostic in ("clipped","timeout"):
        return route.solve(code,"B",cap,dest,"timeout")
    if not adapted:
        return common.unit.independent.dispatch(code,NATIVE[arm],cap,dest)
    if clock.chapter==4:
        return route.solve(code,"B",cap,dest)
    return route.FROZEN_MAIN(code,"A",cap,dest)


def one(case,arm,rep,order,dest,core,diagnostic=None):
    control=common.unit.control
    os.sched_setaffinity(0,{core})
    control.subreaper()
    before=control.spent()
    clock=CLOCKS[arm]
    extra={"NEUTRAL_GATE":"1"} if case=="NEUTRAL" else None
    if diagnostic:
        extra["PARAMETER_DIAGNOSTIC"]=diagnostic
    receipt=control.monitored(dest,[case,arm,str(clock.total),str(dest)],clock.total,float("inf"),extra)
    input_sha=sha256((dest/"registration/inputs/test.csv").read_bytes()).hexdigest() if extra else INPUTS[case]
    receipt.update(case=case,arm=arm,rep=rep,order=order,cpu_s=control.spent()-before,input_sha256=input_sha,
        search_split_s=clock.split,trigger_s=clock.trigger,early_cap_s=clock.early,tail_budget_s=clock.tail)
    control.save(dest/"receipt.json",receipt)
    return receipt


def gate(arm,core,folder,diagnostic=None):
    import route
    clock=CLOCKS[arm]
    r=one("NEUTRAL",arm,1,1,folder,core,diagnostic)
    assert r["reason"] in ("natural","wall"),(r,(folder/"stderr.log").read_text()[-4000:])
    assert r["wall"]<=clock.total+.25,r
    quota=read_json(folder/"quota_binding.json")
    assert quota["actual_quota"]==("B" if clock.chapter==4 else "A") and quota["mode"]=="light"
    coordinator=folder/"coordinator_binding.json"
    assert coordinator.exists()==(clock.chapter==4)
    if coordinator.exists():
        assert read_json(coordinator)["input_sha256"]==r["input_sha256"]
    streams={k:records(folder/(k+".jsonl")) for k in ("search","early","refine")}
    pause=records(folder/"pause.jsonl")
    first=next(e for e in streams["search"] if e["event"]=="certificate" and e["point"]["status"]=="SAFE")
    assert first["t"]<clock.split
    direct=[e for e in streams["refine"] if e["event"]=="certificate" and e["point"]["status"]=="SAFE"]
    assert all(e["stage"].endswith("/direct") for e in direct)
    if diagnostic!="clipped":
        assert direct,(arm,diagnostic,streams["refine"][-8:])
    else:
        assert any(e["event"]=="end" and e.get("task")=="selection" for e in streams["refine"])
    root=folder/"search/physical/evidence/NEUTRAL_LL_T35"
    resumed_certificates=0
    if clock.chapter==4 and diagnostic!="untriggered":
        start=pause[0]
        resume=pause[1] if len(pause)>1 else None
        assert start["event"]=="start" and start["seed"]==first["point"]["plan"]
        assert start["search_delivery_s"]<=clock.trigger
        assert abs(start["until"]-min(start["start_s"]+clock.early,clock.split))<1e-8
        if resume:
            assert resume["event"]=="resume" and start["pid"]==resume["pid"]
            assert start["seen"]==resume["seen"] and abs(resume["search_deadline"]-clock.split)<1e-8
            resumed_certificates=sum(e["t"]>resume["t"] and e["event"]=="certificate" for e in streams["search"])
        if diagnostic=="clipped":
            assert start["start_s"]>12 and start["until"]==17
            assert not any(e["event"]=="certificate" for e in streams["early"])
            if resume:
                assert resume["rc"]!=0 and resume["incumbent"]==start["seed"]
        elif diagnostic=="timeout":
            assert resume and resume["rc"]!=0 and resume["incumbent"]==start["seed"]
            assert resumed_certificates and not any(e["event"]=="certificate" for e in streams["early"])
        else:
            assert resume and resumed_certificates
            assert any(e["event"]=="certificate" and e["point"]["status"]=="SAFE" for e in streams["early"])
        ids=[route.online.v2.identity(read_json(root/e["seed"]/"plan.json"))
             for e in streams["refine"] if e["event"]=="map_start"]
        used=route.online.v2.identity(read_json(root/start["seed"]/"plan.json"))
        assert len(set(ids+[used]))==1+len(ids)<=4
    else:
        assert not pause and not streams["early"]
        if diagnostic=="untriggered":
            assert first["t"]>clock.trigger
    stamps={(e["stream"],e["logged_t"],e["plan"]):e["t"] for e in records(folder/"delivery.jsonl")}
    for stage,events in streams.items():
        for e in events:
            if e["event"]!="certificate":
                continue
            ts=stamps[stage,e["t"],e["point"]["plan"]]
            limit={"search":clock.split,"early":pause[0]["until"] if pause else 0,"refine":clock.total}
            assert e["t"]<=ts<=limit[stage]+.003,(stage,e,ts,limit)
            path=root if stage=="search" else folder/e["stage"]/"evidence/NEUTRAL_LL_T35"
            archive.checked(path/e["point"]["plan"],e["point"],dict(requests=120,horizon_ticks=23010))
    return dict(receipt=r,quota=quota,coordinator=coordinator.exists(),first=first["point"],pause=pause,
                tail_direct_safe=len(direct),resumed_certificates=resumed_certificates,
                binding=read_json(folder/"binding.json"),raw_bytes=previous.bytes_used(folder))


def lane(index,core,base,reserve):
    case=CASES[index]["id"]
    for block in range(3):
        rep=(index+block)%3+1
        for offset in range(len(ARMS)):
            arm=ARMS[(index+rep+(-offset if rep==2 else offset))%len(ARMS)]
            if min(free_volumes().values())<PAD+reserve:
                return
            dest=base/case/f"r{rep}-{arm}"
            r=one(case,arm,rep,len(ARMS)*block+offset+1,dest,core)
            print(case,rep,arm,r["reason"],round(r["wall"],2),flush=True)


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
        assert not pause or CLOCKS[arm].chapter==4
        if pause:
            first_pause=pause[0]
            assert first_pause["search_delivery_s"]<=rc["trigger_s"]
            assert abs(first_pause["until"]-min(first_pause["start_s"]+rc["early_cap_s"],rc["search_split_s"]))<1e-7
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
            early_configured_s=rc["early_cap_s"],early_available_s=(start["until"]-start["start_s"]) if start else None,
            early_clipped=int(bool(start and start["start_s"]+rc["early_cap_s"]>rc["search_split_s"]+1e-7)),
            early_elapsed_s=elapsed,early_pre_J=seed["J"] if seed else None,early_post_J=post["J"] if post else None,
            early_post_plan=post["plan"] if post else None,early_pre_plan=seed["plan"] if seed else None,
            early_direct_saving_J=seed["J"]-post["J"] if seed and post else None,
            early_final_incumbent=int(bool(steps and steps[-1]["stream"]=="early")),
            tail_nominated=len(tail_nominated),tail_started=tail_starts,tail_completed=tail_ends,
            hot_nominated=int(bool(selected and selected[0].get("eligible"))),
            hot_started=sum(e["event"]=="map_start" and e["kind"]=="HOT" for e in tail))
        counts=folder/"counts.bin"
        if counts.is_file():
            fields=("quota_slots","quota_checks","quota_energy_evals","quota_propagations")
            data.update(dict(zip(fields,unpack("4q",counts.read_bytes()[:32]),strict=True)))
        data.update(post_resume_candidate_visits=sum(e["event"]=="begin" and e.get("task")=="search_cert"
                and end["t"]<e["t"]<=cap for e in search) if end else None,
            search_split_s=rc["search_split_s"],trigger_s=rc["trigger_s"],tail_budget_s=rc["tail_budget_s"],
            final_stream=steps[-1]["stream"] if steps else None,
            post_resume_checks=data["quota_checks"]-end["quota_checks_at_resume"] if end and "quota_checks" in data else None,
            post_resume_certificates=sum(p["eligible"] and p["stream"]=="search" and p["t"]>end["t"]
                for p in certs) if end else None)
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
    entry.update(cleaned_raw_bytes=raw,volumes_after_cleanup=free_volumes())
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
    assert len(keys)==len(set(keys))==324
    for k,rows in merged.items():
        table(k,rows,("case","arm","rep","reason"))
    dump(OUT/"storage_ledger.json",dict(waves=ledger,nominal_core_seconds=7920,registered=324,
         started=len(merged["cells"]),unstarted=len(merged["unstarted"]),source=source,
         preparation_cpu_s=prep,raw_peak_bytes=max((r["raw_allocated_bytes"] for r in ledger),default=0),
         cleaned_raw_bytes=sum(r["cleaned_raw_bytes"] for r in ledger)))


def preflight(work,cores,start):
    folder=work/"admission"
    with ProcessPoolExecutor(4,mp_context=common.FORK) as pool:
        jobs={a:pool.submit(gate,a,cores[i%4],folder/"NEUTRAL"/f"r1-{a}") for i,a in enumerate(ARMS)}
        results={a:f.result() for a,f in jobs.items()}
    with ProcessPoolExecutor(4,mp_context=common.FORK) as pool:
        jobs={mode:pool.submit(gate,arm,core,work/"diagnostics"/mode,mode) for (mode,arm),core in
              zip((("adapted-default","C20"),("clipped","C20E5"),("untriggered","C20E5"),("timeout","C20E1")),cores)}
        diagnostics={mode:f.result() for mode,f in jobs.items()}
    adapted=diagnostics["adapted-default"]
    native=results["C20"]
    assert adapted["first"]==native["first"] and adapted["quota"]==native["quota"]
    assert adapted["pause"][1]["search_deadline"]==native["pause"][1]["search_deadline"]
    control=common.unit.control
    control.subreaper()
    monitor=control.monitored
    native=FunctionType(monitor.__code__,dict(monitor.__globals__,subprocess=subprocess),
                        monitor.__name__,monitor.__defaults__)
    diagnostics["process_tree"]=native(work/"process-tree",
        [sys.executable,"-c","import os,time; os.fork(); time.sleep(3)"],.35,float("inf"))
    guard=diagnostics["process_tree"]
    assert guard["reason"]=="wall" and .35<=guard["wall"]<.55
    assert len({r["quota"]["expansion_source"] for r in results.values()})==1
    reg=folder/"NEUTRAL/r1-A10/registration"
    input_sha=results["A10"]["receipt"]["input_sha256"]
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
    # The identical production streams give a measured upper bound for any single prior lane.
    # Scale that full-wave peak by per-lane budget growth and double it for headroom.
    neutral_bytes=max(r["raw_bytes"] for r in results.values())
    previous_storage=read_json(HERE/"config/source_audit.json")["storage_reference"]
    production_estimate=2*previous_storage["raw_peak_bytes"]*7920//previous_storage["nominal_core_seconds"]
    estimate=max(production_estimate,neutral_bytes*27)
    space=dict(**free_volumes(),git_volume_free_bytes=shutil.disk_usage(HERE.parents[1]/".git/objects").free)
    width=min(4,(min(space.values())-PAD)//estimate)
    assert width>=1,(space,estimate)
    dump(HERE/"config/admission.json",dict(passed=True,cores=cores,wave_size=width,
        measured_neutral_bytes=neutral_bytes,production_workspace_estimate=production_estimate,
        estimated_bytes_per_flow=estimate,inputs=INPUTS,
        normal=results,diagnostics=diagnostics,restored_methods=list(latest),**space,wall_s=time.perf_counter()-start))
    print("All nine budget paths, clipping, no-trigger, process reaping and recovery passed",flush=True)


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
        assert proof["diagnostics"]["process_tree"]["reason"]=="wall"
        for name in ("run.py","run.sh","parameters.py","PROTOCOL.md","config/admission.json","config/source_audit.json"):
            path=HERE/name
            rel=path.relative_to(HERE.parents[1]).as_posix()
            assert subprocess.check_output(["git","-C",str(HERE.parents[1]),"show",f"{args.freeze}:{rel}"])==path.read_bytes(),name
    work=ROOT/("issued" if formal else f"preflight-{time.time_ns()}")
    work.mkdir(exist_ok=False)
    start=time.perf_counter()
    assert common.prepare(work,cores)==CASES
    common.unit.control.monitored=compile_variant(common.unit.control.monitored, [
        ("start+wall-.018","start+wall",2),
        ("    actual=T()-start","    assert live(p.pid)==0\n    actual=T()-start",1),
    ], {})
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
        initial=free_volumes()
        free=min(initial.values())
        if free<PAD+len(cases)*reserve:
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
                samples.append(min(free_volumes().values()))
                for job in done:
                    job.result()
        runtime=dict(cpu_s=control.spent()-cpu,wall_s=time.perf_counter()-begin,free_at_start_bytes=free,
                     minimum_volume_free_bytes=min(samples),volumes_before_wave=initial,space_samples=len(samples),
                     reserved_workspace_bytes=len(cases)*reserve)
        ledger.append(archive_batch(base,cases,runtime))
    finish(ledger,[],args.freeze,prep)


if __name__=="__main__":
    main()
