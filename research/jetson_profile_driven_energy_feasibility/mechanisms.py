"""Common-domain strong baselines, fixed-count timing and cross-scene probes."""
from collections import defaultdict
from itertools import product
from time import thread_time

import numpy as np

from common_pool import definition,evaluate,make_pair
from lab import C,H,M,MODEL,R,SPEC,bind,csvwrite,history,physics,read,write

BUDGETS=(1,4,16,64)
METHODS=("Reference","Energy","Repair","Thermal","Energy+endpoint_gate")


def once(rows):
    energy=sorted(rows,key=lambda r:(r["full_J"],r["plan_sha"]))
    ref=sorted(rows,key=lambda r:(r["reference_J"],r["plan_sha"]))
    if not energy:
        return {}
    anchor=energy[0]
    def distance(a):
        quota=sum(abs(x-y) for x,y in zip(a["q"],anchor["q"]))
        counts=sum(abs(x-y) for x,y in zip(a["route_counts"],anchor["route_counts"]))
        return quota+(counts+1)//2, a["full_J"],a["plan_sha"]
    nearest=sorted([r for r in energy[1:] if distance(r)[0]<=8],key=distance)
    touched={r["plan_sha"] for r in nearest}
    repair=[anchor,*nearest,*[r for r in energy[1:] if r["plan_sha"] not in touched]]
    screened=[r for r in energy if not r["end_necessary_reject"]]
    assert all(r["status"]!="safe" for r in energy if r["end_necessary_reject"])
    return dict(zip(METHODS,(ref,energy,repair,screened,screened)))


def decisions_for(sets):
    results=[]
    for cid,rows in sets.items():
        orders=once(rows)
        safe=[r["full_J"] for r in rows if r["status"]=="safe"]
        potentially_safe=[r["full_J"] for r in rows if r["status"] in ("safe","unresolved")]
        optimum=min(safe,default=None)
        lower=min(potentially_safe,default=None)
        goal=optimum*(1+SPEC["diagnostics"]["quality_J_fraction_above_certified_optimum"]) if optimum is not None else None
        for method,queue in orders.items():
            indexed=[(k+1,r) for k,r in enumerate(queue) if r["status"]=="safe"]
            quality=next((k for k,r in indexed if r["full_J"]<=goal+1e-12),None)
            entry={ "case":cid,"method":method,"certified_pool_optimum_J":optimum,
                     "conditional_pool_lower_bound_J":lower,"quality_target_J":goal,
                     "domain_size":len(rows),"candidates_requiring_full_certificate":len(queue),
                     "first_safe_certificate_index":indexed[0][0] if indexed else None,
                     "first_quality_certificate_index":quality,"timed_algorithm_run":False}
            for cap in (*BUDGETS,"all"):
                viable=[r for k,r in indexed if cap=="all" or k<=cap]
                sel=min(viable,key=lambda x:(x["full_J"],x["plan_sha"]),default=None)
                results.append(entry|{"certificate_budget":cap,"safe_coverage":sel is not None,
                                "minimum_safe_J":sel["full_J"] if sel else None,
                                "winner_sha":sel["plan_sha"] if sel else None,
                                "gap_to_pool_optimum_J":sel["full_J"]-optimum if sel else None})
    csvwrite("baseline_diagnostics.csv",results)


def source_ablation(data):
    out=[]
    for cid,rows in data.items():
        groups=defaultdict(list)
        for r in rows:
            groups[tuple(r["q"]),r["entry_clock"]].append(r)
        for (quota,start_clock),rs in groups.items():
            certs=[r for r in rs if r["status"]=="safe"]
            if not certs:
                continue
            a=min(certs,key=lambda r:(r["reference_J"],r["plan_sha"]))
            b=min(certs,key=lambda r:(r["full_J"],r["plan_sha"]))
            out.append({"case":cid,"q":quota,"entry_clock":start_clock,"timing_legal":len(rs),
                        "certified_safe":len(certs),"different_path":a["plan_sha"]!=b["plan_sha"],
                        "reference_selected_sha":a["plan_sha"],"energy_selected_sha":b["plan_sha"],
                        "reference_selected_full_J":a["full_J"],"energy_selected_full_J":b["full_J"],
                        "fixed_mapping_full_energy_delta_J":a["full_J"]-b["full_J"],
                        "energy_difference_ge_point_one_pct":a["full_J"]-b["full_J"]>=b["full_J"]*.001})
    csvwrite("temperature_ablation.csv",out)


