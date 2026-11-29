"""Single issue, strict write-completed clock and seven frozen solver entries."""
import argparse
import csv
from concurrent.futures import ProcessPoolExecutor
import hashlib
import inspect
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
import traceback

HERE=Path(__file__).resolve().parent
REG=HERE/"inputs"
sys.path.insert(0,str(HERE.parent/"ch3_formal_ambient_evaluation"))
import run_ambient as previous
import deadline_gate
from deadline_adapter import bound

original=previous.original
read,write=previous.read,previous.write
BASE=Path(os.environ["WARM_ROOT"]).resolve()
METHODS=tuple(original.METHODS)
LEVELS=(200,300,400)
FILES=("run_deadline.py","run_deadline.sh","deadline_adapter.py","deadline_gate.py","generate_inputs.py",
       "inputs/cases.json","inputs/neutral.json","inputs/historical_neutral.json")


def registration():
    objects=[*read(REG/"cases.json")["cases"],*read(REG/"neutral.json")["cases"]]
    keys={(o["id"],o["deadline_ms"]):o for o in objects}
    historical,=read(REG/"historical_neutral.json")["cases"]
    assert len(keys)==len(objects)==39
    for o in [*objects,historical]:
        assert original.sha(REG/"inputs"/o["input"])==o["input_sha256"]
        assert o["tail_ms"]==(301 if o is historical else 401)
    return keys,historical


def dispatch(code,method,cap,dest):
    import route
    d=int(os.environ["CELL_DEADLINE_MS"])
    obj=HISTORICAL if os.environ["CELL_TAIL_MS"]=="301" else CASES[code,d]
    assert obj["id"]==code and d==obj["deadline_ms"] and cap==60 and "NEUTRAL_GATE" not in os.environ
    with bound(route.tr,obj,REG):
        if code=="NEUTRAL" and method=="Proposed":
            previous.instrument_bindings(route.tr,dest)
        original.dispatch(code,method,cap,dest)


def issue(obj,method,rep,core,order,local,parent):
    d,tail=obj["deadline_ms"],obj["tail_ms"]
    os.environ.update(CELL_DEADLINE_MS=str(d),CELL_TAIL_MS=str(tail))
    dest=parent/f"D{d}"/obj["id"]/f"r{rep}-{method}"
    assert not dest.exists()
    receipt=original.monitored(obj["id"],method,rep,dest,core,order)
    receipt.update(deadline_ms=d,tail_ms=tail,deadline_order=local,input_sha256=obj["input_sha256"])
    write(dest/"receipt.json",receipt)
    if receipt["reason"] not in ("natural","wall"):
        raise RuntimeError((receipt,(dest/"stderr.log").read_text()[-2500:]))
    return dest,receipt


