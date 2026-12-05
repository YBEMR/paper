"""Fixed-mapping dynamic programming and same-information cross-phase replay."""

import argparse
from collections import Counter
from itertools import product
import gzip
import json
from pathlib import Path
from time import perf_counter, process_time

import model as M
from model import np
import campaign as C


def read_pool():
    with gzip.open(M.HERE/"finite_domain.json.gz","rt",encoding="utf-8") as src:
        return json.load(src)


def temperature_integral(p,phy,events,entry):
    when,q,groups=events
    x=np.asarray(entry)-p.ambient
    _,_,_,_,_,_,curve=phy.walk(events,x,True)
    integral=np.zeros(when[-1]+1)
    for i,index in enumerate(groups):
        a,b=when[i:i+2]
        t=np.arange(1,b-a+1)*M.TICK
        eq=phy.dc[index]@q[i]
        theta=phy.inverse[index]@(curve[i]-eq)
        rates=phy.mode[index]
        coeff=phy.vectors[index,1,:]*theta/rates
        integral[a+1:b+1]=integral[a]+eq[1]*t-np.expm1(-t[:,None]*rates)@coeff
    assert np.min(np.diff(integral))>=-1e-10
    return integral


def dynamic_program(p,case,job,who,baseline,free,integral=None):
    """The inherited recurrence on completion tick and clock with per-task costs."""
    release,kind,_,_=job
    ready=np.empty_like(release)
    finish=0
    for i,k in enumerate(kind):
        finish=max(finish,int(release[i]))+int(p.pre[k])
        ready[i]=finish
    horizon=sum(case["seconds"])*10000
    layers={(0,case["clock"]):(0.,())}
    positions=set(free)
    for i in np.flatnonzero(who==0):
        k=kind[i]
        next_layer={}
        is_free=i in positions
        options=(0,1) if is_free else (int(baseline[i]),)
        limit=min(int(release[i])+p.deadline_ticks-int(p.post[k]),horizon-int(p.post[k]))
        for (end,previous),(value,edits) in layers.items():
            for route in options:
                switching=int(route!=previous)
                start=max(int(ready[i]),end+p.switch_ticks*switching)
                stop=start+int(p.duration[k,route])
                if stop>limit:
                    continue
                total=(value+p.idle[previous]*(start-end)*M.TICK+p.switch_j*switching+
                       (p.idle[route]+p.watts[k,route])*p.duration[k,route]*M.TICK)
                if integral is not None:
                    total+=p.beta[k,route]*(integral[stop]-integral[start])
                key=stop,route
                trial=(total,edits+((route,) if is_free else ()))
                if key not in next_layer or trial<next_layer[key]:
                    next_layer[key]=trial
        if not next_layer:
            return None,None
        layers=next_layer
    best=min((value+p.idle[old]*(horizon-end)*M.TICK,edits)
             for (end,old),(value,edits) in layers.items())
    return best


def independent_prediction(p,case,job,who,f,timing,acc):
    # Contract the frozen GPU area along the candidate's actual GPU-side timings.
    a,b,_,_=timing
    ids=np.flatnonzero(who==0)
    return float(np.sum(p.beta[job[1][ids],f[ids]]*(acc[b[ids,1]]-acc[a[ids,1]])))


