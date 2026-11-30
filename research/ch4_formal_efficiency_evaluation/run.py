"""Use the frozen unified solver, with an independent delivery clock and bounded raw waves."""
import argparse
from concurrent.futures import ProcessPoolExecutor, wait
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/"ch3_formal_energy_evaluation"))
import run_formal as common
from formal_data import CASES, REG, dump, records, read_json

ARMS=("Ch4","Ch3-20","Ch3-60","Zhou-P1","Li-P1","GA","C2","ZQ","LQ")
ROOT=common.BASE
MOUNT=Path("/mnt/f")
CAPS={a:60 if a=="Ch3-60" else 20 for a in ARMS}
PAD=3*2**30


def dispatch(code,arm,cap,dest):
    import route
    f=route.tr.f
    original=f.log
    assert common.unit.REFS=={"Ch4":"C","Ch3-20":"A","Ch3-60":"R"}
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
    common.unit.dispatch(code,arm,cap,dest)


def one(code,arm,rep,order,dest,core,neutral=False):
    control=common.unit.control
    os.sched_setaffinity(0,{core})
    control.subreaper()
    before=control.spent()
    cap=CAPS[arm]
    receipt=control.monitored(dest,[code,arm,str(cap),str(dest)],cap,float("inf"),
                              {"NEUTRAL_GATE":"1"} if neutral else None)
    receipt.update(case=code,arm=arm,rep=rep,order=order,cpu_s=control.spent()-before)
    control.save(dest/"receipt.json",receipt)
    return receipt


def bytes_used(path):
    return sum(x.stat().st_blocks*512 for x in path.rglob("*") if x.is_file())


def gate(arm,core,path):
    cap=CAPS[arm]
    receipt=one("NEUTRAL",arm,1,1,path,core,True)
    assert receipt["reason"] in ("natural","wall"),(receipt,(path/"stderr.log").read_text()[-1600:])
    events=[e for e in records(path/"search.jsonl") if e["event"]=="certificate"]
    by={(e["point"]["plan"],e["t"]):e for e in events}
    good=[by[s["plan"],s["logged_t"]] for s in records(path/"delivery.jsonl")
          if s["stream"]=="search" and s["t"]<=cap and by[s["plan"],s["logged_t"]]["point"]["status"]=="SAFE"]
    assert good,arm
    seed=good[0]["point"]
    point=path/"search/physical/evidence/NEUTRAL_LL_T35"/seed["plan"]
    assert sha256((point/"plan.json").read_bytes().strip()).hexdigest()==seed["plan"]
    import route
    assert route.m.endpoint(read_json(point/"certificate.json"))==seed
    assert (point/"trace.npz").stat().st_size>0
    if arm=="GA":
        assert good[0]["stage"]=="C2" and any(e.get("stage")=="GA" for e in good)
    if arm in ("Ch4","Ch3-20","Ch3-60"):
        ref=[e for e in records(path/"refine.jsonl") if e["event"]=="certificate" and
             e.get("stage","").endswith("/direct") and e["point"]["status"]=="SAFE"]
        assert ref,arm
    if arm=="Ch4":
        pause=records(path/"pause.jsonl")
        assert [r["event"] for r in pause]==["start","resume"]
        assert pause[0]["search_delivery_s"]<=14 and pause[0]["until"]-pause[0]["start_s"]<=3+1e-8
        assert pause[0]["pid"]==pause[1]["pid"] and abs(pause[1]["search_deadline"]-17)<1e-8
        assert 1+sum(e["event"]=="map_start" for e in records(path/"refine.jsonl"))<=4
        early=[e for e in records(path/"early.jsonl") if e["event"]=="certificate"]
        assert any(e["stage"]=="early/direct" and e["point"]["status"]=="SAFE" for e in early)
    return dict(first=seed,receipt=receipt,raw_bytes=bytes_used(path),certificates=len(events))