def periodic_proof(p,rate,row):
    pair=make_pair(rate,row,None)
    if pair is None:
        return None
    plan=pair[0]
    period=M.period(p,plan)
    proof=M.cert(period)
    return row | {"reference_J":M.ref_j(plan),"full_J":proof["full_J"],"feedback_J":proof["full_J"]-M.ref_j(plan),
            "steady_C":(period.steady+R.TEMP).tolist(),"spectral_radius":period.rho,"plan_sha":plan.digest,
            "period_status":proof["status"],"period_peak_lo_C":proof["peak_lo_C"],
            "period_peak_hi_C":proof["peak_hi_C"],"route_counts":M.route_counts(plan).tolist(),
            "period_slack_ms":plan.slack*R.TICK*1000}


def fragment():
    payload=H.read("fragments.json.gz",M.HERE)
    sample=next(x for x in payload["inputs"] if x["rate"]==470)
    p=physics()
    result=[]
    with bind("P0"):
        route=M.expand(sample["base_runs"])
        for bits in product((0,1),repeat=8):
            can=route.copy()
            can[sample["left_index"]:sample["right_index"]]=bits
            row=definition(sample["quota"],M.runs(can),"archived_eight_request_local_domain")
            proof=periodic_proof(p,470,row)
            if proof is not None:
                result.append(proof|{"bits":bits})
    groups=defaultdict(list)
    for r in result:
        groups[tuple(r["route_counts"])].append(r)
    contrast=[]
    for counts,group in groups.items():
        ordered=sorted(group,key=lambda r:(r["full_J"],r["plan_sha"]))
        safe=[r for r in ordered if r["period_status"]=="safe"]
        hot=[r for r in ordered if r["period_status"]=="hot"]
        if safe and hot:
            first=ordered[0]
            price=safe[0]["full_J"]-first["full_J"]
            unresolved=sum(r["period_status"]=="unresolved" and r["full_J"]<safe[0]["full_J"] for r in ordered)
            contrast.append({"route_counts":counts,"count":len(group),"safe":len(safe),"hot":len(hot),
                      "coolest_peak_C":min(r["period_peak_hi_C"] for r in group),
                      "hottest_peak_floor_C":max(r["period_peak_lo_C"] for r in group),
                      "ordinary":first,"best_safe":safe[0],"minimum_recovery_J":price,
                      "gap_certified_within_counts":unresolved==0})
    write("same_count_fragment.json.gz",{"frozen_fragment":sample,"rows":result,"contrasts":contrast})
    csvwrite("same_count_summary.csv",[{k:v for k,v in r.items() if k not in ("ordinary","best_safe")}
                 |{"ordinary_status":r["ordinary"]["period_status"],"ordinary_J":r["ordinary"]["full_J"],
                   "safe_J":r["best_safe"]["full_J"]} for r in contrast])
    print("fragment",len(result),len(contrast),flush=True)


def menu(rows,limit):
    out={}
    ordered=sorted(rows,key=lambda r:(r["reference_J"],r["plan_sha"]))
    seen=set()
    def add(r):
        if r["plan_sha"] not in out and len(out)<limit:
            out[r["plan_sha"]]=r
    for freq in (0,1):
        r=next((r for r in ordered if r["runs"] and len(r["runs"])==1 and r["runs"][0][0]==freq),None)
        if r:
            add(r)
    for r in ordered:
        key=tuple(r["q"])
        if key not in seen:
            seen.add(key)
            add(r)
    if len(out)<limit:
        for r in ordered:
            add(r)
    return list(out.values())


