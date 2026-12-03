"""Independently certify selected cold-start-to-period transitions."""

import argparse
from itertools import product
from types import SimpleNamespace

import numpy as np

from engine import CASES, LIMIT, OUT, clocks, csv_rows, dynamic, fixed, ledger, make_stream, save, setup
from audit import IndependentTile
from sweep import action_row
from templates import saved_action, sequence
from thermal import cert, verify_schedule


def crosscheck(s,L,el,bypass):
    """Replay active operations and clock changes at midpoints, unsigned by ledger edges."""
    a,b,q=L
    worst=0.
    for j in range(0,len(a),max(1,len(a)//45)):
        t=(a[j]+b[j])/2
        freq=list(s.initial)
        sw=np.zeros(6)
        for begin,end,r,f in s.switches:
            if begin<=t:
                freq[r-1]=f
            if begin<=t<end:
                from engine import SERVICE
                sw[r]+=SERVICE["switch_extra_w"][r-1]
        p=el.base_w(*freq,bypass)+sw
        start,end=np.where((s.start<=t)&(s.end>t)&(s.lane>=0))
        for i,k in zip(start,end):
            r=s.lane[i,k]
            p[0 if r==3 else r]+=s.watts[i,k]
        worst=max(worst,float(np.max(np.abs(p-q[j]))))
    assert worst<1e-8
    return worst


def run_one(s,el,net,bypass,first,duration):
    slack=verify_schedule(s)
    freq=clocks(el)
    cache={}
    peak=0.
    independent_idle=net.steady(el.base_w(*freq,bypass),0)[0]-net.ambient
    L=ledger(s,el,bypass,first,first+duration)
    P=IndependentTile(SimpleNamespace(freq=freq,intervals=list(zip(*L))),freq,el,net,cache)
    m=P.xops[-1]
    periodic=np.linalg.solve(np.eye(6)-m[:6,:6],m[:6,7])
    _,_,period_lower,period_upper,period_watts=P.step(periodic)
    pstatus=cert(period_lower,period_upper,period_watts)
    audit_error=crosscheck(s,L,el,bypass)
    state=independent_idle
    lo=hi=state+net.ambient
    for t in np.arange(0,first,2):
        prefix=ledger(s,el,bypass,t,min(t+2,first))
        part=IndependentTile(SimpleNamespace(freq=freq,intervals=list(zip(*prefix))),freq,el,net,cache)
        state,e,l,h,w=part.step(state)
        lo,hi,peak=np.maximum(l,lo),np.maximum(h,hi),max(peak,w)
    startup="unresolved"
    for n in range(17):
        if np.all(state<=periodic+1e-10):
            startup=cert(np.maximum(lo,period_lower),np.maximum(hi,period_upper)+1e-9,max(peak,period_watts))
            break
        state,e,l,h,w=P.step(state)
        lo,hi,peak=np.maximum(l,lo),np.maximum(h,hi),max(peak,w)
    if np.any(np.maximum(lo,period_lower)>LIMIT+1e-6):
        startup="hot"
    return dict(independent_period=pstatus,independent_startup=startup,
        independently_proved_order=int(n<16 or np.all(state<=periodic+1e-10)),extra_cycles=n,
        period_hot_upper_c=max(period_upper[:3]),period_ttp_upper_c=period_upper[4],
        min_deadline_slack_s=slack,ledger_midpoint_error_w=audit_error)


def run(output):
    constants=csv_rows(output/"constant_witnesses.csv")
    templates=csv_rows(output/"template_counts.csv")
    verified=[]
    for case,k in product(CASES,"ABC"):
        el,net,bypass=setup(case)
        cid=case["case_id"]
        s=make_stream(k,((60,12),))
        for r in constants:
            if (r["case"],r["profile"])!=(cid,k) or r["label"] not in ("current_energy","current_safe"):
                continue
            choice=fixed(s,el,action_row(r))
            check=run_one(choice,el,net,bypass,4+s.phase,2)
            assert {r["startup_status"],check["independent_startup"]}!={"safe","hot"}
            verified.append(dict(case=cid,profile=k,recipe=r["label"],primary_startup=r["startup_status"],**check))
        if k!="A":
            ts=make_stream(k,((60,20),))
            r=next(z for z in templates if (z["case"],z["profile"])==(cid,k))
            if r.get("safe_distinct_action0"):
                actions=[saved_action(r["safe_distinct_action"+str(i)]) for i in range(2)]
                schedule=dynamic(ts,el,sequence(ts,actions),float(r["safe_distinct_offset"]))
                check=run_one(schedule,el,net,bypass,8+ts.phase,4)
                assert check["independent_period"]==check["independent_startup"]=="safe"
                verified.append(dict(case=cid,profile=k,recipe="safe_distinct_two_window",primary_startup="safe",**check))
    save(output,"startup_independent",verified)
    print("Independent startup witnesses",len(verified),flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--output",type=lambda name:OUT.parent/name,default=OUT)
    run(p.parse_args().output)
