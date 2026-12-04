"""Cross the frozen Jetson task and thermal assets using a shared electric event menu."""

import argparse
from collections import Counter, defaultdict
from copy import copy
import csv
from dataclasses import replace
from functools import lru_cache
import gzip
from itertools import product
from io import StringIO
import json
from pathlib import Path
import subprocess
import sys

import numpy as np
from scipy.optimize import linprog

HERE = Path(__file__).resolve().parent
OUT = HERE / "results"
RES = HERE.parent
REG = json.loads((HERE/"REGISTRATION.json").read_text(encoding="utf8"))
PROFILE = RES/"jetson_task_profile_screening"
THERMAL = RES/"jetson_orin32_local_thermal_reconstruction"
DYNAMIC = RES/"jetson_orin32_ch3_dynamic_feasibility"
SERVICE = RES/"jetson_orin32_service_envelope"
NOMINAL = RES/"jetson_orin32_model_simplification"
sys.path[:0] = [str(THERMAL), str(PROFILE)]
from reconstruct import (CASES, NODES, Action, CapacityModel, Replay, Thermal,
                         candidates, legal_history, physical, validate)
from replay import ThermalReplay, decode, recipe_text
from physical_screen import resolved, event_platform, maximum_mix, TOL
from evidence import stream

MODELS = REG["heat_models"]
PAIRS = REG["pairs"]
FAMILIES = REG["power_families"]
LIMITS = np.array([97,97,97,np.inf,80,np.inf])


def read(path):
    return json.loads(path.read_text(encoding="utf8"))


def csv_rows(path):
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rt", newline="", encoding="utf8") as f:
        return list(csv.DictReader(f))


def save(path, records):
    if not records:
        return
    path.parent.mkdir(exist_ok=True, parents=True)
    columns = list(dict.fromkeys(k for row in records for k in row))
    with StringIO(newline="") as handle:
        writer = csv.DictWriter(handle, columns, lineterminator="\n")
        writer.writeheader()
        writer.writerows(records)
        raw = handle.getvalue().encode("utf8")
    path.write_bytes(gzip.compress(raw, mtime=0) if path.suffix == ".gz" else raw)


def write(path, data):
    path.parent.mkdir(exist_ok=True, parents=True)
    path.write_text(json.dumps(data, ensure_ascii=False,indent=2)+"\n",encoding="utf8",newline="\n")


def asset_paths():
    return {
        "profiles":[PROFILE/"physical_screen.py", PROFILE/"results/archet_profiles.csv", PROFILE/"results/selected_pairs.json",
                    PROFILE/"results/static_envelope.csv", PROFILE/"results/histories.json",
                    PROFILE/"results/capacity_normalization.csv", PROFILE/"results/event_certificates.csv"],
        "thermal":[THERMAL/"reconstruct.py", THERMAL/"replay.py", THERMAL/"results/models.json",
                   THERMAL/"results/event_replay.csv.gz", THERMAL/"results/steady_diagnosis.csv"],
        "dynamic":[DYNAMIC/"REGISTRATION.json", DYNAMIC/"results/mechanism_results.csv", DYNAMIC/"results/hard_results.csv",
                   DYNAMIC/"results/catalog.json"],
        "service":[SERVICE/"results/certified_histories.json"],
        "nominal":[NOMINAL/"NOMINAL.json", NOMINAL/"results/resolved_models.json"],
    }


def verify_assets():
    report = []
    for name, paths in asset_paths().items():
        ref = REG["frozen"][name]
        for path in paths:
            relative = path.relative_to(RES.parent).as_posix()
            expected = subprocess.check_output(["git","--no-lazy-fetch","rev-parse",f"{ref}:{relative}"],cwd=HERE,
                                               text=True).strip()
            current = subprocess.check_output(["git","hash-object",relative],cwd=RES.parent,text=True).strip()
            assert current == expected, (relative, current, expected)
            report.append(dict(commit=ref,path=relative,blob=current))
    return report


def sources():
    paper = csv_rows(PROFILE/"results/archet_profiles.csv")
    deck = {}
    for mode in ("MAXN","15W"):
        rows = [r for r in paper if (r["board"],r["memory_gb"],r["power_mode"])==("AGX","32",mode)]
        deck[mode] = {(r["network"],r["target"].lower()):r | {"module_equiv_w":float(r["module_equiv_w"])}
                      for r in rows}
        assert len(deck[mode]) == 10
    return deck["MAXN"],deck["15W"]


