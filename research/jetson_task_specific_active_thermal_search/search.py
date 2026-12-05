"""Paired search with shared edits, exact event certificates, and a fixed preflight."""

import argparse
from collections import Counter
from dataclasses import replace
import gzip
from itertools import product
import json
from pathlib import Path
import random
from time import perf_counter, process_time

import plant as P
from plant import HERE, REG, np, linprog, stage
from tx2 import write_csv, write_json

BUDGET = REG["budget"]
# Shared proposal limit is independent of method and never extends the time cap.
BEAM = 3
MAX_ROUNDS = 5
CHILDREN = 5
EPS = 1e-9


def archive(name, data):
    (HERE/name).write_bytes(gzip.compress(json.dumps(data,allow_nan=False,separators=(",",":")).encode(),mtime=0))


def from_recipe(data):
    return tuple(stage(s["dla"],s["high"],s["pattern"]) for s in data)


def split_counts(case):
    return case["counts_per_task"][0],case["counts_per_task"][-1]


def score_reference(p, plan, counts):
    return sum(float(p.costs.ravel() @ P.allocation_vectors(p,s,n)) for s,n in zip(plan,counts))


def relaxed(p, phy, n, allowed, heat_weight=0., scale=.95):
    use,task,heat,_ = P.linear_components(p,phy.net)
    # The thermal rows here are only offline diagnostic objectives.
    unit = p.costs.ravel()+heat_weight*(phy.net.dc@heat)[1]
    bounds = [(0,None) if j%3 in allowed and ok else (0,0)
              for j,ok in enumerate(p.legal_routes.ravel())]
    answer = linprog(unit,A_eq=task,b_eq=np.full(p.k,n),A_ub=use,b_ub=np.full(4,scale),
                     bounds=bounds,method="highs")
    if not answer.success:
        return None
    exact=answer.x.reshape(p.k,3)
    rounded=np.floor(exact+1e-8).astype(int)
    for j, row in enumerate(rounded):
        for a in np.argsort(-(exact[j]-row))[:n-int(row.sum())]:
            row[a]+=1
    assert np.all(rounded.sum(axis=1)==n)
    return stage(rounded[:,2],rounded[:,1])


def seeds(p,phy,case):
    pairs=[]
    for allowed in ((0,1,2),(0,2),(1,2),(0,1),(2,)):
        rows=[relaxed(p,phy,n,allowed) for n in split_counts(case)]
        if all(r is not None for r in rows):
            pairs.append(tuple(rows))
    return list(dict.fromkeys(pairs))


def menu(p,phy,case,initial):
    methods = list(initial)
    for scale,w in product((.93,.95,1.),(-.07,-.018,.018,.07)):
        recipe=[relaxed(p,phy,n,(0,1,2),w,scale) for n in split_counts(case)]
        if all(r is not None for r in recipe):
            methods.append(tuple(recipe))
    plans = []
    for candidate in dict.fromkeys(methods):
        for pattern in range(4):
            plans.append(tuple(replace(s,pattern=pattern) for s in candidate))
    if initial:
        low,high=initial[0][0],initial[0][1]
        for a,b in product(range(3),repeat=2):
            plans.append((replace(low,pattern=a),replace(high,pattern=b)))
    return list(dict.fromkeys(plans))


def independent_spots(p,phy,entries,initial):
    when,q,modes=entries
    end = initial
    residual = 0.
    for i in np.unique(np.linspace(0,len(modes)-1,min(4,len(modes)),dtype=int)):
        if i:
            end,*_=phy.walk((when[:i+1],q[:i],modes[:i]),initial)
        dt=(when[i+1]-when[i])*p.tick
        mode=modes[i]
        jac=phy.net.k.copy()
        jac[1,1]-=phy.beta[mode]
        op=np.zeros((10,10))
        op[:8,:8]=-jac/phy.net.c[:,None]
        op[:8,8]=q[i]/phy.net.c
        op[9,1]=phy.beta[mode]
        op[9,8]=q[i].sum()
        checked=P.expm(op*dt) @ np.r_[end,1.,0.]
        calc=phy.walk((when[i:i+2],q[i:i+1],modes[i:i+1]),end)
        residual=max(residual,float(np.max(np.abs(checked[:8]-calc[0]))),abs(checked[9]-calc[3]))
    assert residual < 1e-8
    return residual


