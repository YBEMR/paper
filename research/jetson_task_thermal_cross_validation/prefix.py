"""Compare registered prefix alternatives with an identical physical suffix."""

import argparse
from collections import Counter
from pathlib import Path

import numpy as np

from cross_validation import (OUT, REG, MODELS, CASES, PAIRS, Action, Replay, ThermalReplay,
    action, csv_rows, decode, model_data, phase_book, read, recipe_text, replay_result, measurement, save, steady,
    trace_sample, write, LIMITS)
from evidence import snapshot, frequency_at
from thermal import readings

RULE = REG["witness"]
FAMILY = RULE["focused_power_family"]


def extra_actions(axes, name, seed, rate, width):
    grid, menu, _=steady(*axes,rate)
    phys=model_data(*axes)[2][name]
    same=(grid.quota[:,0]==seed.gpu)&(grid.quota[:,1]==seed.dla)&grid.allowed
    ids=np.flatnonzero(same)
    heat=grid.heat[ids]
    end=np.linalg.solve(phys.net.g,heat.T).T
    # Select extreme local allocations and a joint margin within the existing frequency pair.
    if not len(ids):
        return []
    indexes=(np.argmin(end[:,1]),np.argmin(end[:,2]),np.argmin(end[:,:3].max(axis=1)))
    selected=[action(grid.quota[ids[i]]) for i in indexes[:width]]
    selected.extend(x for x in menu.get(name,{}).values() if x is not None and x.freq==seed.freq)
    return list(dict.fromkeys(x for x in selected if x!=seed))


def has_same_suffix(problem, before, after, cut):
    time=problem.offset+cut
    if snapshot(before,time)!=snapshot(after,time) or frequency_at(before,time)!=frequency_at(after,time):
        return False
    a=Replay.slice(problem,before,cut,problem.horizon+problem.tail)
    b=Replay.slice(problem,after,cut,problem.horizon+problem.tail)
    return all(np.shape(x)==np.shape(y) and np.allclose(x,y,rtol=0,atol=1e-10) for x,y in zip(a,b))


def interval(problem,schedule,left,right,initial):
    l=problem.slice(schedule,left,right)
    state,lo,hi,energy,_=problem.thermal.run(l,initial)
    return state,readings(lo,hi,float(l[2].sum(axis=1).max()),energy)


def overrun(r):
    return max(r["hot_lo"]-97.,r["ttp_lo"]-80.)


def room(r):
    return min(97.-r["hot_hi"],80.-r["ttp_hi"])


def checkpoint(problem,before,after,width,details):
    # First compare immediately at the action boundary, then after the allowed carry interval.
    for cut in (float(width),float(width)+problem.tail):
        if not has_same_suffix(problem,before,after,cut):
            continue
        left,low=interval(problem,before,0,cut,problem.y0)
        right,high=interval(problem,after,0,cut,problem.y0)
        if low["status"]!=high["status"] or low["status"]!="safe":
            return dict(kind="prefix_not_both_safe",paired_suffix_s=cut)
        _,r0=interval(problem,before,cut,problem.horizon+problem.tail,left)
        _,r1=interval(problem,before,cut,problem.horizon+problem.tail,right)
        if sorted((r0["status"],r1["status"])) != ["hot","safe"]:
            return details | dict(kind="same_suffix_no_safety_change",paired_suffix_s=cut,
                base_suffix_status=r0["status"],changed_suffix_status=r1["status"],
                base_suffix_hot_hi_c=r0["hot_hi"],changed_suffix_hot_hi_c=r1["hot_hi"],
                base_suffix_ttp_hi_c=r0["ttp_hi"],changed_suffix_ttp_hi_c=r1["ttp_hi"])
        good,bad=(r0,r1) if r0["status"]=="safe" else (r1,r0)
        margin=room(good)
        violation=overrun(bad)
        return details | dict(kind="same_suffix_heat_witness",paired_suffix_s=cut,gated_safe_margin_c=margin,
            gated_proven_overrun_c=violation,same_suffix_safe_side=("original" if r0["status"]=="safe" else "changed"),
            base_prefix_hot_c=low["hot_hi"],changed_prefix_hot_c=high["hot_hi"],
            base_prefix_ttp_c=low["ttp_hi"],changed_prefix_ttp_c=high["ttp_hi"],
            base_suffix_hot_hi_c=r0["hot_hi"],changed_suffix_hot_hi_c=r1["hot_hi"],
            base_suffix_ttp_hi_c=r0["ttp_hi"],changed_suffix_ttp_hi_c=r1["ttp_hi"],
            **{f"seam_{n}_changed_minus_base_c":float(e) for n,e in
               zip(("cpu","gpu","dla","internal","ttp","sink"),
                   problem.thermal.to_temp(right)-problem.thermal.to_temp(left))})
    return dict(kind="suffix_events_differ")


def history(row):
    return row | dict(action=decode(row["action"])[0],pending=[tuple(x) for x in row["pending"]])


def seed_pair(rows):
    finite=[r for r in rows if r["status"] in ("safe","hot")]
    if not finite:
        return []
    low=min(finite,key=lambda r:float(r["energy_j"]))
    stress=max(finite,key=lambda r:max(float(r["hot_lo"])-97,float(r["ttp_lo"])-80))
    # Only finite thermal pressure justifies additional paired replays.
    if max(float(stress["hot_lo"])-97,float(stress["ttp_lo"])-80)<-2.0:
        return []
    by_recipe={r["recipe"]:r for r in (low,stress)}
    return list(by_recipe.values())


