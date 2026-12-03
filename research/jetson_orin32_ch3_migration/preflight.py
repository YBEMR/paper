"""Freeze and independently verify historical inputs before performance runs."""

from itertools import product
import json
from pathlib import Path
import sys
import subprocess
from types import SimpleNamespace

import numpy as np

from binding import bind
from runtime import (Action, CASES, CARRY, E, EPS, HERE, OUT, Replay, TAIL,
                     frequency_at, ledger, make_stream, save, setup, snapshot)
from engine import clocks, dynamic, fixed, recurrence
from thermal import Thermal, certificate_period, cert, verify_schedule
from startup_audit import run_one
from audit import IndependentTile, csv_rows


def independent_finite(problem,s,L,main):
    """Inherited independent expm with the authenticated arbitrary initial state."""
    verify_schedule(s)
    iq=problem.thermal.to_temp(problem.y0)-problem.net.ambient
    lo=hi=iq+problem.net.ambient
    power=e=0.
    blk=clocks(problem.el)
    cache={}
    for t in np.arange(0,L[1][-1]-problem.offset,2.):
        sl=problem.slice(s,t,min(t+2,problem.horizon+TAIL))
        tile=SimpleNamespace(freq=blk,intervals=list(zip(*sl)))
        runner=IndependentTile(tile,blk,problem.el,problem.net,cache)
        iq,ej,lower,upper,watts=runner.step(iq)
        lo,hi=np.maximum(lo,lower),np.maximum(hi,upper)
        e,power=e+ej,max(power,watts)
    assert abs(e-main["energy_j"])<1e-7
    assert abs(max(lo[:3])-main["hot_lo"])<1e-7
    assert abs(lo[4]-main["ttp_lo"])<1e-7
    assert {cert(lo,hi,power),main["status"]}!={"safe","hot"}
    return dict(independent=cert(lo,hi,power),independent_energy_j=e,independent_hot_hi=max(hi[:3]),
                independent_ttp_hi=hi[4],energy_error_j=abs(e-main["energy_j"]))


def read_action(r,prefix):
    return Action(float(r[prefix+"_gpu"]),float(r[prefix+"_dla"]),int(r[prefix+"_a"]),int(r[prefix+"_b"]))


def archived_choices():
    file=CARRY/"results/constant_counts.csv"
    return {r["case"]:r for r in csv_rows(file) if (r["profile"],r["policy"])==("B","carry")}


def design_action(el,th,bypass,stream):
    grid=el.capacity(60)
    valid=np.flatnonzero(grid["cap"]&grid["budget"])
    base=el.heat(grid,valid,bypass)
    energy=base.sum(axis=1)
    for k in np.argsort(energy):
        i=valid[k]
        a=Action(grid["gpu"][i],grid["dla"][i],int(grid["a"][i]),int(grid["b"][i]))
        s=fixed(stream,el,a)
        if np.any(s.end[:,3]>stream.deadline+EPS) or not recurrence(s,4,2):
            continue
        result=certificate_period(s,th,4,2)
        if result and result["startup_status"]==result["status"]=="safe":
            return a
    raise RuntimeError("No certified design-boundary history")


def history(case,witness):
    stream=make_stream("B",((60,12),))
    el,net,bypass=setup(case)
    th=Thermal(net,el,bypass)
    hot=A=None
    if witness:
        A=read_action(witness,"safe_energy")
        hot=read_action(witness,"min_energy")
    else:
        A=design_action(el,th,bypass,stream)
    assert A is not None
    tr=fixed(stream,el,A)
    assert recurrence(tr,4,2)
    valid=certificate_period(tr,th,4,2)
    check=run_one(tr,el,net,bypass,4,2)
    assert valid["status"]==valid["startup_status"]==check["independent_startup"]=="safe"
    rows=[dict(case=case["case_id"],recipe="history",action=A.text,**valid,**check)]
    if hot is not None:
        tr2=fixed(stream,el,hot)
        res=certificate_period(tr2,th,4,2)
        compare=run_one(tr2,el,net,bypass,4,2)
        target=witness["min_energy_periodic"]
        assert target==res["status"]==compare["independent_period"]
        for r,key in ((res,witness["min_energy_hot_hi"]),
                       (valid,witness["safe_energy_hot_hi"])):
            assert abs(r["hot_hi"]-float(key))<1e-7
        rows.append(dict(case=case["case_id"],recipe="minimum_energy",action=hot.text,**res,**compare))
    tau=-1/th.rate[-1]
    length=int(np.ceil(5*tau/2))*2
    plateau=th.fixed_point(ledger(tr,el,bypass,4,6))
    end4=th.run(ledger(tr,el,bypass,0,4))[0]
    end=plateau+np.exp((length-4)*th.rate)*(end4-plateau)
    entry=th.to_temp(end)
    assert np.all(entry<=th.to_temp(plateau)+1e-9)
    state=snapshot(tr,4)
    assert frequency_at(tr,4)==A.freq
    env=dict(action=A,temperature=entry.tolist(),pending=state,prior_clocks=A.freq)
    # Restart the scheduler at an earlier interior cycle, not at the study seam.
    # Verify its actual boundary state before the first optimization command.
    prep=Replay(case,((60,2),),env)
    opt=prep.make([A])
    assert snapshot(opt,4)==state and frequency_at(opt,4)==A.freq
    baseline=Replay(case,((60,4),))
    test=baseline.make([A,A])
    simple=dynamic(baseline.stream,el,[(0.,{60:A}),(2.,{60:A})])
    assert np.array_equal(test.mapped,simple.mapped)
    assert np.allclose(test.start,simple.start,rtol=0,atol=1e-10)
    assert np.allclose(test.end,simple.end,rtol=0,atol=1e-10)
    s,r,_,L,_=prep.incumbent([A])
    independent_finite(prep,s,L,r)
    ns=dict(case=case["case_id"],action=A.text,tau_s=float(tau),history_s=length,
            cycles=length//2,startup_status=valid["startup_status"],periodic_status=valid["status"],
            history_power_w=valid["power_w"],history_hot_hi=valid["hot_hi"],history_ttp_hi=valid["ttp_hi"],
            pending=len(state),running=sum(p[5]=="running" for p in state),waiting=sum(p[5]=="waiting" for p in state),
            gpu_mhz=A.gpu,dla_mhz=A.dla,temperature=env["temperature"])
    return env,ns,rows


def old_regression():
    result=subprocess.check_output([sys.executable,str(HERE/"legacy_gate.py")])
    return json.loads(result)


def write_json(name,value):
    OUT.mkdir(exist_ok=True,parents=True)
    (OUT/name).write_text(json.dumps(value,indent=2,ensure_ascii=False,default=lambda v:v.item())+"\n",
                          encoding="utf8",newline="\n")


def run():
    _,sources=bind()
    old=old_regression()
    olddata=archived_choices()
    states={}
    witness=[]
    numbers=[]
    for case in [*CASES,E]:
        key=case["case_id"]
        env,info,t=history(case,olddata.get(key))
        env["action"]=env["action"].__dict__
        states[key]=env
        numbers.append(info)
        witness.extend(t)
        print(key,info["history_s"],info["pending"],info["history_hot_hi"],flush=True)
    save(OUT,"histories",numbers)
    save(OUT,"periodic_preflight",witness)
    write_json("thermal_inputs.json",states)
    write_json("source_gate.json",dict(authorized=True,source_manifest=sources,legacy_regression=old,
                    runtime_checks=["frozen proposal entry", "physical old replay", "joint runtime vs inherited FIFO",
                                    "warm full queue seam", "continuous and independent physical history"]))


if __name__=="__main__":
    run()