def winner(records,key):
    return min(records,key=key,default=None)


def compact(rec):
    keys=("plan","reference_J","full_J","feedback_J","status","node_lower_C","node_upper_C",
          "margin_C","slack_ms","digest","events","switches","clock_out","max_step_balance_J")
    return {key:rec[key] for key in keys if key in rec} if rec is not None else None


def frontier(records):
    valid=[r for r in records if r["status"]!="timing"]
    safe=[r for r in valid if r["status"]=="safe"]
    return {"ref":winner(valid,lambda r:r["reference_J"]),
            "full":winner(valid,lambda r:r["full_J"]),
            "safe":winner(safe,lambda r:r["full_J"]),
            "cool":winner(valid,lambda r:max(np.asarray(r["node_upper_C"])[P.NODES]))}


def energy_lower_bound(p,phy,case):
    use,task,_,_=P.linear_components(p,phy.net)
    horizon=case["horizon_s"]
    demand=np.full(p.k,sum(case["counts_per_task"]))
    rhs=np.full(4,horizon)
    allowed=p.legal_routes.ravel()
    cost=p.costs.ravel()[allowed]
    answer=linprog(cost,A_eq=task[:,allowed],b_eq=demand,A_ub=use[:,allowed],b_ub=rhs,method="highs")
    assert answer.success
    y=np.minimum(0,answer.ineqlin.marginals)
    z=answer.eqlin.marginals
    z=z+min(0.,float(np.min(cost-y @ use[:,allowed]-z @ task[:,allowed])))-1e-12
    assert np.min(cost-y @ use[:,allowed]-z @ task[:,allowed])>0
    constant=horizon*(p.base(0).sum()+p.external)+p.tick*demand @ (p.pre*p.cpu_pre_W+p.post*p.cpu_post_W)
    return float(constant+y @ rhs+z @ demand)


def instance(sources,case,p=None,model=None):
    p = P.profile(case["profile"]) if p is None else p
    payload=P.models(sources)[model or case["model"]]
    return p,P.Physics(p,payload),P.jobs(p,case["counts_per_task"])


def small_pool(p,phy,case):
    # Exact over two 1-s stages: 2 named tasks can independently use 3 paths
    # during each stage. All remaining tasks are fixed on the lower GPU clock.
    fixture=case | {"counts_per_task":[1]*16, "horizon_s":2}
    release, kind, order, window = P.jobs(p,[1,1])
    job=(release,kind,order,window*8)
    rows=[]
    for choices in product(range(3),repeat=4):
        recipe=[]
        for s in range(2):
            z=np.zeros(p.k,int)
            z[:2]=choices[s*2:s*2+2]
            recipe.append(stage(z==2,z==1))
        row=P.evaluate(p,phy,tuple(recipe),fixture,job)
        row["risk_proxy_C"]=P.average_prediction(p,phy,tuple(recipe),fixture)
        rows.append(row)
    best=frontier(rows)
    safe=[r for r in rows if r["status"]=="safe"]
    false_drop=[r for r in safe if r["risk_proxy_C"]>80]
    return {"case":case["id"],"domain":"3^4: first two task types in each half, other types fixed GPU-low",
            "counts":dict(Counter(r["status"] for r in rows)),
            "risk_abs_error_max_C":max(abs(r["risk_proxy_C"]-max(np.asarray(r["node_lower_C"])[P.NODES]))
                for r in rows if r["status"]!="timing"),
            "unsafe_predictions_that_would_drop_safe":len(false_drop),
            "would_lose_optimum":bool(best["safe"] and best["safe"]["risk_proxy_C"]>80),
            "winners":{k:compact(v) for k,v in best.items()},"rows":rows}