def crosses(common,work):
    cr=SPEC["cases"]["case_C"]
    task=cr["profile"]
    p=physics()
    state,clock=history(MODEL,cr["initial"])
    choices={key:menu(common[f"{task}-{key}"],cr["menu_per_stage"]) for key in cr["symbols"]}
    result,policy,blocked=[],[],[]
    elapsed=0.
    with bind(task):
        for order in cr["orders"]:
            a,b=order
            rate_a,rate_b=(work[f"{task}-{k}"]["rate"] for k in order)
            first={}
            for ia,row in enumerate(choices[a]):
                t=thread_time()
                original=definition(row["q"],row["runs"],row["source"])
                probe=evaluate(p,rate_a,original,clock,state,cr["duration_per_scene_s"])
                elapsed+=thread_time()-t
                if probe:
                    first[ia]=probe
            greedy=min((k for k,v in first.items() if v["status"]=="safe"),
                       key=lambda k:(first[k]["full_J"],k),default=None)
            records=[]
            for (i,start), (j,row) in product(first.items(),enumerate(choices[b])):
                second=definition(row["q"],row["runs"],row["source"])
                t=thread_time()
                after=evaluate(p,rate_b,second,start["exit_clock"],np.array(start["ending_rise_K"]),cr["duration_per_scene_s"])
                elapsed+=thread_time()-t
                if after is None:
                    continue
                s="hot" if "hot" in (start["status"],after["status"]) else "safe" if start["status"]==after["status"]=="safe" else "unresolved"
                records.append({"order":order,"prefix":i,"suffix":j,"requests":(rate_a+rate_b)*cr["duration_per_scene_s"],
                                "stage_1":start,"stage_2":after,"status":s,
                                "full_J":start["full_J"]+after["full_J"],"peak_hi_C":max(start["peak_hi_C"],after["peak_hi_C"])})
            result.extend(records)
            by_suffix=defaultdict(list)
            for r in records:
                if r["stage_1"]["status"]=="safe":
                    by_suffix[r["suffix"]].append(r)
            options=[g for g in records if g["status"]=="safe"]
            unconstrained=min(records,key=lambda x:x["full_J"],default=None)
            global_safe=min(options,key=lambda x:x["full_J"],default=None)
            local_safe=min((x for x in options if x["prefix"]==greedy),key=lambda x:x["full_J"],default=None)
            for i,rs in by_suffix.items():
                failure=any(r["prefix"]==greedy and r["stage_2"]["status"]=="hot" for r in rs)
                earlier=any(r["prefix"]!=greedy and r["stage_2"]["status"]=="safe" for r in rs)
                if failure and earlier:
                    blocked.append({"order":order,"suffix":i})
            for label,row in (("myopic_complete_safe",local_safe),("global_complete_without_thermal",unconstrained),
                              ("global_complete_safe",global_safe)):
                policy.append({"order":order,"method":label,"valid_pairs":len(records),"safe_pairs":len(options),
                               "history":cr["initial"],"seconds_per_scene":cr["duration_per_scene_s"],
                               "requests":(rate_a+rate_b)*cr["duration_per_scene_s"],
                               "status":row["status"] if row else None,"full_J":row["full_J"] if row else None,
                               "peak_hi_C":row["peak_hi_C"] if row else None,
                               "prefix":row["prefix"] if row else None,"suffix":row["suffix"] if row else None})
            print("cross",order,len(records),len(options),flush=True)
    write("cross_scenes.json.gz",{"paths":result,"future_blocked_by_myopic_prefix":blocked,
                                 "certificate_and_propagation_thread_s":elapsed,"windows":choices})
    csvwrite("cross_summary.csv",policy)


if __name__=="__main__":
    common=read("common_pool.json.gz")
    workload=read("workloads.json")
    decisions_for(common)
    source_ablation(common)
    fragment()
    crosses(common,workload)
