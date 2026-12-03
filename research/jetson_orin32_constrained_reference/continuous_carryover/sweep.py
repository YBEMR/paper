"""Enumerate all capacity-allowed constant-frequency quota assignments."""

import argparse
from collections import Counter
from dataclasses import replace
from itertools import product
import json

import numpy as np

from engine import (Action, CASES, EPS, OUT, PARENT, PROTOCOL, fixed, ledger, make_stream,
                    metrics, recurrence, setup, save, csv_rows)
from thermal import Thermal, certificate_period, independent, verify_schedule
from event import build_tile

LONG=((60,12),)


def action_row(r):
    return Action(float(r["gpu"]),float(r["dla"]),int(r["a"]),int(r["b"]))


def highlights(case):
    folder=PARENT/"power_evidence/results"
    data=csv_rows(folder/f'matched_{case["power_family"]}_{case["mode"]}.csv.gz')
    row=next(r for r in data if r["domain"]=="full" and r["power"]==case["power"]
             and r["timing"]==case["timing"] and r["fallback"]==case["fallback"]
             and r["thermal"]==case["thermal"] and r["ambient_c"]==case["ambient_c"]
             and r["rpa"]==case["rpa"] and r["bypass"]==case["bypass"] and r["b_per_s"]=="60")
    out={}
    for p,label in (("energy","prior_steady_energy"),("safe","prior_steady_safe_energy")):
        if row.get(p+"_gpu"):
            out[label]=Action(float(row[p+"_gpu"]),float(row[p+"_dla"]),
                              int(row[p+"_a_dla"]),int(row[p+"_b_dla"]))
    rows=[r for r in csv_rows(folder/"periodic_diagnostic.csv") if r["case_id"]==case["case_id"] and r["periodic_energy_j"]]
    a=next(r for r in rows if r["finite_energy_recipe"]=="1")
    b=next((r for r in rows if r["candidate"]=="60_hot"),None)
    for r,label in ((a,"prior_event_energy"),(b,"prior_event_cool")):
        if r:
            out[label]=Action(float(r["gpu_mhz"]),float(r["dla_mhz"]),int(r["a_dla_per_s"]),int(r["b_dla_per_s"]))
    return out