def preflight(sources,cases):
    P.bind_runtime(sources)
    begin=process_time()
    summaries,all_rows,small=[],{},[]
    for case in cases:
        p,phy,job=instance(sources,case)
        initial=seeds(p,phy,case)
        initial_set=set(initial)
        records=[]
        for plan in menu(p,phy,case,initial):
            record=P.evaluate(p,phy,plan,case,job)
            record.update(seed=plan in initial_set,
                          risk_proxy_C=P.average_prediction(p,phy,plan,case))
            records.append(record)
        selected=frontier(records)
        best=selected["safe"]
        initial_best=winner([r for r in records if r["seed"] and r["status"]=="safe"],lambda r:r["full_J"])
        # Search admission uses only the existence of a protected offline witness
        # and whether the common initial set already matches the menu optimum.
        gap=None if best is None or initial_best is None else (initial_best["full_J"]/best["full_J"]-1)
        independent=None
        if best:
            events=P.reconstruct(p,from_recipe(best["plan"]),case,job)[0][0]
            start=np.asarray(case["history_record"]["temperature_C"])-p.ambient
            independent=independent_spots(p,phy,events,start)
        vals=[r for r in records if r["status"]!="timing"]
        safe=[r for r in vals if r["status"]=="safe"]
        rows=Counter(r["status"] for r in records)
        upper=np.array([max(np.asarray(r["node_lower_C"])[P.NODES]) for r in vals])
        errors=np.array([r["risk_proxy_C"] for r in vals])-upper
        summaries.append({"case":case["id"],"counts":dict(rows),"seed_count":len(initial),
            "best_initial":compact(initial_best),"seed_over_menu_fraction":gap,
            "relaxed_full_energy_lower_bound_J":energy_lower_bound(p,phy,case),
            "winners":{k:compact(v) for k,v in selected.items()},"independent_spot_error":independent,
            "average_proxy_max_abs_C":float(abs(errors).max()) if len(errors) else None,
            "safe_false_drop_at_80":sum(r["risk_proxy_C"]>80 for r in safe),
            "hot_missed_by_proxy_at_80":sum(r["status"]=="hot" and r["risk_proxy_C"]<=80 for r in vals)})
        all_rows[case["id"]]=records
        if case["history"]=="Hnear" and case["stream"]=="steady":
            small.append(small_pool(p,phy,case))
        print(case["id"],dict(rows),"seed excess",gap,flush=True)
    eligible=[r["case"] for r in summaries if r["winners"]["safe"] is not None]
    has_gap=any(r["case"] in eligible and (r["seed_over_menu_fraction"] is None
                                          or r["seed_over_menu_fraction"]>EPS) for r in summaries)
    write_json("preflight.json",{"admitted_cases":eligible if has_gap else [],
               "formal_gate":"open" if has_gap else "stop: no safe independent witness or all common starts attain best known safe menu",
               "offline_cpu_s":process_time()-begin,"cases":summaries})
    archive("common_pool.json.gz",all_rows)
    archive("small_exact_pool.json.gz",small)