def dp_case(p,phy,case,seed):
    job=M.jobs(p,case["counts"],case["seconds"],case["subset"])
    who,frozen=M.routes(p,case,M.from_row(seed),job)
    candidates=np.flatnonzero((who==0)&(job[0]<10000))
    if not len(candidates):
        return {"case":case["id"],"status":"no_gpu_job_in_first_second"}
    free=candidates[:6]
    neutral=M.evaluate(p,phy,case,job,who=who,f=frozen,trace=True)
    assert neutral[0]["status"]=="safe"
    area=temperature_integral(p,phy,neutral[1],case["temperature_C"])
    candidates=[]
    indexed={}
    for bits in product((0,1),repeat=len(free)):
        f=frozen.copy()
        f[free]=bits
        checked=M.evaluate(p,phy,case,job,who=who,f=f,trace=True)
        if isinstance(checked,tuple):
            row,_,timing=checked
            proxy=independent_prediction(p,case,job,who,f,timing,area)
            row["frozen_feedback_J"]=proxy
            row["frozen_complete_J"]=row["reference_J"]+proxy
            row["feedback_prediction_error_J"]=proxy-row["feedback_J"]
        else:
            row=checked
        row["frequency_bits"]=bits
        candidates.append(row)
        indexed[bits]=row
    ordinary,freq=dynamic_program(p,case,job,who,frozen,free)
    warm,wfreq=dynamic_program(p,case,job,who,frozen,free,area)
    valid=[r for r in candidates if r["status"]!="timing"]
    safe=[r for r in valid if r["status"]=="safe"]
    ref=indexed.get(freq)
    thermal=indexed.get(wfreq)
    complete=min(valid,key=lambda r:r["complete_J"],default=None)
    exact=min(safe,key=lambda r:r["complete_J"],default=None)
    model_ref=min(valid,key=lambda r:r["reference_J"],default=None)
    model_frozen=min(valid,key=lambda r:r["frozen_complete_J"],default=None)
    # The DP additionally checks a necessary post-stage deadline. The full window
    # replay is the authority for post-queue feasibility and continuous safety.
    if ref and ref["status"]!="timing":
        assert ref["reference_J"]<=model_ref["reference_J"]+1e-7
    if thermal and thermal["status"]!="timing":
        assert thermal["frozen_complete_J"]<=model_frozen["frozen_complete_J"]+1e-7
    return {"case":case["id"],"status":"completed","nominal_plan":seed["plan"],
            "free_job_ids":free.tolist(),"free_task_names":[p.tasks[job[1][i]] for i in free],
            "mapping_SHA256":M.sha256(who.astype("<i8").tobytes()).hexdigest(),
            "counts":dict(Counter(r["status"] for r in candidates)),
            "reference_DP_partial_J":ordinary,"frozen_DP_partial_J":warm,
            "base":neutral[0],"reference_DP":ref,"frozen_thermal_DP":thermal,
            "exhaustive_reference":model_ref,"exhaustive_frozen":model_frozen,
            "complete_ref_without_thermal_constraint":complete,"exact_safe":exact,
            "max_freeze_error_J":max((abs(r["feedback_prediction_error_J"]) for r in valid),default=None),
            "candidates":candidates}


def rank_summaries(pool,cases):
    found={}
    for c in cases:
        row=pool.get(c["id"],{}).get("winners",{})
        if not row:
            continue
        cls=C.witnesses(row)
        found[c["id"]]=cls
    return found


def run_dp(root):
    begin=perf_counter()
    payloads,_=M.heat_modes(root)
    cases=M.load(M.HERE/"cases.json")
    pool=read_pool()
    labels=rank_summaries(pool,cases)
    results=[]
    for name in ("R1","R2"):
        candidates=[c for c in cases if c["mode"]=="MAXN" and c["profile"]==name and c["model"]=="gpu_hot_B"
                    and pool.get(c["id"],{}).get("winners",{}).get("safe") is not None]
        if not candidates:
            continue
        selected=[candidates[0]]
        mechanism=next((c for c in candidates if labels[c["id"]]["A"] or labels[c["id"]]["B"]),None)
        if mechanism is not None and mechanism not in selected:
            selected.append(mechanism)
        for c in selected:
            p,phy=M.model_instance(c["mode"],name,payloads[c["model"]])
            results.append(dp_case(p,phy,c,pool[c["id"]]["winners"]["safe"]))
    M.write_json("frequency_dp.json.gz",results)
    rows=[]
    for r in results:
        for k in ("base","reference_DP","frozen_thermal_DP","complete_ref_without_thermal_constraint","exact_safe"):
            item=r.get(k)
            if not item:
                continue
            base=r.get("reference_DP")
            rows.append({"case":r["case"],"method":k,"status":item["status"],
                         "reference_J":item.get("reference_J"),"feedback_J":item.get("feedback_J"),
                         "complete_J":item.get("complete_J"),"margin_C":item.get("margin_C"),
                         "delta_reference_vs_ref_DP_J":item["reference_J"]-base["reference_J"]
                             if "reference_J" in item and base and "reference_J" in base else None,
                         "delta_feedback_vs_ref_DP_J":item["feedback_J"]-base["feedback_J"]
                             if "feedback_J" in item and base and "feedback_J" in base else None,
                         "max_freeze_error_J":r["max_freeze_error_J"]})
    M.write_csv("frequency_dp.csv",rows)
    return results,perf_counter()-begin


def stage_candidates(pool,c):
    w=pool[c["id"]]["winners"]
    selected=[]
    for key in ("safe","ref_safe","ordinary_safe","cool","complete"):
        row=w[key]
        if row is None:
            continue
        plan=M.from_row(row)[0]
        if plan not in selected:
            selected.append(plan)
        if len(selected)==3:
            break
    return selected