def static(output):
    a,b,c=(make_stream(name,LONG) for name in "ABC")
    assert np.array_equal(b.release,c.release) and np.array_equal(b.deadline,c.deadline)
    assert np.any(b.cut!=c.cut)
    totals=[]
    witnesses=[]
    audits=[]
    for case in CASES:
        cid=case["case_id"]
        el,net,bypass=setup(case)
        th=Thermal(net,el,bypass)
        grid=el.capacity(60)
        inherited=highlights(case)
        candidates=np.flatnonzero(grid["cap"])
        rows=[]
        local={}
        for idx in candidates:
            action=Action(grid["gpu"][idx],grid["dla"][idx],int(grid["a"][idx]),int(grid["b"][idx]))
            local[action]=int(idx)
            floor_budget=bool(grid["budget"][idx])
            point_cache={}
            sa=fixed(a,el,action)
            sb=fixed(b,el,action)
            for profile,s in (("A",sa),("B",sb),("C",replace(sb,stream=c))):
                m=metrics(s)
                point=dict(case=cid,profile=profile,gpu=action.gpu,dla=action.dla,a=action.a,b=action.b,
                           inherited_envelope_w=grid["envelope"][idx],inherited_envelope_ok=int(floor_budget),**m)
                start=4+s.stream.phase
                if m["deadline_misses"]:
                    rows.append(point|dict(periodic="deadline",strict_feasible=0))
                    continue
                strict=m["drain_misses"]==0
                same=recurrence(s,start,2)
                point.update(strict_feasible=int(strict),paired_heat_reused=0)
                if not same:
                    rows.append(point|dict(periodic="unproved_recurrence"))
                    continue
                if profile=="C" and "B" in point_cache:
                    # Identical physical releases, fixed clocks, and schedule. Recurrence
                    # is checked at both origins, so cyclic translation preserves maxima.
                    pr=point_cache["B"]
                    point["paired_heat_reused"]=1
                else:
                    pr=certificate_period(s,th,start,2)
                if profile!="C":
                    point_cache[profile]=pr
                if pr is None:
                    point.update(periodic="unproved_recurrence")
                else:
                    point.update(periodic=pr["status"],**pr)
                rows.append(point)
        save(output,f"constant_{cid}",rows,True)
        for profile,protocol in product("ABC",("drain","carry")):
            sub=[r for r in rows if r["profile"]==profile]
            true=[r for r in sub if r["deadline_misses"]==0 and (protocol=="carry" or r["strict_feasible"])]
            recurrence_rows=[r for r in true if r["periodic"] not in ("deadline","unproved_recurrence")]
            eligible=[r for r in recurrence_rows if r["inherited_envelope_ok"] and r["periodic"]!="power"]
            safe=[r for r in eligible if r["startup_status"]==r["periodic"]=="safe"]
            count=Counter(r["periodic"] for r in recurrence_rows)
            row=dict(case=cid,profile=profile,policy=protocol,registered_pairs=len(el.op["gpu"])*len(el.op["dla"]),
                     raw_quotas=len(grid["cap"]),capacity_count=len(sub),deadline_and_boundary_count=len(true),
                     recurred=len(recurrence_rows),raw_period_class_safe=count["safe"],raw_period_class_hot=count["hot"],
                     screened=len(eligible),long_safe=len(safe),post99_safe=sum(r["posterior99"]=="safe" for r in eligible),
                     max_backlog=max((r["max_backlog"] for r in true),default=0),
                     unproved_recurrence=len(true)-len(recurrence_rows))
            for name,pool in (("min_energy",eligible),("safe_energy",safe)):
                if pool:
                    w=min(pool,key=lambda r:(r["energy_j"],r["hot_hi"],r["ttp_hi"]))
                    row.update({name+"_"+k:w[k] for k in ("gpu","dla","a","b","periodic","startup_status","energy_j","hot_hi","ttp_hi")})
            totals.append(row)
        for profile,stream in zip("ABC",(a,b,c)):
            sub=[r for r in rows if r["profile"]==profile]
            options=dict(inherited)
            feasible=[r for r in sub if r["inherited_envelope_ok"] and r["periodic"] in ("hot","safe","unresolved")]
            for label,key,safe in (
                ("current_energy","energy_j",False),("current_cool","hot_hi",False),("current_safe","energy_j",True)):
                pool=[r for r in feasible if not safe or r["periodic"]==r["startup_status"]=="safe"]
                if pool:
                    options[label]=action_row(min(pool,key=lambda r:(r[key],r["energy_j"])))
            for label,action in options.items():
                q=fixed(stream,el,action)
                m=metrics(q)
                sel=next((r for r in sub if action_row(r)==action),None)
                witness=dict(case=cid,profile=profile,label=label,gpu=action.gpu,dla=action.dla,a=action.a,b=action.b,
                             **m,found_in_capacity=int(action in local))
                if profile=="A":
                    old=build_tile(label,el,*action.freq,action.a,action.b,60,bypass)
                    witness["old_drained"]=int(old is not None)
                    assert (old is not None)==(m["deadline_misses"]==m["drain_misses"]==0)
                    if old is not None:
                        for op in old.tasks:
                            j=("pre","main","fallback","post").index("pre" if op["stage"]=="pre" else
                               "post" if op["stage"]=="post" else "fallback" if op["stage"]=="gpu_fallback" else "main")
                            assert abs(q.start[op["request"],j]-op["start_s"])<1e-9
                            assert abs(q.end[op["request"],j]-op["end_s"])<1e-9
                if sel and "status" in sel:
                    witness.update({k:sel[k] for k in ("status","startup_status","hot_hi","ttp_hi","energy_j","power_w")})
                    audited=independent(q,th,4+stream.phase,6+stream.phase,True)
                    assert {sel["status"],audited["status"]}!={"safe","hot"}
                    audits.append(dict(case=cid,profile=profile,label=label,primary=sel["status"],**audited))
                witnesses.append(witness)
        print(cid,len(candidates),[(r["profile"],r["policy"],r["deadline_and_boundary_count"],r["long_safe"])
                                     for r in totals if r["case"]==cid],flush=True)
    save(output,"constant_counts",totals)
    save(output,"constant_witnesses",witnesses)
    if audits:
        save(output,"constant_independent",audits)


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--output",type=lambda name:OUT.parent/name,default=OUT)
    static(p.parse_args().output)
