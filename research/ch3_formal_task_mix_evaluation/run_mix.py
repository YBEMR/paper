"""Issue the registered new load levels once, with the frozen 60 s cell and evidence clock."""
import argparse
from concurrent.futures import ProcessPoolExecutor
import hashlib
import os
from pathlib import Path
import subprocess
import sys
import time
import traceback

HERE = Path(__file__).resolve().parent
REG = HERE/"inputs"
sys.path.insert(0,str(HERE.parent/"ch3_formal_ambient_evaluation"))
import run_ambient as previous
from mix_adapter import bound
import mix_gate

original = previous.original
read,write = previous.read,previous.write
BASE = Path(os.environ["WARM_ROOT"]).resolve()
METHODS = tuple(original.METHODS)
MIXES = (30,50,70)
FILES = ("run_mix.py","run_mix.sh","mix_adapter.py","mix_gate.py","register_mix.py","audit_input_order.py",
         "inputs/cases.json","inputs/neutral.json","config/授权补充.md")


def registration():
    items = [*read(REG/"cases.json")["cases"],*read(REG/"neutral.json")["cases"]]
    keys = {(o["id"],o["mix_pct"]):o for o in items}
    assert len(keys)==len(items)==40
    for o in items:
        assert original.sha(REG/"inputs"/o["input"])==o["input_sha256"]
    return keys


def dispatch(code, method, cap, dest):
    import route
    obj = CASES[code,int(os.environ["CELL_MIX_PCT"])]
    assert cap==60 and "NEUTRAL_GATE" not in os.environ
    with bound(route.tr,obj,REG):
        if code=="NEUTRAL" and method=="Proposed":
            previous.instrument_bindings(route.tr,dest)
        original.dispatch(code,method,cap,dest)


def run_cell(obj, rep, method, core, order, local, parent):
    pct = obj["mix_pct"]
    os.environ["CELL_MIX_PCT"] = str(pct)
    dest = parent/f"A{pct}"/obj["id"]/f"r{rep}-{method}"
    receipt = original.monitored(obj["id"],method,rep,dest,core,order)
    receipt.update(mix_pct=pct,mix_order=local,input_sha256=obj["input_sha256"])
    write(dest/"receipt.json",receipt)
    return dest,receipt


def order(index):
    for rep in (1,2,3):
        for j,method in enumerate(original.ordered_methods(index,rep)):
            start = (index+rep-1+j)%3
            direction = -1 if (index+j)%2 else 1
            for pct in (MIXES[(start+direction*k)%3] for k in range(3)):
                yield rep,method,pct


def lane(index,core):
    code = original.unit.CASES[index]
    units = list(order(index))
    assert len(set(units))==len(units)==63
    local = {p:0 for p in MIXES}
    for pos,(rep,method,pct) in enumerate(units,1):
        local[pct]+=1
        _,r = run_cell(CASES[code,pct],rep,method,core,pos,local[pct],BASE/"formal")
        print(code,pct,rep,method,r["reason"],round(r["wall"],2),flush=True)
    write(BASE/"lanes"/f"{code}.json",dict(cells=len(units),counts=local,core=core,cpu_s=original.unit.control.spent()))


def admission(pct,method,core):
    import route
    obj = CASES["NEUTRAL",pct]
    dest,r = run_cell(obj,1,method,core,1,1,original.unit.ROOT/"admission")
    assert r["reason"] in ("natural","wall"),(r,(dest/"stderr.log").read_text()[-1400:])
    if method=="Proposed":
        b=read(dest/"binding.json")
        assert b["case"]==obj["case"] and b["temperature"]==35
    logs = {tag:original.unit_log(dest/(tag+".jsonl")) for tag in ("search","refine")}
    assert any(e.get("task")=="instance" and e["event"]=="end" and
               e.get("request_sha",e.get("input"))==obj["input_sha256"] for e in logs["search"])
    index={(tag,e["point"]["plan"],e["t"]):e for tag,log in logs.items() for e in log if e["event"]=="certificate"}
    safe, stages, statuses=[],set(),set()
    for mark in original.unit_log(dest/"delivery.jsonl"):
        e=index[mark["stream"],mark["plan"],mark["logged_t"]]
        assert mark["t"]>=mark["logged_t"]
        if mark["t"]>min(r["bound"],r["wall"]):continue
        stage="search/physical" if mark["stream"]=="search" else e["stage"]
        physical=dest/stage/"evidence"/obj["case"]/mark["plan"]
        assert hashlib.sha256((physical/"plan.json").read_bytes().strip()).hexdigest()==mark["plan"]
        assert route.tr.m.endpoint(read(physical/"certificate.json"))==e["point"] and (physical/"trace.npz").is_file()
        statuses.add(e["point"]["status"])
        if e["point"]["status"]=="SAFE":
            stages.add(e.get("stage","search"))
            safe.append(dict(**mark,source=str(physical.relative_to(original.unit.ROOT))))
    if pct==0:
        assert safe
        if method=="GA":assert {"C2","GA"}<=stages
        if method=="Proposed":assert any(s.endswith("/direct") for s in stages)
    return dict(receipt=r,first=safe[0] if safe else None,certificates=len(index),safe=len(safe),
                statuses=sorted(statuses),safe_stages=sorted(stages))


def input_check(tr,root,start):
    rows=[]
    for (code,pct),obj in CASES.items():
        if code!="NEUTRAL":
            rows.append(mix_gate.constructor_check(tr,obj,REG,root/"identity"/obj["case"]))
    native = mix_gate.regression(tr,CASES["NEUTRAL",0],REG,root/"neutral-candidates")
    report=dict(passed=True,cases=rows,candidate_regression=native,files={k:original.sha(HERE/k) for k in FILES},
                cpu_s=original.unit.control.spent(),wall_s=time.perf_counter()-start)
    write(HERE/"config/mix_input_gate.json",report)