def greedy_with_future(safe):
    # At each stage all paths with a safe continuation are known. Stage choices
    # minimize the current energy and retain the same horizon and future demand.
    alive=safe
    for i in range(len(safe[0]["stage_J"])):
        local={}
        for row in alive:
            earlier=local.setdefault(row["slots"][i],row["stage_J"][i])
            assert abs(earlier-row["stage_J"][i])<=1e-8
        k=min(alive,key=lambda r:(r["stage_J"][i],r["slots"][i]))["slots"][i]
        alive=[r for r in alive if r["slots"][i]==k]
    return alive[0]


def cross(root,dp):
    begin=perf_counter()
    payloads,hist=M.heat_modes(root)
    cases=M.load(M.HERE/"cases.json")
    pool=read_pool()
    labels=rank_summaries(pool,cases)
    dp_ids={r["case"] for r in dp if r.get("reference_DP") and r.get("exact_safe") and
            r["reference_DP"]["status"]=="safe" and r["reference_DP"]["complete_J"]-
            r["exact_safe"]["complete_J"]>C.significance(r["exact_safe"]["complete_J"])}
    pairs=[]
    for name in ("R1","R2"):
        plus=next((c for c in cases if c["profile"]==name and c["model"]=="gpu_hot_B" and c["id"] in labels and
                  (labels[c["id"]]["A"] or labels[c["id"]]["B"] or c["id"] in dp_ids)),None)
        if plus:
            pairs.append((plus["mode"],name,plus["model"]))
    out=[]
    for mode,name,model in pairs:
        indexed={c["level"]:c for c in cases if (c["mode"],c["profile"],c["model"])==(mode,name,model)}
        low,high=indexed["light"],indexed["heavy"]
        options=[stage_candidates(pool,c) for c in (low,high)]
        p,phy=M.model_instance(mode,name,payloads[model])
        history=hist[model]["Hnear"]
        assert history["admitted"] and history["drained"]
        for label,orders,seconds in (("light_heavy",(0,1),(8,8)),("heavy_light",(1,0),(8,8)),
                                     ("alternating",(0,1,0,1),(4,4,4,4))):
            counts=[(low,high)[i]["counts"][0] for i in orders]
            case=low|{"id":"-".join((mode,name,model,label)),"seconds":seconds,"counts":counts,
                "temperature_C":history["temperature_C"],"clock":history["clock"] if mode=="MAXN" else 1,
                "history_elapsed_s":history["elapsed_s"],"history":"Hnear","history_hash":history["light_hash"]}
            job=M.jobs(p,counts,seconds,case["subset"])
            case["release_sha256"]=M.sha256(np.array(job[:2],dtype="<i8").tobytes()).hexdigest()
            case["requests"]=len(job[0])
            rows=[]
            for keys in product(*(range(len(options[i])) for i in orders)):
                recipe=tuple(options[i][k] for i,k in zip(orders,keys))
                row=M.evaluate(p,phy,case,job,recipe)
                row["slots"]=keys
                rows.append(row)
            safe=[r for r in rows if r["status"]=="safe"]
            best=min(safe,key=lambda r:r["complete_J"]) if safe else None
            greedy=greedy_with_future(safe) if safe else None
            out.append({"case":case,"counts":dict(Counter(r["status"] for r in rows)),
                        "joint":best,"greedy":greedy,"gain_J":greedy["complete_J"]-best["complete_J"] if safe else None,
                        "independent_lower":C.floor_and_lp(p,phy,case) if rows else None,"rows":rows})
    M.write_json("cross_phase.json.gz",out)
    M.write_csv("cross_phase.csv",[{"id":r["case"]["id"],"requests":r["case"]["requests"],
                      "recipes":len(r["rows"]),"safe":r["counts"].get("safe",0),"hot":r["counts"].get("hot",0),
                      "joint_J":r["joint"]["complete_J"] if r["joint"] else None,
                      "greedy_J":r["greedy"]["complete_J"] if r["greedy"] else None,"joint_gain_J":r["gain_J"]}
                       for r in out])
    return out,perf_counter()-begin


if __name__=="__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("source_root",type=Path)
    root=cli.parse_args().source_root.resolve()
    cpu=process_time()
    dp,t1=run_dp(root)
    runs,t2=cross(root,dp)
    M.write_json("mechanism_budget.json",{"frequency_diagnostics":len(dp),"cross_phase_diagnostics":len(runs),
                                         "dp_wall_s":t1,"cross_wall_s":t2,"cpu_s":process_time()-cpu})

