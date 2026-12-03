"""One paired diagnostic run per case, state and flow under the same cap."""

import argparse
from concurrent.futures import ProcessPoolExecutor, as_completed
from itertools import product
import json
import os
from pathlib import Path
from time import perf_counter

import numpy as np

from binding import PROTOCOL, bind
from runtime import Action, CASES, E, HERE, OUT, Replay, save
from search import solve

METHODS=("ordinary","greedy","chapter3")
ALL_CASES=(*CASES,E)
STATE=None
FROZEN=None
WARM_TIME=0.


def bootstrap():
    global STATE,FROZEN,WARM_TIME
    tick=perf_counter()
    gate=json.loads((OUT/"source_gate.json").read_text(encoding="utf8"))
    assert gate["authorized"]
    FROZEN, _=bind()
    STATE=json.loads((OUT/"thermal_inputs.json").read_text(encoding="utf8"))
    for x in STATE.values():
        x["action"]=Action(**x["action"])
    # Equal, problem-independent engine initialization before the measured cells.
    p=Replay(E,((20,2),))
    a=Action(*p.initial,0,0)
    s=p.make([a])
    p.thermal.run(p.slice(s,0,2))
    WARM_TIME=perf_counter()-tick


def work(case,entry,name,order,scratch):
    label=case["case_id"]
    phases=tuple(tuple(p) for p in PROTOCOL["flows"][name])
    folder=scratch/f"{label}_{entry}_{name}.json"
    if folder.exists():
        return json.loads(folder.read_text(encoding="utf8"))
    payload=[]
    history=STATE[label] if entry=="warm" else None
    for i in range(len(METHODS)):
        method=METHODS[(i+order)%len(METHODS)]
        receipt=scratch/f"{label}_{entry}_{name}_{method}.jsonl"
        if receipt.exists():
            raise RuntimeError(f"Partial recorded run requires explicit diagnosis: {receipt}")
        out,checks,trace=solve(case,phases,history,method,FROZEN,receipt)
        meta=dict(case=label,entry=entry,flow=name,position=i+1)
        out.update(**meta,worker_warmup_s=WARM_TIME,
                   expected_release_count=sum((40+load)*duration for load,duration in phases))
        payload.append([out,[meta|dict(method=method)|row for row in checks],
                           [meta|dict(method=method)|row for row in trace]])
    folder.write_text(json.dumps(payload,default=lambda x:x.item() if isinstance(x,np.generic) else x,
                                 allow_nan=False,sort_keys=True)+"\n",encoding="utf8",newline="\n")
    return payload


def run(workers,scratch):
    tick=perf_counter()
    scratch.mkdir(parents=True,exist_ok=True)
    cells=list(product(ALL_CASES,("idle","warm"),PROTOCOL["flows"]))
    found={}
    with ProcessPoolExecutor(max_workers=workers,initializer=bootstrap) as pool:
        requests={pool.submit(work,*item,i,scratch):i for i,item in enumerate(cells)}
        for f in as_completed(requests):
            i=requests[f]
            found[i]=f.result()
            x=found[i][0][0]
            print(i,x["case"],x["entry"],x["flow"],[(r[0]["method"],r[0]["delivered"],
                   round(r[0]["total_s"],2)) for r in found[i]],flush=True)
    res=[]
    trace=[]
    certs=[]
    for i in range(len(cells)):
        for a,b,c in found[i]:
            res.append(a)
            certs.extend(b)
            trace.extend(c)
    assert len(res)==90
    assert all(row["delivered"]==0 or (row["total_s"]<=60 and row["independent"]=="safe")
               for row in res)
    save(OUT,"results",res)
    if trace:
        save(OUT,"traces",trace,True)
        save(OUT,"certificates",certs,True)
    (OUT/"run_info.json").write_text(json.dumps(dict(cases=len(cells),methods=len(METHODS),
                     per_run_budget_s=60,worker_count=workers,matrix_host_wall_s=perf_counter()-tick),indent=2)+"\n",
                     encoding="utf8",newline="\n")


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--workers",type=int,default=4)
    p.add_argument("--scratch",type=Path,default=HERE/"run_checkpoint")
    args=p.parse_args()
    run(args.workers,args.scratch)