def preflight(tr,root,selected,start):
    gate=read(HERE/"config/mix_input_gate.json")
    assert gate["passed"] and gate["files"]=={k:original.sha(HERE/k) for k in FILES}
    jobs=[(pct,method) for pct in (0,*MIXES) for method in METHODS]
    results={p:{} for p in (0,*MIXES)}
    errors={}
    for begin in range(0,len(jobs),len(selected)):
        group=jobs[begin:begin+len(selected)]
        with ProcessPoolExecutor(len(group),mp_context=original.FORK) as pool:
            futures={(p,m):pool.submit(admission,p,m,selected[j]) for j,(p,m) in enumerate(group)}
            for (p,m),job in futures.items():
                try:results[p][m]=job.result()
                except Exception:errors[f"{p}/{m}"]=traceback.format_exc()
    report=dict(passed=not errors,checks=results,errors=errors,cores=selected,
                files=gate["files"],cpu_s=original.unit.control.spent(),wall_s=time.perf_counter()-start)
    write(root/"admission.json",report)
    if errors:raise RuntimeError(errors)
    for pct,methods in results.items():
        ga,c2=(methods[a]["first"] for a in ("GA","C2"))
        if ga and c2:assert ga["plan"]==c2["plan"]
    physics={}
    before_cpu=original.unit.control.spent()
    before_wall=time.perf_counter()
    for pct,methods in results.items():
        first=methods["Proposed"]["first"]
        assert first,("neutral fixture lacks physical witness",pct)
        physics[pct]=mix_gate.physical(tr,CASES["NEUTRAL",pct],REG,root/first["source"],root/"physics"/f"A{pct}")
    write(HERE/"config/mix_physics.json",dict(passed=True,levels=physics,cpu_s=original.unit.control.spent()-before_cpu,
                                               wall_s=time.perf_counter()-before_wall))
    old=read(original.HERE/"config/admission_pass.json")["cells"]
    comparisons={m:results[0][m]["first"]["plan"]==old[m]["first"]["plan"] for m in METHODS}
    current=read(HERE/"config/mix_runtime.json")["comparison"]["passed"]
    assert all(comparisons.values()) and current and physics[0]["unchanged_native_regression"]
    assert all(any(stage.endswith("/direct") for stage in results[p]["Proposed"]["safe_stages"]) for p in MIXES)
    write(HERE/"config/native_regression.json",dict(passed=True,first_safe_plan_matches=comparisons,
          candidate_regression=gate["candidate_regression"],unchanged_native_physics=True,historical_observations_used=0))
    write(HERE/"config/mix_admission.json",report)
    write(BASE/"admission_pass.json",report)
    print("28 neutral cells admitted, native and mix checks passed",flush=True)


def freeze(commit):
    assert commit and read(BASE/"admission_pass.json")["passed"]
    names=(*FILES,"PROTOCOL.md","config/mix_input_gate.json","config/mix_admission.json",
           "config/mix_physics.json","config/native_regression.json","config/mix_runtime.json")
    repo=HERE.parents[1]
    for name in names:
        p=HERE/name
        frozen=subprocess.check_output(["git","-C",str(repo),"show",f"{commit}:{p.relative_to(repo)}"])
        assert frozen.replace(b"\r\n",b"\n")==p.read_bytes().replace(b"\r\n",b"\n"),name
    assert read(BASE/"admission_pass.json")["files"]=={k:original.sha(HERE/k) for k in FILES}


def main():
    global CASES, BASELINE
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action",choices=("input-check","preflight","formal"))
    parser.add_argument("--freeze")
    args=parser.parse_args()
    formal=args.action=="formal"
    CASES=registration()
    BASE.mkdir(parents=True,exist_ok=True)
    root=BASE if formal else BASE/f"{args.action}-{time.time_ns()}"
    if formal:
        freeze(args.freeze)
        (BASE/"issued.lock").touch(exist_ok=False)
    else:root.mkdir()
    available=os.sched_getaffinity(0)
    selected=original.cores()
    start=time.perf_counter()
    BASELINE=original.prepare(root,selected)
    import route
    route.tr.main=dispatch
    os.sched_setaffinity(0,available)
    prepared=original.unit.control.spent()
    write(root/"preparation_account.json",dict(cpu_s=prepared,wall_s=time.perf_counter()-start,cores=selected))
    if args.action=="input-check":
        input_check(route.tr,root,start)
        return
    if not formal:
        preflight(route.tr,root,selected,start)
        return
    began=time.perf_counter()
    errors={}
    try:
        for i in range(0,12,len(selected)):
            group=range(i,min(i+len(selected),12))
            with ProcessPoolExecutor(len(group),mp_context=original.FORK) as pool:
                jobs={j:pool.submit(lane,j,selected[j-i]) for j in group}
                for j,job in jobs.items():
                    try:job.result()
                    except Exception:errors[original.unit.CASES[j]]=traceback.format_exc()
            print("wave closed",i//len(selected)+1,flush=True)
    finally:
        write(BASE/"formal_account.json",dict(cpu_s=original.unit.control.spent()-prepared,
              elapsed_parallel_s=time.perf_counter()-began,nominal=756*60,source=args.freeze,cores=selected,errors=errors))
    if errors:raise RuntimeError(errors)

if __name__=="__main__":
    main()
