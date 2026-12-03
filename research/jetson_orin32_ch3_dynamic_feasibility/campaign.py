"""Run registered diagnostics, mechanism receipts, and posterior witnesses."""

import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor, as_completed
import json
from pathlib import Path
from time import perf_counter

import numpy as np

from catalog import (CASES, FROZEN, OUT, STANDARD, Action, CapacityModel, Physical,
                     bind, check_inputs, choices, csv_rows, encode, load_history, save, write_json)
from evidence import Replay
from thermal import independent
from precheck import canonical_period
from windows import POLICIES, WindowProblem, exact_old_menu, run_beam

CATALOG = None
DIVERSE = None
PHYSICAL = {}


def prewarm():
    global CATALOG, DIVERSE
    CATALOG = json.loads((OUT / "catalog.json").read_text(encoding="utf8"))
    DIVERSE = bind()[0]["diverse"]
    model = get_platform(("mode40", "1"))
    replay = Replay(model, ((40,20,2),))
    replay.check(replay.make([Action(*replay.initial, 12, 4)]*2))


def get_platform(key):
    if key not in PHYSICAL:
        PHYSICAL[key] = Physical(CASES[key])
    return PHYSICAL[key]


def case_data(row):
    return {key: row[key] for key in ("id","mode","rpa","flow","entry")}


def case_window(row, tier):
    return WindowProblem(row, get_platform((row["mode"],row["rpa"])), CATALOG, tier)


def save_optional(folder, name, data, gz=False):
    if data:
        save(folder,name,data,gz)


def hard_job(row, folder):
    base = case_data(row)
    results, layers, trials = [], [], []
    old = case_window(row, "old")
    results.append(base | exact_old_menu(old, folder/"exact_receipts.jsonl") | dict(tier="old"))
    for tier in ("old", "analytic", "common", "wide"):
        problem = old if tier == "old" else case_window(row,tier)
        result, records, searched = run_beam(problem,"oracle","full_menu_per_prefix",DIVERSE,
            folder/f"{tier}_receipts.jsonl",stage="hard",limit=45.,trials_on=False)
        results.append(base | result | dict(tier=tier, menu_sizes="/".join(str(len(m)) for m in problem.menu.values())))
        layers.extend(base | rec | dict(tier=tier, policy="oracle") for rec in records)
        trials.extend(searched)
    return results,layers,trials


def method_job(row, folder, probe):
    results, layers, trials = [], [], []
    base = case_data(row)
    problem = case_window(row,"common")
    policies = tuple(POLICIES) if not probe else ("ordinary","greedy","chapter3")
    shift = sum(row["id"].encode("ascii"))%len(policies)
    policies = policies[shift:]+policies[:shift]
    protocols = ("full_menu_per_prefix","equal_evaluations") if not probe else ("full_menu_per_prefix",)
    if shift % 2:
        protocols = protocols[::-1]
    for protocol in protocols:
        for policy in policies:
            result, selection, considered = run_beam(problem,policy,protocol,DIVERSE,
                folder/f"{protocol}_{policy}_receipt.jsonl",stage="probe" if probe else "mechanism",trials_on=not probe)
            results.append(base | result | dict(tier="common"))
            labels = base | dict(policy=policy,protocol=protocol)
            layers.extend(labels | v for v in selection)
            trials.extend(labels | v for v in considered)
    return results,layers,trials


def posterior_job(row, folder):
    key = row["mode"],row["rpa"]
    model = get_platform(key)
    a,b,_ = row["phases"][0]
    grid = CapacityModel(CASES[key]).grid(a,b)
    ids, energy, temp, margin, safe = choices(grid,key[1],CASES[key])
    assert safe.any()
    hot = temp[:,:3].max(1)
    risk = np.maximum(hot-99,temp[:,4]-80)
    nonthermal = np.lexsort((np.arange(len(ids)),risk,energy))[0]
    ranked = np.lexsort((np.arange(len(ids)),risk,energy))
    alternative = next(i for i in ranked if safe[i])
    assert hot[nonthermal] > 99 and hot[alternative] <= 99
    results = []
    for role,i in (("minimum_energy",nonthermal),("minimum_safe99_energy",alternative)):
        g,d,x,y = grid.quota[ids[i]]
        action = Action(float(g),float(d),int(x),int(y))
        entry = load_history(key) if row["entry"]=="warm" else None
        replay = Replay(model, ((a,b,16),),entry)
        s = replay.make([action]*16)
        finite, _ = replay.check(s,certify=True)
        rec = case_data(row) | dict(stage="posterior", role=role, recipe=[encode(action)]*16,
            steady_hot=hot[i], steady_ttp=temp[i,4], steady_avg_w=energy[i], steady_safe99_count=int(safe.sum()),
            **finite)
        if finite["status"] != "deadline":
            hi = finite["independent_hot_hi"]
            plate = finite["independent_ttp_hi"]
            confirmed = hi <= 99-1e-6 and plate <= 80-1e-6 and finite["power_w"] <= 40+1e-9
            assert finite["posterior99"] == "safe" if confirmed else finite["posterior99"] != "safe"
            rec["independent_safe99"] = int(confirmed)
        phase = Replay(model,((a,b,12),))
        cycle = phase.make([action]*12)
        if canonical_period(cycle,4.,2.) and np.all(cycle.end[:,3] <= cycle.stream.deadline+1e-9):
            verdict = independent(cycle,model.thermal,4.,6.,True)
            rec.update({"period_"+k:verdict[k] for k in ("status","posterior99","hot_hi","ttp_hi","power_w")})
        results.append(rec)
    return results,[],[]


