"""Isolated, single-issuance experiment with the registered 60-second supervisor."""
import argparse
from concurrent.futures import ProcessPoolExecutor
import hashlib
import inspect
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import traceback

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/"ch3_formal_energy_evaluation"))
import run_formal as old
import ablation_switches as switches
from ablation_switches import ARMS, install

RUNFILES=("run_ablation.py","run_ablation.sh","ablation_switches.py")
GATES=("config/candidate_pools.json","config/registry_gate.json","config/ablation_runtime.json")


def manifest(tr, rows):
    import simplified
    api=tr.m.RUN[0]
    funcs=dict(native_expand=simplified.expand,selector=tr.make,retain=api.e.build,
               diverse=api.e.diverse,terminal=api.e.ranking,flow=api.Flow,extension=api.Flow.extension,
               search=tr.f.search,coordinator=tr.paired.baseline,select=tr.paired.online.select,
               representatives=tr.paired.online.v2.representatives,hot_select=tr.paired.online.nominees,
               safe=tr.cold.refine_safe,direct=tr.cold.direct,optimize=tr.m.optimize,
               solve=tr.m.optimize.__globals__["solve"],certificate=api.Flow.certify,
               accept=tr.f.strict,driver=dispatch,isolated_switch=install,quota_risk=switches.expansion,
               keep=switches.keep_states,cluster=switches.clustered,measurement=old.dispatch)
    def identify(fn):
        path=Path(inspect.getsourcefile(fn))
        return dict(function=fn.__qualname__,file=str(path),file_sha256=old.sha(path),
                    source_sha256=hashlib.sha256(inspect.getsource(fn).encode()).hexdigest())
    changes=([],["selector","quota_risk"],["native_expand","quota_risk"],["retain","keep"],
             ["search","coordinator"],["direct","optimize"],["extension","cluster"],
             ["select"],["select","representatives"])
    return dict(passed=True,source={k:identify(v) for k,v in funcs.items()},
                same_physics="config/ablation_runtime.json",same_input="inputs/requests.csv",
                execution="old.monitored -> WarmChild -> dispatch -> old.dispatch(Proposed) -> Ch3-60/R -> transfer.main(A)",
                arms={a:dict(intervened=roles,bindings=rows[a]["bindings"],neutral_evidence=rows[a]["receipt"])
                      for a,roles in zip(ARMS,changes)})


def dispatch(code,arm,cap,dest):
    import route
    install(route.tr,arm,dest)
    old.dispatch(code,"Proposed",cap,dest)


def order(index,rep):
    start=index+3*(rep-1)
    sign=-1 if rep==2 else 1
    return [ARMS[(start+sign*j)%9] for j in range(9)]


def admission(arm,core):
    row=old.admission(arm,core)
    dest=old.unit.ROOT/"admission"/arm
    bound=old.unit_log(dest/"bindings.jsonl")
    groups=old.unit_log(dest/"candidate_groups.jsonl")
    beam=old.unit_log(dest/"beam.jsonl")
    dp=old.unit_log(dest/"optimization.jsonl")
    assert len(bound)==1 and bound[0]["arm"]==arm and groups and beam
    assert all(g["valid"]+g["timing"]+g["duplicate"]==g["slots"] for g in groups)
    assert all(len(b["states"])==min(b["pool"],b["width"]) for b in beam)
    if arm=="No-Global-DVFS":
        assert not dp and not (dest/"refine.jsonl").exists()
    else:
        assert any(r["event"]=="solve_begin" and r["thermal"]==(arm!="No-Thermal-DVFS") for r in dp), (arm,dp)
    row.update(bindings=bound[0],candidate_groups=len(groups),beams=len(beam),dp_events=len(dp))
    return row


def lane(index,core):
    code=old.unit.CASES[index]
    path=old.unit.ROOT/"formal"/code
    path.mkdir(parents=True,exist_ok=False)
    i=0
    for rep in (1,2,3):
        for arm in order(index,rep):
            i+=1
            row=old.monitored(code,arm,rep,path/f"r{rep}-{arm}",core,i)
            print(code,rep,arm,row["reason"],round(row["wall"],3),flush=True)
    old.unit.control.save(path/"account.json",dict(cells=i,cpu_s=old.unit.control.spent()))


def check_freeze(commit):
    cwd=HERE.parents[1]
    for name in (*RUNFILES,"PROTOCOL.md","inputs/requests.csv","check_candidate_pools.py",
                 *GATES,"config/admission.json","config/interventions.json"):
        p=HERE/name
        identifier=commit+":"+str(p.relative_to(cwd))
        blob=subprocess.check_output(["git","-C",str(cwd),"show",identifier])
        assert p.read_bytes().replace(b"\r\n",b"\n")==blob.replace(b"\r\n",b"\n"),name
    proof=json.loads((old.BASE/"admission_pass.json").read_bytes())
    assert proof==json.loads((HERE/"config/admission.json").read_bytes()) and proof["passed"]
    assert proof["sha256"]=={n:old.sha(HERE/n) for n in RUNFILES}
    for name in GATES[:2]:
        assert json.loads((HERE/name).read_text())["passed"],name
    assert json.loads((HERE/GATES[2]).read_text())["comparison"]["passed"]


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("action",choices=("preflight","formal"))
    parser.add_argument("--freeze")
    args=parser.parse_args()
    formal=args.action=="formal"
    base=old.BASE
    base.mkdir(exist_ok=True)
    if formal:
        assert args.freeze and len(args.freeze)==40
        check_freeze(args.freeze)
        (base/"issued.lock").touch(exist_ok=False)
        root=base
    else:
        root=base/f"preflight-{time.time_ns()}"
        root.mkdir(exist_ok=False)
    allowed=os.sched_getaffinity(0)
    selected=old.cores()
    start=time.perf_counter()
    items=old.prepare(root,selected)
    import route
    route.tr.main=dispatch
    spent=old.unit.control.spent
    save=old.unit.control.save
    prep=spent()
    save(root/"preparation_account.json",dict(cpu_s=prep,wall_s=time.perf_counter()-start,cores=selected,
        formal=formal,input_hashes={o["id"]:o["input_sha256"] for o in items}))
    os.sched_setaffinity(0,allowed)
    errors={}
    rows={}
    launch=time.perf_counter()
    subjects=list(range(12)) if formal else list(ARMS)
    for begin in range(0,len(subjects),len(selected)):
        group=subjects[begin:begin+len(selected)]
        with ProcessPoolExecutor(len(group),mp_context=old.FORK) as pool:
            jobs={x:pool.submit(lane if formal else admission,x,selected[i]) for i,x in enumerate(group)}
            for x,job in jobs.items():
                try:
                    rows[x]=job.result()
                except Exception:
                    errors[str(x)]=traceback.format_exc()
                    print("ERROR",x,errors[str(x)],flush=True)
        print("wave",begin//len(selected)+1,"closed",flush=True)
    if formal:
        save(root/"formal_account.json",dict(cpu_s=spent()-prep,elapsed_parallel_s=time.perf_counter()-launch,
             nominal=324*60,cores=selected,source=args.freeze,errors=errors))
    else:
        report=dict(passed=not errors,errors=errors,cells=rows,root=str(root),cpu_s=spent(),
                    wall_s=time.perf_counter()-start,sha256={n:old.sha(HERE/n) for n in RUNFILES})
        save(root/"admission.json",report)
        if not errors:
            save(HERE/"config/interventions.json",manifest(route.tr,rows))
            save(base/"admission_pass.json",report)
            save(HERE/"config/admission.json",report)
    if errors:
        raise RuntimeError(errors)


if __name__=="__main__":
    main()