def order(index):
    rep_direction=1 if (index//3)%2==0 else -1
    for round_index in range(3):
        rep=1+(index+rep_direction*round_index)%3
        for j,method in enumerate(original.ordered_methods(index,rep)):
            start=(index+rep-1+j)%3
            sign=-1 if (index+j+rep)%2 else 1
            for k in range(3):
                yield rep,method,LEVELS[(start+sign*k)%3]


def lane(index,core):
    code=original.unit.CASES[index]
    units=list(order(index))
    assert len(set(units))==len(units)==63
    counts={d:0 for d in LEVELS}
    for pos,(rep,method,d) in enumerate(units,1):
        counts[d]+=1
        _,r=issue(CASES[code,d],method,rep,core,pos,counts[d],BASE/"formal")
        print(code,d,rep,method,r["reason"],round(r["wall"],2),flush=True)
    write(BASE/"lanes"/f"{code}.json",dict(cells=63,counts=counts,core=core,cpu_s=original.unit.control.spent()))


def blocked_lanes(errors):
    """Count a faulted paid unit as started. Only later unissued units are blocked."""
    rows=[]
    for index,code in enumerate(original.unit.CASES):
        if code not in errors:
            continue
        for rep,arm,d in order(index):
            cell=BASE/"formal"/f"D{d}"/code/f"r{rep}-{arm}"
            if not (cell/"receipt.json").exists():
                # A partial cell needs recovery from the supervisor, never a blind reissue.
                label="supervisor interrupted before final receipt" if cell.exists() else "not issued after lane exception"
                rows.append(dict(deadline_ms=d,case=code,arm=arm,rep=rep,reason=f"{label}; see formal_account.json errors/{code}"))
    if rows:
        with (HERE/"config"/"blocked_cells.csv").open("w",encoding="utf8",newline="") as stream:
            writer=csv.DictWriter(stream,fieldnames=rows[0])
            writer.writeheader()
            writer.writerows(rows)


def admission(obj,method,core,root):
    import numpy as np
    import route
    dest,r=issue(obj,method,1,core,1,1,root)
    if method=="Proposed":
        binding=read(dest/"binding.json")
        assert binding["temperature"]==35 and binding["case"]==obj["case"]
    logs={tag:original.unit_log(dest/(tag+".jsonl")) for tag in ("search","refine")}
    assert any(e.get("task")=="instance" and e["event"]=="end" and
               e.get("request_sha",e.get("input"))==obj["input_sha256"] for e in logs["search"])
    index={(tag,e["point"]["plan"],e["t"]):e for tag,events in logs.items() for e in events if e["event"]=="certificate"}
    stages,statuses=set(),set()
    safe=[]
    for mark in original.unit_log(dest/"delivery.jsonl"):
        event=index[mark["stream"],mark["plan"],mark["logged_t"]]
        assert mark["t"]>=mark["logged_t"]
        if mark["t"]>min(r["bound"],r["wall"]):continue
        stage="search/physical" if mark["stream"]=="search" else event["stage"]
        folder=dest/stage/"evidence"/obj["case"]/mark["plan"]
        cert=read(folder/"certificate.json")
        assert hashlib.sha256((folder/"plan.json").read_bytes().strip()).hexdigest()==mark["plan"]
        assert route.tr.m.endpoint(cert)==event["point"] and (folder/"trace.npz").is_file()
        statuses.add(event["point"]["status"])
        if event["point"]["status"]=="SAFE":
            stages.add(event.get("stage","search"))
            safe.append(dict(**mark,source=str(folder.relative_to(original.unit.ROOT))))
    if obj["tail_ms"]==301:
        old=read(original.HERE/"config/admission_pass.json")["cells"][method]
        assert safe and safe[0]["plan"]==old["first"]["plan"],(method,safe[:1],old["first"])
    if method=="Proposed":
        assert any(s.endswith("/direct") for s in stages), (obj,stages)
    if safe:
        folder=original.unit.ROOT/safe[0]["source"]
        with np.load(folder/"trace.npz") as f:
            trace=f["events"]
            assert trace.shape[1]==31 and trace[0,0]==0 and trace[-1,1]==obj["horizon_ticks"]
    return dict(receipt=r,first=safe[0] if safe else None,certificates=len(index),safe=len(safe),
                statuses=sorted(statuses),safe_stages=sorted(stages))


def runtime():
    import check_reuse_runtime
    native=check_reuse_runtime.main
    src=inspect.getsource(native)
    assert src.count('report = HERE/"config/ambient_runtime.json"')==1
    ns=dict(native.__globals__,HERE=HERE)
    exec(compile(src.replace('report = HERE/"config/ambient_runtime.json"',
         'report = HERE/"config/deadline_runtime.json"'),"<current deadline audit output>", "exec"),ns)
    ns["main"]()
    assert read(HERE/"config/deadline_runtime.json")["comparison"]["passed"]


def preflight(root,cores,start):
    jobs=[(label,obj,m) for label,obj in [("historical",HISTORICAL),*[(str(d),CASES["NEUTRAL",d]) for d in LEVELS]] for m in METHODS]
    results={};errors={}
    for first in range(0,len(jobs),len(cores)):
        group=jobs[first:first+len(cores)]
        with ProcessPoolExecutor(len(group),mp_context=original.FORK) as pool:
            pending={(label,m):pool.submit(admission,obj,m,cores[k],root/("historical" if label=="historical" else "admission"))
                     for k,(label,obj,m) in enumerate(group)}
            for (label,m),future in pending.items():
                try:results.setdefault(label,{})[m]=future.result()
                except Exception:errors[f"{label}/{m}"]=traceback.format_exc()
    for label,methods in results.items():
        if "GA" in methods and "C2" in methods:
            a,b=(methods[m]["first"] for m in ("GA","C2"))
            if a is not None:
                assert b is not None and a["plan"]==b["plan"]
    proof=dict(passed=not errors,checks=results,errors=errors,cores=cores,root=str(root),
               files={k:original.sha(HERE/k) for k in FILES},cpu_s=original.unit.control.spent(),
               wall_s=time.perf_counter()-start)
    write(root/"admission.json",proof)
    if errors:raise RuntimeError(errors)
    # Preserve small per-method execution logs, all initial and direct bindings, and the first physical witness.
    dest=HERE/"config"/"neutral_receipts"
    for label,methods in results.items():
        for method,data in methods.items():
            first=data["first"]
            d=300 if label=="historical" else int(label)
            unit=root/("historical" if label=="historical" else "admission")/f"D{d}"/"NEUTRAL"/f"r1-{method}"
            out=dest/label/method;out.mkdir(parents=True,exist_ok=True)
            for name in ("receipt.json","binding.json","search.jsonl","refine.jsonl","delivery.jsonl","stderr.log"):
                if (unit/name).is_file():shutil.copyfile(unit/name,out/name)
            if first:
                for name in ("plan.json","certificate.json","trace.npz"):
                    shutil.copyfile(root/first["source"]/name,out/name)
    write(HERE/"config/deadline_admission.json",proof)
    write(BASE/"admission_pass.json",proof)
    print("Admitted seven original 300/301 and 21 new-deadline neutral entries",flush=True)


def freeze(commit):
    proof=read(BASE/"admission_pass.json")
    assert commit and proof["passed"] and read(HERE/"config/deadline_input_gate.json")["passed"]
    assert proof["files"]=={k:original.sha(HERE/k) for k in FILES}
    repo=HERE.parents[1]
    for f in (*FILES,"PROTOCOL.md","config/deadline_runtime.json","config/deadline_admission.json","config/deadline_input_gate.json",
              "config/registry_gate.json"):
        p=HERE/f
        blob=subprocess.check_output(["git","-C",str(repo),"show",f"{commit}:{p.relative_to(repo)}"])
        assert blob.replace(b"\r\n",b"\n")==p.read_bytes().replace(b"\r\n",b"\n"),f


def main():
    global CASES,HISTORICAL
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action",choices=("runtime","input-check","preflight","formal"))
    parser.add_argument("--freeze")
    args=parser.parse_args()
    BASE.mkdir(parents=True,exist_ok=True)
    if args.action=="runtime":
        runtime()
        return
    formal=args.action=="formal"
    root=BASE if formal else BASE/f"{args.action}-{time.time_ns()}"
    if formal:
        freeze(args.freeze)
        (BASE/"issued.lock").touch(exist_ok=False)
    else:root.mkdir()
    start=time.perf_counter()
    CASES,HISTORICAL=registration()
    if args.action=="preflight":
        gate=read(HERE/"config/deadline_input_gate.json")
        assert gate["passed"] and gate["files"]=={k:original.sha(HERE/k) for k in FILES}
    assert read(HERE/"config/deadline_runtime.json")["comparison"]["passed"]
    allowed=os.sched_getaffinity(0)
    cores=original.cores()
    errors={}
    prepared=0;began=start
    try:
        originals=original.prepare(root,cores)
        import route
        route.tr.main=dispatch
        os.sched_setaffinity(0,allowed)
        prepared=original.unit.control.spent()
        write(root/"preparation_account.json",dict(cpu_s=prepared,wall_s=time.perf_counter()-start,cores=cores,
              input_hashes={o["case"]:o["input_sha256"] for o in CASES.values() if o["id"]!="NEUTRAL"}))
        if args.action=="input-check":
            report=deadline_gate.input_and_physics(route.tr,CASES,HISTORICAL,root)
            report.update(files={k:original.sha(HERE/k) for k in FILES},
                          cpu_s=original.unit.control.spent(),wall_s=time.perf_counter()-start)
            write(HERE/"config/deadline_input_gate.json",report)
            return
        if not formal:
            preflight(root,cores,start)
            return
        began=time.perf_counter()
        for i in range(0,len(originals),len(cores)):
            group=range(i,min(i+len(cores),len(originals)))
            with ProcessPoolExecutor(len(group),mp_context=original.FORK) as pool:
                active={j:pool.submit(lane,j,cores[j-i]) for j in group}
                for j,job in active.items():
                    try:job.result()
                    except Exception:errors[original.unit.CASES[j]]=traceback.format_exc()
            print("wave closed",i//len(cores)+1,flush=True)
        if errors:raise RuntimeError(errors)
    finally:
        if formal:
            blocked_lanes(errors)
            write(BASE/"formal_account.json",dict(cpu_s=original.unit.control.spent()-prepared,
                  elapsed_parallel_s=time.perf_counter()-began,nominal=756*60,source=args.freeze,cores=cores,errors=errors))
        else:
            write(root/"account.json",dict(cpu_s=original.unit.control.spent(),wall_s=time.perf_counter()-start,
                  error=traceback.format_exc() if sys.exc_info()[0] else None))


if __name__=="__main__":
    main()
