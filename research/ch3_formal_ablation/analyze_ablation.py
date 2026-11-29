"""Matched flow medians, individual-repeat differences, and conditional stage effects."""
from collections import Counter, defaultdict
from math import isclose
from statistics import mean, median

from ablation_data import (ARMS, CASES, PAIRS, PARTS, PEAKS, TIMES, change, interval_outcome,
                           read, unit, write)


def med(rows, field):
    xs=[float(r[field]) for r in rows if r.get(field) not in (None,"")]
    return median(xs) if xs else None


def summarise_flow(obj, arm, cells):
    good=[r for r in cells if int(r["safe"])]
    values=[float(r["J"]) for r in good]
    val=med(good,"J")
    common=dict(case=obj["id"],arm=arm,windows=obj["windows"],requests=obj["requests"],
                registered=3,started=len(cells),blocked=3-len(cells),safe=len(good),reliable=int(len(good)>=2))
    row=dict(**common,J=val,lo=med(good,"lo"),hi=med(good,"hi"),mJ_per_request=med(good,"mJ_per_request"),
             min_J=min(values,default=None),max_J=max(values,default=None),
             range_J=max(values)-min(values) if values else None,
             mad_J=median(abs(v-val) for v in values) if values else None,
             first_median_s=med(good,"first_s"),last_median_s=med(good,"last_s"),
             wall_median_s=med(cells,"wall_s"),cpu_median_s=med(cells,"cpu_s"))
    chosen={}
    if good:
        distance=min(abs(v-val) for v in values)
        chosen=min((r for r in good if isclose(abs(float(r["J"])-val),distance,abs_tol=1e-12,rel_tol=0.)),
                   key=lambda r:int(r["rep"]))
    return row, dict(**common,median_J=val,**{k:chosen.get(k) for k in
        ("rep","plan","certificate_sha256","trace_sha256","J","lo","hi","peak_C","slack_ms",*PARTS,*PEAKS)})


def paired(case, mechanism, retained, removed, left, right, field="reliable"):
    both=bool(left.get(field) and right.get(field))
    if both:
        verdict=interval_outcome(left,right)
    elif left.get(field):
        verdict="retained_only"
    elif right.get(field):
        verdict="removed_only"
    else:
        verdict="neither"
    return dict(case=case,mechanism=mechanism,retained=retained,removed=removed,
                retained_safe=left.get("safe"),removed_safe=right.get("safe"),
                retained_started=left.get("started"),removed_started=right.get("started"),
                retained_J=left.get("J"),removed_J=right.get("J"),retained_lo=left.get("lo"),
                retained_hi=left.get("hi"),removed_lo=right.get("lo"),removed_hi=right.get("hi"),
                common=int(both),result=verdict,
                saving_pct=change(left["J"],right["J"]) if both else None)