def text_action(action):
    return action.text if action else ""


@lru_cache
def model_data(pair, family, mode, rpa):
    key = mode,rpa
    hi,lo = sources()
    profiles = read(PROFILE/"results/selected_pairs.json")
    record = resolved(key,profiles[pair],family,hi,lo)
    electrical = event_platform(key,record)
    assert electrical.el.alpha == 0. and electrical.bypass == 0.
    if pair == "frozen" and family == "uniform":
        exact = event_platform(key,CASES[key])
        assert np.allclose(electrical.dt,exact.dt,atol=1e-12,rtol=0)
        np.testing.assert_array_equal(electrical.w,exact.w)
    archived = {(r["mode"],r["rpa"],r["id"]):r for r in read(THERMAL/"results/models.json")}
    variants = {}
    for c in candidates(key):
        if c.name not in MODELS:
            continue
        validate(key,c)
        old = archived[mode,rpa,c.name]
        np.testing.assert_array_equal(c.g,old["conductance_w_k"])
        np.testing.assert_array_equal(c.c,old["capacity_j_k"])
        p = copy(electrical)
        p.net = replace(p.net,g=c.g,c=c.c,local_r=c.local_r)
        p.thermal = Thermal(p.net,p.el,p.bypass)
        variants[c.name] = p
    return record,CapacityModel(record),variants


@lru_cache
def mix_bounds(pair,family,mode):
    _, grid, _ = model_data(pair,family,mode,"0.75")
    ratios = [(1,1),*[tuple(q) for q in REG["normalized_mixture_ratios"]]]
    return {q:maximum_mix(grid,q) for q in ratios}