def execute(stage,row,scratch):
    folder = scratch/stage/row["id"]
    folder.mkdir(parents=True,exist_ok=True)
    done = folder/"results.json"
    if done.exists():
        return folder
    # A finalized cell can resume unchanged. A partial cell has an explicit
    # failure flag so the attempted run is never mistaken for a fresh result.
    if any(folder.glob("*_receipt*.jsonl")):
        raise RuntimeError(f"Partial cell needs diagnosis: {folder}")
    if stage=="hard":
        result,layers,trials = hard_job(row,folder)
    elif stage=="posterior":
        result,layers,trials = posterior_job(row,folder)
    else:
        result,layers,trials = method_job(row,folder,stage=="probe")
    save_optional(folder,"layers",layers,True)
    save_optional(folder,"trials",trials,True)
    temp = done.with_suffix(".writing")
    write_json(temp,result)
    temp.replace(done)
    return folder


def run(stage,workers,scratch):
    check_inputs()
    config = json.loads(STANDARD.read_text(encoding="utf8"))
    assert config["frozen"] == FROZEN
    if stage=="hard":
        expected = [r for r in config["finite"] if r["difficult"]]
    else:
        expected = config[{"mechanism":"finite","probe":"probes","posterior":"posterior99"}[stage]]
    if stage == "mechanism" and not (OUT/"hard_results.csv").exists():
        raise RuntimeError("Complete the registered hard-flow diagnoses before the mechanism matrix")
    start = perf_counter()
    with ProcessPoolExecutor(workers,initializer=prewarm) as pool:
        jobs = {pool.submit(execute,stage,row,scratch):i for i,row in enumerate(expected)}
        folders = {}
        for job in as_completed(jobs):
            idx = jobs[job]
            folder = job.result()
            folders[idx] = folder
            result = json.loads((folder/"results.json").read_text(encoding="utf8"))
            if stage=="hard":
                evidence = [(r["tier"],r["policy"],r["disposition"],r.get("evaluated",0)) for r in result]
            else:
                evidence = dict(Counter(r.get("disposition",r.get("status")) for r in result))
            print(stage,len(folders),"/",len(expected),folder.name,evidence,flush=True)
    results,layers = [],[]
    for idx in range(len(expected)):
        path = folders[idx]
        results.extend(json.loads((path/"results.json").read_text(encoding="utf8")))
        if (path/"layers.csv.gz").exists():
            layers.extend(csv_rows(path/"layers.csv.gz"))
    for r in results:
        r["recipe"] = "|".join(Action(*x).text for x in r["recipe"])
        if "diagnostic_recipe" in r:
            r["diagnostic_recipe"] = "|".join(Action(*x).text for x in r["diagnostic_recipe"])
    save(OUT,stage+"_results",results)
    save_optional(OUT,stage+"_layers",layers,True)
    write_json(OUT/(stage+"_run.json"),dict(stage=stage,cells=len(expected),rows=len(results),workers=workers,
                                          wall_s=perf_counter()-start))
    if stage=="mechanism":
        # Keep complete evaluated/pruned candidate records in a bounded set of
        # reproducible gzip shards, one per policy and protocol.
        data = {}
        for idx in range(len(expected)):
            for r in csv_rows(folders[idx]/"trials.csv.gz"):
                key = r["protocol"],r["policy"]
                data.setdefault(key,[]).append(r)
        for (protocol,policy),records in data.items():
            save(OUT/"trials",f"{protocol}_{policy}",records,True)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("stage",choices=("hard","mechanism","probe","posterior"))
    p.add_argument("--workers",type=int,default=4)
    p.add_argument("--scratch",type=Path,required=True)
    args = p.parse_args()
    run(args.stage,args.workers,args.scratch.resolve())
