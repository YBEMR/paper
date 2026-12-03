"""Run the registered finite-flow matrix with per-method certified receipts."""

import argparse
from concurrent.futures import ProcessPoolExecutor, as_completed
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
from time import perf_counter

import numpy as np

from model import (Action, HERE, MIG, OUT, REG, VariableReplay, bind, configure, csv_rows,
                   model_key, save, scheduler_methods, setup)
from dp import refine

METHODS=("ordinary","greedy","chapter3")
FROZEN=None
STATE=None
WARM_S=0.


def bootstrap():
    global FROZEN,STATE,WARM_S
    start=perf_counter()
    assert json.loads((OUT/"preflight_pass.json").read_text(encoding="utf8"))["passed"]
    FROZEN,_=bind()
    STATE=json.loads((OUT/"history_state.json").read_text(encoding="utf8"))
    for s in STATE.values():
        s["action"]=Action(**s["action"])
    v=configure()[-1]
    scheduler_methods(v,refine)
    p=VariableReplay(v,((20,2),),None)
    s=p.make([Action(*p.initial,0,0)]*2)
    p.thermal.run(p.slice(s,0,2))
    WARM_S=perf_counter()-start


def cell(v,entry,flow,methods,scratch):
    phases=tuple(tuple(x) for x in REG["flows"][flow])
    history=STATE[v["label"]] if entry=="warm" else None
    solve=scheduler_methods(v,refine)
    key=sha256(repr((model_key(v),entry,flow)).encode()).hexdigest()[:16]
    found={}
    for position,method in enumerate(methods,1):
        path=scratch/f"{key}_{method}.json"
        receipt=scratch/f"{key}_{method}.jsonl"
        if path.exists():
            found[method]=json.loads(path.read_text(encoding="utf8"))
            continue
        if receipt.exists():
            raise RuntimeError(f"Partial run must be diagnosed before repeating {receipt}")
        result,checks,trace=solve(v["case"],phases,history,method,FROZEN,receipt)
        if result["delivered"]:
            assert result["total_s"]<=60 and result["independent"]=="safe"
            assert any(json.loads(s)["event"]=="final_receipt" for s in receipt.read_text(encoding="utf8").splitlines())
        result.update(position=position,worker_warmup_s=WARM_S,
                      expected_release_count=sum((40+b)*d for b,d in phases))
        payload=[result,checks,trace]
        temp=path.with_suffix(".writing")
        temp.write_text(json.dumps(payload,default=lambda x:x.item(),allow_nan=False)+"\n",
                        encoding="utf8",newline="\n")
        temp.replace(path)
        found[method]=payload
    return found


def common_meter(result,v):
    energy=result.get("energy_j","")
    if energy=="":
        return ""
    extra=.3-max(v["deadline"])
    if extra<=1e-12:
        return float(energy)
    el,_,bypass=setup(v["case"])
    clocks=tuple(map(float,result["recipe"].split("|")[-1].split(":")[0].split("/")))
    # Every request and any commanded frequency change have finished by the
    # shorter true reporting boundary. At beta=0, extension is idle energy.
    return float(energy)+extra*float(np.sum(el.base_w(*clocks,bypass)))


def methods_for(v):
    return METHODS if v["stage"] in ("base","nominal") else (
        METHODS[:2] if v["stage"]=="no_fallback" else METHODS[:1])


def run(workers,scratch):
    start=perf_counter()
    scratch.mkdir(parents=True,exist_ok=True)
    variants=configure()
    archived={(r["case"],r["entry"],r["flow"],r["method"]):r
              for r in csv_rows(MIG/"results"/"results.csv")}
    jobs={}
    matrix=[]
    for v,entry,flow in product(variants,("idle","warm"),REG["flows"]):
        key=(model_key(v),entry,flow)
        methods=methods_for(v)
        matrix.append((v,entry,flow,methods,key))
        if v["stage"]!="base":
            if key not in jobs:
                jobs[key]=(v,set())
            jobs[key][1].update(methods)
    done={}
    with ProcessPoolExecutor(max_workers=workers,initializer=bootstrap) as pool:
        futures={}
        for i,(key,(v,selected)) in enumerate(jobs.items()):
            order=METHODS[i%3:]+METHODS[:i%3]
            methods=[m for m in order if m in selected]
            futures[pool.submit(cell,v,key[1],key[2],methods,scratch)]=key
        for future in as_completed(futures):
            key=futures[future]
            done[key]=r=future.result()
            print(len(done),"/",len(jobs),jobs[key][0]["label"],key[1],key[2],
                  [(m,p[0]["delivered"],round(p[0]["total_s"],2)) for m,p in r.items()],flush=True)
    results=[]
    certs=[]
    traces=[]
    for v,entry,flow,methods,key in matrix:
        for method in methods:
            meta=dict(variant=v["label"],case=v["anchor"],entry=entry,flow=flow,method=method,
                      window_s=v["window"],a_deadline_s=v["deadline"][0],b_deadline_s=v["deadline"][1],
                      terminal_s=16+max(v["deadline"]))
            if v["stage"]=="base":
                result=archived[v["anchor"],entry,flow,method]
                measurements="frozen_first_migration"
            else:
                result,checks,trace=done[key][method]
                certs.extend(meta|x for x in checks)
                traces.extend(meta|x for x in trace)
                measurements="shared_identical_cell" if v["label"]!=jobs[key][0]["label"] else "new"
            results.append(result|meta|dict(energy_common_16p30_j=common_meter(result,v),origin=measurements))
    save(OUT,"finite_results",results)
    save(OUT,"finite_certificates",certs,True)
    save(OUT,"finite_traces",traces,True)
    (OUT/"run_info.json").write_text(json.dumps(dict(matrix_rows=len(results),unique_new_cells=len(jobs),
        unique_new_methods=sum(len(m) for _,m in jobs.values()),workers=workers,cap_s=60,
        wall_s=perf_counter()-start,terminal_constraint=False),indent=2)+"\n",encoding="utf8",newline="\n")


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--workers",type=int,default=5)
    parser.add_argument("--scratch",type=Path,default=HERE.parent.parent/"simplification_cells")
    args=parser.parse_args()
    run(args.workers,args.scratch)