def lane(index,core,base):
    case=CASES[index]["id"]
    for rep in (1,2,3):
        direction=-1 if rep==2 else 1
        start=index+3*(rep-1)
        for j in range(len(ARMS)):
            arm=ARMS[(start+direction*j)%len(ARMS)]
            order=(rep-1)*len(ARMS)+j+1
            if shutil.disk_usage(MOUNT).free < PAD+CELL_RESERVE:
                return
            dest=base/case/f"r{rep}-{arm}"
            receipt=one(case,arm,rep,order,dest,core)
            print(case,rep,arm,receipt["reason"],round(receipt["wall"],2),flush=True)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("action",choices=("preflight","formal"))
    p.add_argument("--freeze")
    p.add_argument("--continue-complete-wave",action="store_true")
    opt=p.parse_args()
    ROOT.mkdir(exist_ok=True)
    allowed=os.sched_getaffinity(0)
    cores=common.cores()[:4]
    assert len(cores)==4 and shutil.disk_usage(MOUNT).free>PAD
    if opt.action=="preflight":
        work=ROOT/f"preflight-{time.time_ns()}"
    else:
        proof=read_json(HERE/"config/admission.json")
        srcs=("run.py","run.sh","archive_light.py","PROTOCOL.md","config/admission.json","config/source_audit.json")
        assert opt.freeze
        for name in srcs:
            args=["git","-C",str(HERE.parents[1]),"show",opt.freeze+":"+(HERE/name).relative_to(HERE.parents[1]).as_posix()]
            assert subprocess.check_output(args)==(HERE/name).read_bytes(),name
        assert proof["cores"]==cores
        work=ROOT/"issued"
    preparation_path=work
    if opt.continue_complete_wave:
        assert opt.action=="formal" and work.is_dir()
        preparation_path=ROOT/f"continuation-{time.time_ns()}"
    preparation_path.mkdir(exist_ok=False)
    start=time.perf_counter()
    items=common.prepare(preparation_path,cores)
    common.unit.warm.control.ROOT=preparation_path
    common.unit.tr=__import__("route").tr
    common.unit.tr.main=dispatch
    assert items==CASES
    assert all(sha256((REG/"inputs"/o["input"]).read_bytes()).hexdigest()==o["input_sha256"] for o in CASES)
    os.sched_setaffinity(0,allowed)
    control=common.unit.control
    preparation=control.spent()
    if opt.action=="preflight":
        results={}
        for i in range(0,9,len(cores)):
            with ProcessPoolExecutor(len(cores),mp_context=common.FORK) as pool:
                jobs={a:pool.submit(gate,a,c,work/"admission"/a) for a,c in zip(ARMS[i:i+len(cores)],cores)}
                for a,job in jobs.items():
                    results[a]=job.result()
                    print("admitted",a,flush=True)
        assert results["GA"]["first"]==results["C2"]["first"]
        estimated=max(x["raw_bytes"] for x in results.values())*27*3
        width=min(len(cores),int(max(0,shutil.disk_usage(MOUNT).free-PAD)//max(estimated,1)))
        assert width>=1,estimated
        report=dict(passed=True,cores=cores,wave_size=width,estimated_bytes_per_flow=estimated,
                    cells=results,root=str(work),host_free_bytes=shutil.disk_usage(MOUNT).free,
                    inputs={o["id"]:o["input_sha256"] for o in items},
                    wall_s=time.perf_counter()-start,cpu_s=control.spent())
        dump(HERE/"config/admission.json",report)
        return
    global CELL_RESERVE
    CELL_RESERVE=proof["estimated_bytes_per_flow"]//27
    width=proof["wave_size"]
    from archive_light import archive_wave, finish, OUT
    ledger=[]
    for i in range(0,len(CASES),width):
        cases=CASES[i:i+width]
        free=shutil.disk_usage(MOUNT).free
        if free<PAD+len(cases)*proof["estimated_bytes_per_flow"]:
            finish(ledger,CASES[i:],"disk reserve",opt.freeze,preparation)
            return
        base=work/f"wave-{i//width+1:02d}"
        marker=OUT/"audit"/(base.name+".json")
        if marker.exists():
            archived=read_json(marker)
            assert opt.continue_complete_wave and not base.exists() and archived["cleaned_raw_bytes"]>=0
            assert archived["cases"]==[r["id"] for r in cases]
            ledger.append(archived)
            continue
        if base.exists():
            assert opt.continue_complete_wave
            existing=[read_json(p) for p in base.glob("*/*/receipt.json")]
            assert len(existing)==27*len(cases) and len({(r["case"],r["arm"],r["rep"]) for r in existing})==len(existing)
            assert {r["case"] for r in existing}=={r["id"] for r in cases}
            assert all(r["reason"] in ("natural","wall") for r in existing)
            first=min(r["start"] for r in existing)
            recovered=dict(cpu_s=sum(r["cpu_s"] for r in existing),wall_s=max(r["start"]+r["wall"] for r in existing)-first,
                           minimum_host_free_bytes=free,space_samples=1,recovered_receipts=True)
            ledger.append(archive_wave(base,cases,free,recovered,ROOT))
            continue
        base.mkdir()
        begin=time.perf_counter()
        cpu=control.spent()
        space_samples=[free]
        with ProcessPoolExecutor(len(cases),mp_context=common.FORK) as pool:
            jobs=[pool.submit(lane,i+j,cores[j],base) for j in range(len(cases))]
            pending=set(jobs)
            while pending:
                completed,pending=wait(pending,timeout=3)
                space_samples.append(shutil.disk_usage(MOUNT).free)
                for job in completed:job.result()
        runtime=dict(cpu_s=control.spent()-cpu,wall_s=time.perf_counter()-begin,
                     minimum_host_free_bytes=min(space_samples),space_samples=len(space_samples))
        dump(base/"wave_runtime.json",runtime)
        ledger.append(archive_wave(base,cases,free,runtime,ROOT))
    finish(ledger,[],"",opt.freeze,preparation)


if __name__=="__main__":
    main()