def run(pair_choices, keys, folder):
    attempts=[]
    witnesses=[]
    traces=[]
    gate=[]
    for pair in pair_choices:
        for mode,rpa in keys:
            axes=pair,FAMILY,mode,rpa
            base=OUT/"cases"/"_".join(axes)
            if not (base/"events.csv.gz").exists():
                raise RuntimeError(f"Run the uniform cross matrix first: {base}")
            _,_,variants=model_data(*axes)
            stored=read(base/"histories.json")
            legal={(r["entry"],r["heat_model"]):history(r) for r in stored if r["legal"]}
            registered=phase_book(pair,mode)
            rows=csv_rows(base/"events.csv.gz")
            for name in MODELS:
                groups={(r["flow"],r["entry"]) for r in rows if r["heat_model"]==name}
                for label,entry in sorted(groups):
                    h=None if entry=="idle" else legal[entry,name]
                    phases=registered[label]
                    p=ThermalReplay(variants[name],phases,h,.002)
                    original_rows=[r for r in rows if r["flow"]==label and r["entry"]==entry and r["heat_model"]==name]
                    seeds=seed_pair(original_rows)
                    if not seeds:
                        continue
                    outcomes={decode(r["recipe"]):measurement(r) for r in original_rows}
                    for r in seeds:
                        seed=decode(r["recipe"])
                        earlier=p.make(seed)
                        for width in RULE["same_suffix_start_s"]:
                            prior=seed[0]
                            if any(a.freq!=prior.freq for a in seed[:width]):
                                continue
                            for altern in extra_actions(axes,name,prior,phases[0][:2],RULE["first_window_extra_same_frequency_candidates"]):
                                changed=(altern,)*width+seed[width:]
                                if changed==seed:
                                    continue
                                later=p.make(changed)
                                if changed not in outcomes:
                                    outcomes[changed]=replay_result(p,later)
                                a,b=outcomes[seed],outcomes[changed]
                                key=dict(pair=pair,power_family=FAMILY,mode=mode,rpa=rpa,heat_model=name,
                                    flow=label,entry=entry,changed_windows=width,base_recipe=recipe_text(seed),
                                    changed_recipe=recipe_text(changed),base_status=a["status"],changed_status=b["status"])
                                if not (a["status"] in ("hot","safe") and b["status"] in ("hot","safe")):
                                    attempts.append(key | dict(kind="nonthermal_or_unresolved"))
                                    continue
                                details=dict(base_energy_j=a["energy_j"],changed_energy_j=b["energy_j"],
                                    base_hot_c=a["hot_hi"],changed_hot_c=b["hot_hi"],base_power_w=a["power_w"],
                                    changed_power_w=b["power_w"],base_deadline_s=a["minimum_inclusive_slack_s"],
                                    changed_deadline_s=b["minimum_inclusive_slack_s"])
                                result=checkpoint(p,earlier,later,width,details)
                                attempts.append(key | result)
                                if result["kind"]!="same_suffix_heat_witness":
                                    continue
                                verify0,verify1=[replay_result(p,s,qualify=True) for s in (earlier,later)]
                                good,bad=(verify0,verify1) if verify0["status"]=="safe" else (verify1,verify0)
                                robust=bool(room(good)>=RULE["minimum_safe_margin_c"] and overrun(bad)>=RULE["minimum_paired_overrun_c"]
                                        and good["independent"]=="safe" and bad["independent"]=="hot")
                                row=key|result|dict(base_independent=verify0["independent"],changed_independent=verify1["independent"],
                                    full_safe_margin_c=room(good),full_proven_overrun_c=overrun(bad),robust=robust,
                                    qualifies_for_adapter=robust and pair=="unet_match" and name!="frozen")
                                witnesses.append(row)
                                if row["qualifies_for_adapter"]:
                                    gate.append(row)
                                if robust or not traces:
                                    traces+=trace_sample(p,earlier,key,"base")
                                    traces+=trace_sample(p,later,key,"changed")
            print(*axes,len(attempts),len(witnesses),len(gate),flush=True)
    save(folder/"prefix_trials.csv.gz",attempts)
    save(folder/"prefix_witnesses.csv",witnesses)
    save(folder/"prefix_traces.csv.gz",traces)
    write(folder/"prefix_gate.json",dict(attempts=len(attempts),counts=dict(Counter(d["kind"] for d in attempts)),
         witnesses=len(witnesses),robust=sum(r["robust"] for r in witnesses),adapter_gate=len(gate),gate_witnesses=gate))


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pair", choices=PAIRS)
    parser.add_argument("--mode",choices=("maxn","mode40"))
    parser.add_argument("--rpa",choices=("0.75","1"))
    args=parser.parse_args()
    pair=args.pair
    keys=[k for k in CASES if (not args.mode or args.mode==k[0]) and (not args.rpa or args.rpa==k[1])]
    folder=OUT/"prefix_cases"/pair if pair else OUT
    if args.mode or args.rpa:
        folder=folder/("_".join((args.mode or "all",args.rpa or "all")))
    run((pair,) if pair else PAIRS,keys,folder)
