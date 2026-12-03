"""Recompute stage power, energy accounting, and ledger time-rounding bounds."""

import json

import numpy as np

from binding import PROTOCOL, bind
from runtime import Action, CASES, E, OUT, EPS, TAIL, Replay, save
from engine import SERVICE
from search import Candidates
from thermal import verify_schedule
from audit import csv_rows


def plan(text):
    out=[]
    for act in text.split("|"):
        clocks,quotas=act.split(":")
        g,d=map(float,clocks.split("/"))
        a,b=map(int,quotas.split("/"))
        out.append(Action(g,d,a,b))
    return out


def audit(s,p):
    cut=p.offset
    end=cut+p.horizon+TAIL
    true_verify=verify_schedule(s)
    k=s.stream.kind
    m=s.mapped
    if p.el.fallback:
        expected=m!=0
        assert np.array_equal(s.lane[:,2]==1,expected)
        assert np.all(s.start[expected,2]>=s.end[expected,1]-EPS)
        assert np.all(s.start[expected,3]>=s.end[expected,2]-EPS)
    else:
        assert np.all(s.lane[:,2]==-1)
    ids,steps=np.where(s.lane>=0)
    start=s.start[ids,steps]
    finish=s.end[ids,steps]
    equivalents=[]
    for j,r in enumerate((1,2)):
        switches=[(b,f) for a,b,device,f in s.switches if r==device]
        times=np.array([b for b,f in switches])
        freqs=[s.initial[j],*(f for b,f in switches)]
        domain=(p.gpus,p.dlas)[j]
        indices=np.array([domain.index(f) for f in freqs])
        equivalents.append(indices[np.searchsorted(times,start+EPS,side="right")])
    a,b=equivalents
    real=p.dt[a,b,k[ids],m[ids],steps]
    w=p.w[a,b,k[ids],m[ids],steps]
    assert np.max(abs(finish-start-real))<1e-10
    assert np.max(abs(s.watts[ids,steps]-w))<1e-12
    durations=np.maximum(0,np.minimum(finish,end)-np.maximum(start,cut))
    active=durations*w
    lane=s.lane[ids,steps]
    cpu=float(sum(active[(lane==0)|(lane==3)]))
    fallback=float(sum(active[steps==2]))
    gpu=float(sum(active[(lane==1)&(steps==1)]))
    dla=float(sum(active[lane==2]))
    idle=0.
    transition=0.
    for r,name in ((1,"gpu"),(2,"dla")):
        clock=s.initial[r-1]
        left=0.
        for lo,hi,device,rate in s.switches:
            if device!=r:
                continue
            idle+=p.el.idle(name,clock)*max(0.,min(lo,end)-max(left,cut))
            transition+=SERVICE["switch_extra_w"][r-1]*max(0.,min(hi,end)-max(lo,cut))
            left,clock=lo,rate
        idle+=p.el.idle(name,clock)*max(0.,end-max(left,cut))
    background=p.el.power["background"]*(end-cut)
    exact=cpu+gpu+dla+fallback+idle+transition+background
    heat=p.slice(s,0,p.horizon+TAIL)
    ledger_j=float((heat[1]-heat[0])@heat[2].sum(axis=1))
    # Each rounded power edge moves by at most 5 ps (1 ps causal timestamp
    # merging). Positive, substochastic zero-feedback thermal flow cannot
    # amplify a temperature infinity-norm error from these shifted edges.
    events=2*int(np.sum(durations>0))+2*len(s.switches)+2
    energy_bound=events*6e-12*40
    c_bound=energy_bound/min(p.net.c)
    assert abs(exact-ledger_j)<energy_bound
    return dict(total_analytic_j=exact,certification_ledger_j=ledger_j,
                ledger_residue_j=abs(exact-ledger_j),quantization_energy_bound_j=energy_bound,
                quantization_temperature_bound_k=c_bound,background_j=background,pre_post_cpu_j=cpu,
                gpu_main_j=gpu,dla_main_j=dla,gpu_fallback_j=fallback,
                gpu_fallback_operations=int(np.sum((steps==2)&(durations>0))),
                gpu_fallback_total_s=float(sum(durations[steps==2])),
                open_idle_j=idle,switch_j=transition,deadline_minimum_s=true_verify)


def run():
    all_cases={c["case_id"]:c for c in (*CASES,E)}
    states=json.loads((OUT/"thermal_inputs.json").read_text(encoding="utf8"))
    for x in states.values():
        x["action"]=Action(**x["action"])
    checks=[]
    for line in csv_rows(OUT/"results.csv"):
        if not line.get("recipe"):
            continue
        case,state,name=line["case"],line["entry"],line["flow"]
        p=Replay(all_cases[case],tuple(tuple(x) for x in PROTOCOL["flows"][name]),
                 states[case] if state=="warm" else None)
        s=p.make(plan(line["recipe"]))
        a=audit(s,p)
        assert abs(a["certification_ledger_j"]-float(line["energy_j"]))<1e-7
        count=int(np.sum(s.stream.release>=p.offset-EPS))
        assert count==int(line["expected_release_count"])
        checks.append(dict(case=case,entry=state,flow=name,method=line["method"],
                           head_request_count=count,**a))
    save(OUT,"physical_audit",checks)
    frozen,_=bind()
    capacity=[]
    for case in all_cases.values():
        p=Replay(case,((20,2),(40,2),(60,2)))
        Candidates(p,frozen)
        for load in (20,40,60):
            grid=p.el.capacity(load)
            capacity.append(dict(case=case["case_id"],b_per_s=load,frequency_pairs=len(p.lookup),
                raw_quotas=len(grid["cap"]),stage_capacity_allowed=int(sum(grid["cap"])),
                joint_40w_candidates=int(sum(grid["cap"]&grid["budget"])),
                includes_gpu_fallback=int(p.el.fallback)))
    save(OUT,"capacity_audit",capacity)


if __name__=="__main__":
    run()