def edits(plan,counts,legal):
    out=[]
    k=len(plan[0].dla)
    for i,(s,n) in enumerate(zip(plan,counts)):
        for pattern in range(4):
            if pattern!=s.pattern:
                out.append((tuple(replace(s,pattern=pattern) if j==i else q for j,q in enumerate(plan)),
                            i,"order",0,0))
        for task in range(k):
            v=[n-s.dla[task]-s.high[task],s.high[task],s.dla[task]]
            for source,target in product(range(3),repeat=2):
                if source==target or v[source]==0 or not legal[task,target]:
                    continue
                for count in {1,max(1,min(v[source],n//8))}:
                    q=v.copy()
                    q[source]-=count
                    q[target]+=count
                    d,h=list(s.dla),list(s.high)
                    d[task],h[task]=q[2],q[1]
                    out.append((tuple(stage(d,h,s.pattern) if j==i else x for j,x in enumerate(plan)),
                                i,"quota" if 2 in (source,target) else "frequency",source,target))
    for i in (0,1):
        source=plan[1-i]
        n=counts[i]
        r=counts[1-i]
        d=np.round(np.asarray(source.dla)*n/r).astype(int)
        h=np.minimum(n-d,np.round(np.asarray(source.high)*n/r)).astype(int)
        out.append((tuple(stage(d,h,source.pattern) if j==i else s for j,s in enumerate(plan)),
                    i,"coordinate",0,0))
    return out


def hot_focus(row):
    if row["status"]!="hot":
        return None
    sample=np.asarray(row["stage_lower_C"])[:,P.NODES]
    stage_idx,node_idx=np.unravel_index(np.argmax(sample),sample.shape)
    return stage_idx,int(P.NODES[node_idx])


def affinity():
    import os
    if hasattr(os,"sched_getaffinity"):
        allowed=os.sched_getaffinity(0)
        os.sched_setaffinity(0,{min(allowed)})
        return "one CPU affinity"
    if os.name=="nt":
        import ctypes
        from ctypes import wintypes
        api=ctypes.WinDLL("kernel32",use_last_error=True)
        get=api.GetCurrentProcess
        get.restype=wintypes.HANDLE
        api.GetProcessAffinityMask.argtypes=[wintypes.HANDLE,ctypes.POINTER(ctypes.c_size_t),ctypes.POINTER(ctypes.c_size_t)]
        api.SetProcessAffinityMask.argtypes=[wintypes.HANDLE,ctypes.c_size_t]
        current,total=ctypes.c_size_t(),ctypes.c_size_t()
        if api.GetProcessAffinityMask(get(),ctypes.byref(current),ctypes.byref(total)):
            if api.SetProcessAffinityMask(get(),current.value & -current.value):
                return "one CPU affinity"
    raise RuntimeError("Formal timings require one CPU affinity")


def search(sources,case,method,repeat,flags=None):
    start,cpu=perf_counter(),process_time()
    limit=BUDGET["end_to_end_s"]
    thermal_parent,thermal_repair,thermal_beam=(True,True,True) if method=="Thermal-Search" else (False,False,False)
    if flags is not None:
        thermal_parent,thermal_repair,thermal_beam=flags
    ordinary_repair=method in ("Energy-Repair","Thermal-Search")
    p,phy,job=instance(sources,case)
    components=P.linear_components(p,phy.net)
    upper=split_counts(case)
    initial=seeds(p,phy,case)
    rng=random.Random(repeat)
    visited={}
    records,queue,milestone_updates=[],[],[]
    expanded=set()
    best=None
    phases=Counter()
    generated=0

    def elapsed():
        return perf_counter()-start

    def check(plan,parent,op):
        nonlocal best
        if plan in visited or elapsed()>=limit:
            return
        at=perf_counter()
        row=P.evaluate(p,phy,plan,case,job)
        phases["rebuild_energy_certificate_s"]+=perf_counter()-at
        done=elapsed()
        row.update(at_s=done, op=op, parent=parent["digest"] if parent else None, within_budget=done<=limit)
        records.append(row)
        visited[plan]=row
        if done>limit or row["status"]=="timing":
            return
        queue.append(plan)
        if row["status"]=="safe" and (best is None or row["full_J"] < best["full_J"]-EPS):
            best=row
            milestone_updates.append((done,row["full_J"]))
    for plan in initial:
        check(plan,None,"seed")
    initial_end=elapsed()
    initial_best=best
    depth=0
    for depth in range(1,MAX_ROUNDS+1):
        if elapsed()>=limit:
            break
        at=perf_counter()
        energy_key="reference_J" if method=="Ref-Search" else "full_J"
        available=[plan for plan in queue if plan not in expanded]
        if not available:
            break
        available.sort(key=lambda g:visited[g][energy_key])
        chosen=available[:BEAM]
        if thermal_beam and len(available)>1:
            cool=min(available[1:],key=lambda g:P.average_prediction(p,phy,g,case,components))
            chosen=list(dict.fromkeys([available[0],cool]+available[1:]))[:BEAM]
        if ordinary_repair and not any(visited[g]["status"]=="hot" for g in chosen):
            available_hot=next((g for g in available if visited[g]["status"]=="hot"),None)
            if available_hot is not None:
                chosen=chosen[:BEAM-1]+[available_hot]
        phases["parent_selection_s"]+=perf_counter()-at
        for plan in chosen:
            if elapsed()>=limit:
                break
            expanded.add(plan)
            row=visited[plan]
            at=perf_counter()
            focus=hot_focus(row) if thermal_repair else None
            repairing=ordinary_repair and row["status"]=="hot"
            proposed=[item for item in edits(plan,upper,p.legal_routes) if item[0] not in visited]
            rng.shuffle(proposed)
            generated+=len(proposed)
            old_ref=score_reference(p,plan,upper)
            def proposal_score(item):
                child,index,op,source,target=item
                delta=score_reference(p,child,upper)-old_ref
                risk=0.
                if thermal_parent or (focus and repairing):
                    guess=P.average_prediction(p,phy,child,case,components)
                    risk=max(0.,guess-79.25)*.025
                local=0
                if focus and repairing:
                    stage_idx,node=focus
                    local=(index!=stage_idx) + (op=="order" and node not in (0,1)) + (
                        op!="order" and ((node==1 and source==2) or (node==2 and source!=2)))
                return local,delta+risk
            proposed.sort(key=proposal_score)
            phases["proposal_generation_and_scoring_s"]+=perf_counter()-at
            distinct=list(dict.fromkeys(x[0] for x in proposed))
            edit_by={x[0]:x[2] for x in proposed}
            for child in distinct[:CHILDREN]:
                check(child,row,("repair:" if repairing else "")+edit_by[child])

    summary={"case":case["id"],"method":method,"seed":repeat,"elapsed_s":elapsed(),"cpu_s":process_time()-cpu,
             "init_s":initial_end,"shared_seed_count":len(initial),"layers_visited":depth,
             "first_safe_s":milestone_updates[0][0] if milestone_updates else None,
             "initial_safe_J":initial_best["full_J"] if initial_best and initial_end<=limit else None,
             "best_safe_J":best["full_J"] if best else None,
             "generated_proposals":generated,"unique_evaluations":len(records),
             "completed_certifications":sum(r["status"]!="timing" and r["within_budget"] for r in records),
             "timing_failures":sum(r["status"]=="timing" and r["within_budget"] for r in records),
             "not_credited_after_cap":sum(not r["within_budget"] for r in records),
             "repair_certified":sum(r["op"].startswith("repair:") and r["status"]!="timing"
                                    and r["within_budget"] for r in records),
             "repair_safe":sum(r["op"].startswith("repair:") and r["status"]=="safe"
                               and r["within_budget"] for r in records),
             "phase_s":dict(phases)}
    for t in BUDGET["milestones_s"]:
        summary[f"safe_at_{t}s_J"]=next((j for s,j in reversed(milestone_updates) if s<=t),None)
    return summary,{"best":best,"records":records,"incumbents":milestone_updates}


def formal(sources,cases):
    pin=affinity()
    P.bind_runtime(sources)
    gate=P.load(HERE/"preflight.json")
    active=[case for case in cases if case["id"] in gate["admitted_cases"]]
    n=len(active)*len(BUDGET["methods"])*len(BUDGET["seeds"])
    assert n<=BUDGET["max_formal_runs"] and n*BUDGET["end_to_end_s"]<=BUDGET["nominal_core_seconds"]
    if not active:
        write_json("budget_ledger.json",{"formal_runs":0,"gate":gate["formal_gate"]})
        return
    at,cpu=perf_counter(),process_time()
    p,phy,job=instance(sources,active[0])
    one=seeds(p,phy,active[0])
    warmup=P.evaluate(p,phy,one[0],active[0],job)
    assert warmup["status"]!="timing" or any(P.evaluate(p,phy,v,active[0],job)["status"]!="timing" for v in one)
    precomputation={"wall_s":perf_counter()-at,"cpu_s":process_time()-cpu,
                    "scope":"JIT warmup, common only, no candidate outcomes retained"}
    summaries,ledger=[],{}
    diagnostic={r["case"]:r for r in gate["cases"]}
    for i,case in enumerate(active):
        block={}
        methods=BUDGET["methods"]
        for repeat in BUDGET["seeds"]:
            shift=(repeat+i)%len(methods)
            for method in methods[shift:]+methods[:shift]:
                result,history=search(sources,case,method,repeat)
                reference=diagnostic[case["id"]]
                target=reference["winners"]["safe"]["full_J"]*1.001
                result["common_quality_target_J"]=target
                result["time_to_quality_s"]=next((t for t,e in history["incumbents"] if e<=target),None)
                bound=reference["relaxed_full_energy_lower_bound_J"]
                result["relaxed_gap_fraction"]=result["best_safe_J"]/bound-1 if result["best_safe_J"] else None
                result["offline_menu_relative_gap"]=result["best_safe_J"]/(target/1.001)-1 if result["best_safe_J"] else None
                summaries.append(result | {"phase_s":json.dumps(result["phase_s"],sort_keys=True)})
                block[f"{repeat}|{method}"]=history
                print(case["id"],repeat,method,round(result["elapsed_s"],3),result["best_safe_J"],flush=True)
        ledger[case["id"]]=block
        write_csv("formal_runs.csv",summaries)
        archive("formal_traces.json.gz",ledger)
    write_json("budget_ledger.json",{"formal_runs":len(summaries),"affinity":pin,"precomputation":precomputation,
               "elapsed_sum_s":sum(r["elapsed_s"] for r in summaries),"cpu_sum_s":sum(r["cpu_s"] for r in summaries),
               "nominal_s":n*BUDGET["end_to_end_s"],"per_run_cap_s":BUDGET["end_to_end_s"],
               "shared_beam":BEAM,"shared_rounds":MAX_ROUNDS,"shared_child_limit":CHILDREN,
               "timing_clock":"elapsed monotonic wall seconds, process pinned to one logical CPU",
               "milestones_s":BUDGET["milestones_s"]})


def robustness(sources,cases):
    P.bind_runtime(sources)
    gate=P.load(HERE/"preflight.json")
    by={c["id"]:c for c in cases}
    dense=[]
    for row in gate["cases"]:
        w=row["winners"]
        if not w["safe"] or not w["full"] or (w["full"]["status"]!="hot" and
                (not row["seed_over_menu_fraction"] or row["seed_over_menu_fraction"]<=EPS)):
            continue
        case=by[row["case"]]
        p=P.profile(case["profile"])
        alternatives=[("nominal",p,None),("GPU_ticks_plus_1",replace(p,duration=p.duration+[1,1,0]),None),
            ("DLA_ticks_plus_1",replace(p,duration=p.duration+[0,0,1]),None),
            ("GPU_rel_power_95pct",replace(p,watts=p.watts*[.95,.95,1]),None),
            ("GPU_rel_power_105pct",replace(p,watts=p.watts*[1.05,1.05,1]),None),
            ("temperature_response_half",replace(p,beta=p.beta*.5),None),
            ("temperature_response_1p5",replace(p,beta=p.beta*1.5),None),
            ("switch_time_energy",replace(p,switch_ticks=p.switch_ticks+1),None),
            ("contention_duration_upper5pct",replace(p,duration=np.ceil(p.duration*1.05).astype(int)),None)]
        for target in ("gpu_hot_B","symmetric_B","dla_hot_B"):
            if target!=case["model"] and case["model"].endswith("_B"):
                alternatives.append((target,p,target))
        for tag,trial,model in alternatives:
            _,phy,job=instance(sources,case,trial,model)
            for label in ("ref","full","safe","cool"):
                if w[label] is None:
                    continue
                replay=P.evaluate(trial,phy,from_recipe(w[label]["plan"]),case,job)
                dense.append({"case":case["id"],"scenario":tag,"plan":label,
                    "initial_state":("held nominal vector under alternate RC; exploratory" if model else "same legal prefix"),
                    "status":replay["status"],"slack_ms":replay["slack_ms"],"full_J":replay.get("full_J"),
                    "margin_C":replay.get("margin_C")})
    if dense:
        write_csv("robustness.csv",dense)


if __name__=="__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("phase",choices=("preflight","formal","robustness"))
    cli.add_argument("sources",type=Path)
    args=cli.parse_args()
    cases=P.load(HERE/"cases.json")
    globals()[args.phase](args.sources.resolve(),cases)