def phase_book(pair,mode):
    base = mix_bounds(pair,"uniform",mode)
    normalized = {f"norm{f}":(base[1,1]*f//100,)*2 for f in REG["normalization_percent"]}
    scenarios = {f"raw_b{b}":((40,b,16),) for b in REG["raw_constant_B"]}
    old = read(DYNAMIC/"REGISTRATION.json")["finite"]
    for r in old:
        if r["mode"]==mode and r["entry"]=="idle" and r["rpa"]=="1":
            scenarios[r["flow"]]=tuple(map(tuple,r["phases"]))
    scenarios.update({name:((*ab,16),) for name,ab in normalized.items()})
    scenarios["norm_switch"] = ((*normalized["norm65"],8),(*normalized["norm95"],8))
    scenarios["norm_reverse"] = tuple(reversed(scenarios["norm_switch"]))
    mixtures = [tuple((base[tuple(q)]*REG["normalized_mixture_percent"]//100)*n for n in q)
                for q in REG["normalized_mixture_ratios"]]
    scenarios["norm_mix_forward"] = tuple((*q,8) for q in mixtures)
    scenarios["norm_mix_reverse"] = tuple(reversed(scenarios["norm_mix_forward"]))
    assert len(scenarios)==17
    return scenarios


def action(row):
    g,d,a,b = row
    return Action(float(g),float(d),int(a),int(b))


def describe(grid,index,temp,energy,margin,prefix):
    if index is None:
        return {}
    act = action(grid.quota[index])
    t = temp[index]
    return {prefix+"_action":act.text,prefix+"_avg_w":float(energy[index]),
            prefix+"_hot_c":float(max(t[:3])),prefix+"_ttp_c":float(t[4]),
            prefix+"_margin_c":float(-margin[index]),
            **{prefix+"_"+n+"_w":float(x) for n,x in zip(NODES,grid.heat[index])}}


@lru_cache
def old_steady():
    paths = [PROFILE/"results/static_envelope.csv",THERMAL/"results/steady_diagnosis.csv"]
    merged = {}
    for p, path in enumerate(paths):
        for r in csv_rows(path):
            pair = r["pair"] if p==0 else "frozen"
            heat = r["model"] if p else "frozen"
            family = r["power_family"] if p==0 else "uniform"
            k = pair,family,r["mode"],r["rpa"],heat,int(r["a"]),int(r["b"])
            info = dict(path=path.relative_to(RES).as_posix(), admissible=int(r["admissible"]),
                        safe97=int(r["safe_quotas"] if p==0 else r["safe97"]),
                        low_w=r.get("energy_avg_w" if p==0 else "minimum_energy_avg_w",""))
            merged[k]=info
    return merged


@lru_cache
def steady(pair,family,mode,rpa,rate):
    _,capacity,variants = model_data(pair,family,mode,rpa)
    grid = capacity.grid(*rate)
    ids = np.flatnonzero(grid.allowed)
    menu = {}
    audit = []
    for name,p in variants.items():
        meta = dict(pair=pair,power_family=family,mode=mode,rpa=rpa,heat_model=name,a=rate[0],b=rate[1])
        old = old_steady().get((pair,family,mode,rpa,name,*rate))
        if len(ids)==0:
            audit.append(meta | dict(category="D",capacity=int(grid.capacity.sum()),admissible=0,safe97=0,
                                     infeasible="power" if grid.capacity.any() else "capacity"))
            continue
        temp = np.full(grid.heat.shape,np.nan)
        temp[ids] = np.linalg.solve(p.net.g,grid.heat[ids].T).T+p.net.ambient
        energy = grid.heat.sum(axis=1)
        margin = (temp-LIMITS).max(1)
        assert np.allclose(temp[ids,4],p.net.ambient+float(rpa)*energy[ids],atol=1e-10)
        safe = ids[margin[ids]<=TOL]
        tie = ids[energy[ids]<=energy[ids].min()+TOL]
        emin = tie[np.argmin(margin[tie])]
        best_safe = None if not len(safe) else safe[np.lexsort((margin[safe],energy[safe]))[0]]
        thermal = ids[np.lexsort((energy[ids],margin[ids]))[0]]
        balance = ids[np.lexsort((energy[ids],grid.utilization[ids].max(1)))[0]]
        roles = {"energy":action(grid.quota[emin]),"thermal":action(grid.quota[thermal]),
                 "capacity_balance":action(grid.quota[balance]),
                 "safe_energy":None if best_safe is None else action(grid.quota[best_safe])}
        menu[name] = roles
        klass = "A" if margin[emin]<=TOL else "B" if len(safe) else "C"
        n99 = int(((temp[ids,:3].max(1)<=99+TOL)&(temp[ids,4]<=80+TOL)).sum())
        if old:
            assert old["admissible"]==len(ids) and old["safe97"]==len(safe), (meta, old)
            assert abs(float(old["low_w"])-energy[emin])<1e-7
        audit.append(meta | dict(category=klass,capacity=int(grid.capacity.sum()),admissible=len(ids),
            safe97=len(safe),safe99=n99,prior_source=old["path"] if old else "",
            **describe(grid,emin,temp,energy,margin,"minimum_energy"),
            **describe(grid,best_safe,temp,energy,margin,"minimum_safe_energy")))
    return grid, menu, audit


def weak_nonthermal_proof(platform, phases):
    # Independently fastest lane on all permitted frequencies over-relaxes one-window DVFS.
    lanes = tuple(np.where(platform.lane==l,platform.dt,0.).sum(axis=-1).min(axis=(0,1)) for l in range(4))
    service = np.stack(lanes,axis=2)
    trace = stream(phases)
    bounds = [0,*np.cumsum([n for _,_,n in phases])]
    fully = []
    for lo in range(len(bounds)-1):
        for hi in range(lo+1,len(bounds)):
            mask=(trace.release>=bounds[lo])&(trace.release<bounds[hi])
            count=np.bincount(trace.kind[mask],minlength=2)
            base=count@service[:,0]
            move=(service[:,1]-service[:,0]).T
            res=linprog([0,0,1],A_ub=np.column_stack((move,-np.ones(4))),b_ub=-base,
                        bounds=[(0,int(c)) for c in count]+[(0,None)],method="highs")
            assert res.success
            span=float(trace.deadline[mask].max()-trace.release[mask].min())
            fully.append(dict(begin=int(bounds[lo]),end=int(bounds[hi]),requests=int(count.sum()),
                              lower_bound_s=float(res.fun),available_s=span,excess_s=float(res.fun-span)))
    proof = max(fully,key=lambda x:x["excess_s"])
    proof["proved_nonthermal_infeasible"] = proof["excess_s"]>1e-8
    return proof


@lru_cache
def dynamic_recipes():
    data = defaultdict(dict)
    for f in ("mechanism_results.csv","hard_results.csv"):
        for r in csv_rows(DYNAMIC/"results"/f):
            if f.startswith("mechanism") and (r["protocol"]!="full_menu_per_prefix" or r["policy"] not in {"ordinary","greedy","chapter3"}):
                continue
            recipe=r["recipe"] or r.get("diagnostic_recipe")
            if recipe:
                data[r["id"]][decode(recipe)] = "inherited_"+r["policy"]
    return data


def previous_id(mode,rpa,label,entry):
    tail = "idle" if entry=="idle" else "warm"
    if label.startswith("raw_b"):
        return f"{mode}_{rpa}_A40_B{label[5:]}_{tail}"
    return f"{mode}_{rpa}_{label}_{tail}"


def menu_for(pair,family,mode,rpa,label,phases,entry):
    phase_menus = [steady(pair,family,mode,rpa,(a,b))[1] for a,b,_ in phases]
    recipes = defaultdict(set)
    if all(phase_menus):
        for name in MODELS:
            for role in REG["top_menu_roles"]:
                acts = [p[name][role] for p in phase_menus]
                if all(acts):
                    recipe=tuple(a for a,(_,_,n) in zip(acts,phases) for _ in range(n))
                    recipes[recipe].add(f"{name}/{role}")
    if pair=="frozen" and family=="uniform":
        old = previous_id(mode,rpa,label,entry)
        for seq, role in dynamic_recipes()[old].items():
            recipes[seq].add(role)
    return recipes


@lru_cache
def archive_certificates():
    out={}
    for r in csv_rows(THERMAL/"results/event_replay.csv.gz"):
        if r["recipe"] and r["independent"] and r["entry"] in ("idle","frozen_high_pressure"):
            out["thermal",r["id"],r["model"],r["entry"],r["recipe"]]=r
    for r in csv_rows(PROFILE/"results/event_certificates.csv"):
        if r["pair"] in PAIRS and r["independent"]:
            out["profile",r["pair"],r["power_family"],r["mode"],r["rpa"],r["flow"],r["entry"],r["recipe"]]=r
    return out


def old_certificate(axes,case,entry,model,recipe):
    pair,family,mode,rpa=axes
    candidates=archive_certificates()
    if pair=="frozen" and family=="uniform":
        old=previous_id(mode,rpa,case,entry)
        hit=candidates.get(("thermal",old,model,entry,recipe))
        if hit:
            return hit,"local_thermal_reconstruction"
    if model=="frozen" and entry in ("idle","scaled65"):
        alias={"raw_b40":"raw_b40","norm85":"norm85","norm95":"norm95","norm_switch":"norm_switch"}
        if case in alias:
            h="warm" if entry=="scaled65" else "idle"
            hit=candidates.get(("profile",pair,family,mode,rpa,alias[case],h,recipe))
            if hit:
                return hit,"task_profile_screening"
    return None,""


def replay_history_sets(axes, variants):
    pair,family,mode,rpa = axes
    ref=next(r for r in read(SERVICE/"results/certified_histories.json") if (r["mode"],r["rpa"])==(mode,rpa))
    scaled=next(r for r in read(PROFILE/"results/histories.json") if
                (r["pair"],r["power_family"],r["mode"],r["rpa"])==axes)
    low=tuple(REG["low_history_rates"])
    low_action=steady(*axes,low)[1]["frozen"]["energy"]
    cases = {"frozen_high_pressure":(tuple(ref["rates"]),Action(**ref["action"]),ref["history_s"]),
             "common_low_pressure":(low,low_action,REG["low_history_s"]),
             "scaled65":(tuple(scaled["rates"]),Action(**scaled["action"]),scaled["history_s"])}
    active={}
    rows=[]
    for tag,(rate,act,length) in cases.items():
        succeeded={}
        proof=weak_nonthermal_proof(variants["frozen"],((*rate,16),))
        for name,p in variants.items():
            if proof["proved_nonthermal_infeasible"]:
                h=dict(period_status="proved_nonthermal_infeasible",workload_lower_bound_s=proof["lower_bound_s"],
                       workload_available_s=proof["available_s"])
            else:
                h=legal_history(p,rate,act,length)
            if "temperature" in h:
                succeeded[name]=h
            rows.append(dict(pair=pair,power_family=family,mode=mode,rpa=rpa,heat_model=name,entry=tag,
                             rates=list(rate),duration_s=length,action=act.text,legal="temperature" in h)
                        | {k:v for k,v in h.items() if k not in ("action","rates")})
        active[tag]=succeeded
    assert len(active["common_low_pressure"])==len(MODELS)
    return active,rows


def measurement(row):
    strings={"status","posterior99","independent","same_ledger_idle_initial_only"}
    fields=("hot_lo","hot_hi","ttp_lo","ttp_hi","power_w","energy_j","minimum_inclusive_slack_s",
            "independent_energy_j","independent_hot_hi","independent_ttp_hi","energy_error_j")
    counters=("requests","deadline_misses","inherited_deadline_misses","switches","crossed","seam_pending")
    return ({k:row[k] for k in strings if row.get(k)}
            | {k:float(row[k]) for k in fields if row.get(k)}
            | {k:int(row[k]) for k in counters if row.get(k)})


def same_power_signature(problem,schedule):
    events = Replay.slice(problem,schedule,0,problem.horizon+problem.tail)
    return events, schedule.start, schedule.end, schedule.mapped, schedule.switches


def replay_result(problem, schedule, qualify=False):
    result,_ = problem.check(schedule,certify=qualify)
    unresolved = "unresolved" in (result["status"],result.get("independent"))
    if unresolved:
        original=problem.step_s
        problem.step_s=.002 if original==0. else .0005
        result,_=problem.check(schedule,certify=qualify)
        problem.step_s=original
    if "energy_j" in result and qualify:
        assert {result["status"],result["independent"]}!={"safe","hot"}
    return result


def fixed_comparison(axes, variants, label, phases, active):
    pair,family,mode,rpa = axes
    proof=weak_nonthermal_proof(variants["frozen"],phases)
    meta=dict(pair=pair,power_family=family,mode=mode,rpa=rpa,flow=label)
    entries={"idle":None,"frozen_high_pressure":active["frozen_high_pressure"]}
    if len(active["frozen_high_pressure"])<len(MODELS):
        entries["common_low_pressure"]=active["common_low_pressure"]
    if label.startswith("norm"):
        entries["scaled65"]=active["scaled65"]
    plans=[]
    detailed=[]
    thermal=[]
    for entry, histories in entries.items():
        roster=menu_for(*axes,label,phases,entry)
        originals={}
        for name,p in variants.items():
            common = meta | dict(entry=entry,heat_model=name,menu_size=len(roster))
            valid_history=histories is None or name in histories
            if proof["proved_nonthermal_infeasible"] or not valid_history or not roster:
                disposition=("nonthermal_proved" if proof["proved_nonthermal_infeasible"] else
                    "no_legal_history" if not valid_history else "no_constant_menu")
                plans.append(common | dict(disposition=disposition,history_legal=valid_history))
                continue
            h=None if histories is None else histories[name]
            problem=ThermalReplay(p,phases,h,0. if name=="frozen" else .002)
            options=[]
            for n,(seq,roles) in enumerate(roster.items(),1):
                s=problem.make(seq)
                series = same_power_signature(problem,s)
                if seq in originals:
                    old=originals[seq]
                    for left,right in zip(old[0],series[0]):
                        np.testing.assert_array_equal(left,right)
                    for left,right in zip(old[1:4],series[1:4]):
                        np.testing.assert_array_equal(left,right)
                    assert old[4]==series[4]
                else:
                    originals[seq]=series
                recipe=recipe_text(seq)
                prior,source=old_certificate(axes,label,entry,name,recipe)
                if prior:
                    answer=measurement(prior)
                    peak=float(series[0][2].sum(axis=1).max())
                    energy=float((series[0][1]-series[0][0])@series[0][2].sum(1))
                    slack=float((s.stream.deadline-s.end[:,3]).min())
                    assert max(abs(energy-answer["energy_j"]),abs(slack-answer["minimum_inclusive_slack_s"]),
                               abs(peak-answer["power_w"]))<1e-7,(axes,label,entry,name,source,slack,answer)
                else:
                    answer=replay_result(problem,s)
                row=common | dict(recipe_id=n,recipe=recipe,roles="|".join(sorted(roles)),reused_certificate=source) | answer
                slots=series[0]
                for i,(a,b,length) in enumerate(phases):
                    x=sum(q[2] for q in phases[:i])
                    dt=np.maximum(np.minimum(slots[1]-problem.offset,x+length)-np.maximum(slots[0]-problem.offset,x),0.)
                    row.update({f"phase{i+1}_{node}_avg_w":float(w/length) for node,w in zip(NODES,dt@slots[2])})
                options.append((row,s))
            valid=[x for x in options if x[0]["status"] in {"safe","hot","unresolved"}]
            safe=[x for x in valid if x[0]["status"]=="safe"]
            low=min(valid,key=lambda x:(x[0]["energy_j"],x[0]["recipe_id"]),default=None)
            safest=min(safe,key=lambda x:(x[0]["energy_j"],x[0]["recipe_id"]),default=None)
            output=common | dict(disposition="evaluated",history_legal=True,
                                  statuses=dict(Counter(x[0]["status"] for x in options)),safe_count=len(safe))
            for role, selected in (("minimum_energy",low),("minimum_safe_energy",safest)):
                if selected is None:
                    continue
                row,s=selected
                for k in ("status","recipe","recipe_id","energy_j","hot_hi","ttp_hi","power_w","minimum_inclusive_slack_s"):
                    output[role+"_"+k]=row[k]
                if role=="minimum_safe_energy" and family=="uniform" and (label in ("raw_b60","norm_switch","norm_mix_forward") or not low[0]["status"]=="safe"):
                    if not row.get("independent"):
                        row.update(replay_result(problem,s,qualify=True))
                    output["independent_safety_status"]=row["independent"]
                if role=="minimum_energy" and family=="uniform" and label in ("raw_b60","norm_switch","norm_mix_forward") and entry in ("idle","common_low_pressure","scaled65"):
                    thermal+=trace_sample(problem,s,common,role)
            plans.append(output)
            detailed.extend(x[0] for x in options)
    return plans,detailed,thermal,meta|proof


def trace_sample(problem,schedule,meta,role):
    ledger=problem.slice(schedule,0,problem.horizon+problem.tail)
    _,_,_,_,z=problem.thermal.run(ledger,problem.y0,keep=True)
    time=np.r_[ledger[0][0],ledger[1]]-problem.offset
    spread=np.searchsorted(time,np.linspace(time[0],time[-1],164))
    indices=np.unique(np.r_[spread,np.argmax(z,axis=0)])
    tpower=np.vstack((ledger[2],ledger[2][-1]))
    return [meta | dict(role=role,time_s=float(time[i]),**{n+"_c":float(z[i,j]) for j,n in enumerate(NODES)},
                                         **{n+"_w":float(tpower[i,j]) for j,n in enumerate(NODES)}) for i in indices]


def summary_to_csv(row):
    return row | {"statuses":"|".join(f"{k}:{v}" for k,v in sorted(row.get("statuses",{}).items()))}


def axis_run(axes):
    pair,family,mode,rpa=axes
    _,_,variants=model_data(*axes)
    book=phase_book(pair,mode)
    points={x[:2] for parts in book.values() for x in parts}
    stat=[x for rate in sorted(points) for x in steady(*axes,rate)[2]]
    active,histories=replay_history_sets(axes,variants)
    nominal=[]
    event=[]
    traces=[]
    proofs=[]
    for label,phases in book.items():
        a,b,c,d=fixed_comparison(axes,variants,label,phases,active)
        nominal.extend(summary_to_csv(x) for x in a)
        event.extend(b)
        traces.extend(c)
        proofs.append(d | {"phases":json.dumps(phases)})
    directory=OUT/"cases"/("_".join(axes))
    save(directory/"steady.csv",stat)
    save(directory/"flows.csv",nominal)
    save(directory/"events.csv.gz",event)
    save(directory/"traces.csv.gz",traces)
    save(directory/"capacity_proofs.csv",proofs)
    write(directory/"histories.json",histories)
    write(directory/"capacity.json",{f"{a}:{b}":k for (a,b),k in mix_bounds(pair,family,mode).items()})
    print(*axes,len(event),len(nominal),flush=True)


def run():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pair",choices=PAIRS)
    parser.add_argument("--power",choices=FAMILIES)
    args=parser.parse_args()
    assets=verify_assets()
    write(OUT/"frozen_assets.json",assets)
    for pair,family,key in product(PAIRS,FAMILIES,CASES):
        if args.pair and args.pair!=pair or args.power and args.power!=family:
            continue
        axis_run((pair,family,*key))


if __name__=="__main__":
    run()