def main():
    cells=read("cells")
    by_unit={unit(r):r for r in cells}
    by_flow=defaultdict(list)
    for r in cells:
        by_flow[r["case"],r["arm"]].append(r)
    flow, reps=[],[]
    for o in CASES:
        for a in ARMS:
            row,chosen=summarise_flow(o,a,by_flow[o["id"],a])
            flow.append(row)
            reps.append(chosen)
    write("flow_results",flow)
    write("representatives",reps)
    index={(r["case"],r["arm"]):r for r in flow}
    representative={(r["case"],r["arm"]):r for r in reps}
    pairs,repeat_pairs,summary=[],[],[]
    runtime_pairs,runtime_summary=[],[]
    for mechanic,left,right in PAIRS:
        block=[]
        timings=[]
        for obj in CASES:
            c=obj["id"]
            p=paired(c,mechanic,left,right,index[c,left],index[c,right])
            rep_left,rep_right=representative[c,left],representative[c,right]
            p["retained_rep_plan"]=rep_left["plan"]
            p["removed_rep_plan"]=rep_right["plan"]
            p["same_selected_plan"]=int(rep_left["plan"]==rep_right["plan"]) if rep_left["plan"] and rep_right["plan"] else None
            block.append(p)
            timing=dict(case=c,mechanism=mechanic,retained=left,removed=right)
            for field in ("wall_s","cpu_s","first_s","last_s"):
                matched=[]
                for i in (1,2,3):
                    x=by_unit.get((c,left,i),{}).get(field)
                    y=by_unit.get((c,right,i),{}).get(field)
                    if x not in ("",None) and y not in ("",None):
                        matched.append(float(y)-float(x))
                timing[field+"_matched_reps"]=len(matched)
                timing[field+"_removed_minus_retained"]=median(matched) if matched else None
            timings.append(timing)
            for rep in (1,2,3):
                l,r=by_unit.get((c,left,rep),{}),by_unit.get((c,right,rep),{})
                both=[dict(x,started=int(bool(x)),safe=int(x.get("safe",0))) for x in (l,r)]
                repeat_pairs.append(dict(rep=rep,retained_plan=l.get("plan"),removed_plan=r.get("plan"),
                       same_plan=int(l["plan"]==r["plan"]) if l.get("plan") and r.get("plan") else None,
                       **paired(c,mechanic,left,right,*both,field="safe")))
        valid=[r["saving_pct"] for r in block if r["common"]]
        n=Counter(r["result"] for r in block)
        summary.append(dict(mechanism=mechanic,retained=left,removed=right,common=len(valid),
            identical_representative_plans=sum(p["same_selected_plan"] for p in block if p["common"]),
            **{k:n[k] for k in ("win","overlap","loss","retained_only","removed_only","neither")},
            **{k+"_saving_pct":f(valid) if valid else None for k,f in
               (("mean",mean),("median",median),("min",min),("max",max))},
            min_cases=",".join(r["case"] for r in block if valid and r["saving_pct"]==min(valid)),
            max_cases=",".join(r["case"] for r in block if valid and r["saving_pct"]==max(valid))))
        pairs.extend(block)
        runtime_pairs.extend(timings)
        for field in ("wall_s","cpu_s","first_s","last_s"):
            vals=[r[field+"_removed_minus_retained"] for r in timings if r[field+"_matched_reps"]>=2]
            runtime_summary.append(dict(mechanism=mechanic,retained=left,removed=right,metric=field,
                flows_with_two_matched_reps=len(vals),mean_removed_minus_retained_s=mean(vals) if vals else None,
                median_removed_minus_retained_s=median(vals) if vals else None))
    write("pairs",pairs)
    write("repeat_pairs",repeat_pairs)
    repeated=[]
    for m,l,r in PAIRS:
        rows=[p for p in repeat_pairs if p["mechanism"]==m]
        freq=Counter(p["result"] for p in rows)
        repeated.append(dict(mechanism=m,retained=l,removed=r,registered=len(rows),common=sum(p["common"] for p in rows),
            **{k:freq[k] for k in ("win","overlap","loss","retained_only","removed_only","neither")},
            same_plan=sum(p["same_plan"] for p in rows if p["common"])))
    write("repeat_comparisons",repeated)
    write("comparisons",summary)
    write("runtime_pairs",runtime_pairs)
    write("runtime_comparisons",runtime_summary)
    methods=[]
    for a in ARMS:
        subset=[r for r in cells if r["arm"]==a]
        ok=[r for r in subset if int(r["safe"])]
        reliable=sum(r["reliable"] for r in flow if r["arm"]==a)
        methods.append(dict(arm=a,registered=36,started=len(subset),blocked=36-len(subset),
            safe=len(ok),safe_pct=100*len(ok)/36,reliable=reliable,registered_flows=12,reliable_pct=100*reliable/12,
            first_median_s=med(ok,"first_s"),last_median_s=med(ok,"last_s"),cpu_median_s=med(subset,"cpu_s"),
            wall_median_s=med(subset,"wall_s"),cpu_sum_s=sum(float(r["cpu_s"]) for r in subset)))
    write("methods",methods)
    steps=defaultdict(list)
    for e in read("steps"):
        steps[unit(e)].append(e)
    stages=[]
    for r in cells:
        ladder=steps[unit(r)]
        pre=next((e for e in reversed(ladder) if e["stream"]=="search"),{})
        post=ladder[-1] if ladder else {}
        stages.append(dict(case=r["case"],arm=r["arm"],rep=r["rep"],pre_plan=pre.get("plan"),
            pre_t=pre.get("t"),pre_J=pre.get("J"),pre_lo=pre.get("lo"),pre_hi=pre.get("hi"),
            post_plan=post.get("plan"),post_t=post.get("t"),post_J=post.get("J"),post_lo=post.get("lo"),
            post_hi=post.get("hi"),final_stage=post.get("stage"),final_rank=post.get("rank"),
            saving_pct=change(post["J"],pre["J"]) if pre and post else None,
            improvement=int(float(post["hi"])<float(pre["lo"])) if pre and post else None))
    write("stages",stages,("case","arm","rep","pre_J","post_J","saving_pct"))
    search_flow={}
    for o in CASES:
        for a in ARMS:
            block=[r for r in stages if r["case"]==o["id"] and r["arm"]==a]
            ok=[r for r in block if r["pre_plan"]]
            search_flow[o["id"],a]=dict(case=o["id"],arm=a,started=len(block),safe=len(ok),
                reliable=int(len(ok)>=2),J=med(ok,"pre_J"),lo=med(ok,"pre_lo"),hi=med(ok,"pre_hi"))
    write("search_flow_results",list(search_flow.values()))
    phase_pairs=[paired(o["id"],m,l,r,search_flow[o["id"],l],search_flow[o["id"],r]) for m,l,r in PAIRS for o in CASES]
    write("search_flow_pairs",phase_pairs)
    stage_summary=[]
    for a in ARMS:
        block=[r for r in stages if r["arm"]==a]
        paired_stage=[r for r in block if r["saving_pct"] is not None]
        improving=[r for r in paired_stage if r["improvement"]]
        equal_plan=sum(r["pre_plan"]==r["post_plan"] for r in paired_stage)
        flow_rates=[median(float(r["saving_pct"]) for r in paired_stage if r["case"]==o["id"])
                    for o in CASES if sum(r["case"]==o["id"] for r in paired_stage)>=2]
        stage_summary.append(dict(arm=a,registered=36,started=len(block),prepost_safe=len(paired_stage),
            improved=len(improving),same_plan=equal_plan,flow_coverage=len(flow_rates),
            mean_paired_flow_saving_pct=mean(flow_rates) if flow_rates else None,
            median_paired_flow_saving_pct=median(flow_rates) if flow_rates else None,
            mean_saving_per_observed_repeat_pct=mean(r["saving_pct"] for r in paired_stage) if paired_stage else None,
            mean_saving_if_improved_pct=mean(r["saving_pct"] for r in improving) if improving else None))
    write("stage_summary",stage_summary)
    snaps=read("snapshots")
    coverage=[]
    for a in ARMS:
        for t in TIMES:
            counts=Counter(r["case"] for r in snaps if r["arm"]==a and int(r["seconds"])==t and r["J"])
            coverage.append(dict(arm=a,seconds=t,safe=sum(counts.values()),registered=36,
                                 reliable=sum(v>=2 for v in counts.values()),registered_flows=12))
    write("coverage",coverage)


if __name__=="__main__":
    main()
