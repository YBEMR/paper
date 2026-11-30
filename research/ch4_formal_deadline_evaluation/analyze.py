"""Recompute safety, energy and matched quality metrics from archived deliveries."""
from collections import Counter, defaultdict
import json
from pathlib import Path
from statistics import mean, median
import sys

HERE = Path(__file__).resolve().parent
OUT = HERE/"results"
sys.path.insert(0,str(HERE.parent/"ch3_formal_energy_evaluation"))
import formal_data as data
from formal_data import CASES, table, dump
data.TABLES = OUT/"tables"

from registered import LEVELS, REGISTRATION
ARMS = ("Ch4","Ch3-20","Ch3-60")
IDS = tuple(c["id"] for c in CASES)
TOLERANCES = (0,1,2,3,5)


def key(r):
    return int(r["deadline_ms"]),r["case"],r["arm"],int(r["rep"])


def difference(proposed,base):
    return 100*(proposed/base-1)


def get_median(values):
    values = list(values)
    return median(values) if values else None


def main():
    started = {key(r):r for r in data.read("cells")}
    blocked = {key(r):r for r in data.read("unstarted")}
    registered = {(t,c,a,r) for t in LEVELS for c in IDS for a in ARMS for r in (1,2,3)}
    assert started.keys().isdisjoint(blocked) and started.keys()|blocked.keys()==registered
    steps = defaultdict(list)
    for row in data.read("steps"):
        if started[key(row)]["safe"]=="1":
            assert row["eligible"]=="1" and row["status"]=="SAFE"
            steps[key(row)].append(row)
    summary,flows,reliable = [],{},{}
    for t in LEVELS:
        for a in ARMS:
            good = []
            for c in IDS:
                entries = [started.get((t,c,a,r),{}) for r in (1,2,3)]
                valid = [r for r in entries if r.get("safe")=="1"]
                good.extend(valid)
                flows[t,c,a] = dict(deadline_ms=t,case=c,arm=a,success=len(valid),
                    reliable=int(len(valid)>=2),requests=REGISTRATION[c,t]["requests"],
                    energy_J=get_median(float(r["J"]) for r in valid),
                    energy_per_request_J=get_median(float(r["J"])/REGISTRATION[c,t]["requests"] for r in valid),
                    reference_hi_J=get_median(float(r["hi"]) for r in valid) if a=="Ch3-60" and len(valid)>=2 else None,
                    first_median_s=get_median(float(r["first_s"]) for r in valid),
                    max_peak_C=max((float(r["peak_C"]) for r in valid),default=None),
                    min_slack_ms=min((float(r["slack_ms"]) for r in valid),default=None))
            reliable[t,a] = {c for c in IDS if flows[t,c,a]["reliable"]}
            outcomes = Counter(started[k]["outcome"] if k in started else "blocked" for k in sorted(registered)
                               if k[0]==t and k[2]==a)
            diagnostic=Counter(started[k]["failure_detail"] if k in started else "blocked" for k in sorted(registered)
                               if k[0]==t and k[2]==a and (k not in started or started[k]["safe"]!="1"))
            summary.append(dict(deadline_ms=t,arm=a,registered_flows=12,reliable_flows=len(reliable[t,a]),
                registered_runs=36,started_runs=sum(k[0]==t and k[2]==a for k in started),safe_runs=len(good),failure_detail=json.dumps(diagnostic,ensure_ascii=False),
                first_median_s=get_median(float(r["first_s"]) for r in good),outcomes=json.dumps(outcomes,ensure_ascii=False),
                max_peak_upper_C=max((float(r["peak_C"]) for r in good),default=None),
                min_slack_ms=min((float(r["slack_ms"]) for r in good),default=None)))
    pair_first = []
    for t,c,arm,rep in sorted(registered):
        if arm!="Ch4":
            continue
        for comparator in ARMS[1:]:
            left,right=started.get((t,c,arm,rep),{}),started.get((t,c,comparator,rep),{})
            pair_first.append(dict(deadline_ms=t,case=c,rep=rep,comparator=comparator,
                ch4_s=left["first_s"] if left.get("safe")=="1" else None,
                base_s=right["first_s"] if right.get("safe")=="1" else None,
                saving_s=float(right["first_s"])-float(left["first_s"])
                    if left.get("safe")==right.get("safe")=="1" else None))
    targets = {}
    paired, quality = [], []
    for tol in TOLERANCES:
        for t,c,a,r in sorted(registered):
            reference = flows[t,c,"Ch3-60"]["reference_hi_J"]
            target = None if reference is None else reference*(1+tol/100)
            hit = None if target is None else next((x for x in steps[t,c,a,r] if float(x["hi"])<=target),None)
            targets[t,c,a,r,tol] = dict(deadline_ms=t,case=c,arm=a,rep=r,tolerance_pct=tol,
                reference_hi_J=reference,target_hi_J=target,
                state="missing_reference" if reference is None else "hit" if hit else "miss",
                first_hit_s=float(hit["t"]) if hit else None, origin=hit["stream"] if hit else None)
        for t in LEVELS:
            for a in ARMS:
                rows=[targets[t,c,a,r,tol] for c in IDS for r in (1,2,3)]
                counts=Counter(e["state"] for e in rows)
                n=36-counts["missing_reference"]
                quality.append(dict(tolerance_pct=tol,deadline_ms=t,arm=a,registered=36,with_reference=n,
                    missing_reference=counts["missing_reference"],hits=counts["hit"],misses=counts["miss"],
                    rate=counts["hit"]/n if n else None,
                    hit_median_s=get_median(e["first_hit_s"] for e in rows if e["state"]=="hit")))
            for comparator in ARMS[1:]:
                for c in IDS:
                    for r in (1,2,3):
                        left,right=(targets[t,c,a,r,tol] for a in ("Ch4",comparator))
                        x,y=left["first_hit_s"],right["first_hit_s"]
                        state=("missing_reference" if left["state"]=="missing_reference" else
                               "both" if x is not None and y is not None else "ch4_only" if x is not None else
                               "base_only" if y is not None else "neither")
                        paired.append(dict(deadline_ms=t,case=c,rep=r,tolerance_pct=tol,comparator=comparator,
                            state=state,ch4_s=x,base_s=y,saving_s=y-x if state=="both" else None,
                            speedup=y/x if state=="both" else None))
    pair_summary = []
    for tol in TOLERANCES:
        for t in LEVELS:
            for a in ARMS[1:]:
                rows=[r for r in paired if (r["deadline_ms"],r["comparator"],r["tolerance_pct"])==(t,a,tol)]
                counts=Counter(r["state"] for r in rows)
                good=[r for r in rows if r["state"]=="both"]
                pair_summary.append(dict(deadline_ms=t,tolerance_pct=tol,comparator=a,registered=len(rows),
                    **{k:counts[k] for k in ("both","ch4_only","base_only","neither","missing_reference")},
                    median_saving_s=get_median(r["saving_s"] for r in good),
                    median_speedup=get_median(r["speedup"] for r in good)))
    energy,energy_summary,fixed,low = [],[],{},{}
    for b in ARMS[1:]:
        fixed[b] = sorted(set.intersection(*(reliable[t,a] for t in LEVELS for a in ("Ch4",b))))
        low[b] = sorted(set.intersection(*(reliable[t,a] for t in (200,300) for a in ("Ch4",b))))
        for t in LEVELS:
            for c in IDS:
                x,y=(flows[t,c,a] for a in ("Ch4",b))
                energy.append(dict(deadline_ms=t,case=c,comparator=b,ch4_success=x["success"],
                    base_success=y["success"],ch4_J=x["energy_J"],base_J=y["energy_J"],requests=x["requests"],
                    ch4_per_request_J=x["energy_per_request_J"],base_per_request_J=y["energy_per_request_J"],
                    common_reliable=int(x["reliable"] and y["reliable"]),fixed_across_deadline_mss=int(c in fixed[b]),
                    fixed_across_200_300=int(t in (200,300) and c in low[b]),
                    loss_pct=difference(x["energy_J"],y["energy_J"]) if x["reliable"] and y["reliable"] else None))
            rows=[r for r in energy if r["deadline_ms"]==t and r["comparator"]==b and r["common_reliable"]]
            delta=[r["loss_pct"] for r in rows]
            fixed_delta=[r["loss_pct"] for r in rows if r["fixed_across_deadline_mss"]]
            lower_delta=[r["loss_pct"] for r in rows if r["fixed_across_200_300"]]
            # Rounded equality at 1e-6 percentage points is treated as a tie.
            counts=Counter("win" if x< -1e-6 else "loss" if x>1e-6 else "tie" for x in delta)
            energy_summary.append(dict(deadline_ms=t,comparator=b,common_reliable=len(rows),
                mean_loss_pct=mean(delta) if rows else None,max_loss_pct=max(delta,default=None),
                fixed_mean_loss_pct=mean(fixed_delta) if fixed_delta else None,
                fixed_200_300_mean_loss_pct=mean(lower_delta) if lower_delta else None,
                **{k:counts[k] for k in ("win","tie","loss")}))
    early = []
    timings=data.read("stage_ledger")
    stage_summary=[]
    phase_names=("init","construct_score","certify_write","early_refine","tail_refine","other")
    counter_names=("quota_groups","quota_slots","quota_checks","quota_propagations")
    for t in LEVELS:
        for a in ARMS:
            group=[r for r in timings if int(r["deadline_ms"])==t and r["arm"]==a]
            phase_values={n+"_median_s":get_median(float(r[n]) for r in group) for n in phase_names}
            checked_counters={n+"_median":get_median(int(r[n]) for r in group if r.get(n,"")!="") for n in counter_names}
            stage_summary.append(dict(deadline_ms=t,arm=a,started=len(group),**phase_values,**checked_counters))
    for r in timings:
        k = key(r)
        if k[2]!="Ch4":
            continue
        target = targets[(*k,1)]
        early.append(dict(deadline_ms=k[0],case=k[1],arm=k[2],rep=k[3],
            triggered=int(r["early_invoked"]=="True"),completed=int(r["early_completed"]=="True"),
            resumed=int(r["resumed"]=="True"),actual_s=r["early_elapsed_s"],
            direct_saving_J=r["direct_saving_J"],first_quality_stage=target["origin"],
            quality_state=target["state"]))
    energy_runs = [dict(deadline_ms=t,case=c,arm=a,rep=r,requests=REGISTRATION[c,t]["requests"],
                       total_J=float(started[t,c,a,r]["J"]) if (t,c,a,r) in started and started[t,c,a,r]["safe"]=="1" else None)
                   for t,c,a,r in sorted(registered)]
    for row in energy_runs:
        row["J_per_request"]=None if row["total_J"] is None else row["total_J"]/row["requests"]
    for name,rows in dict(run_energy=energy_runs,safety_summary=summary,flow_summary=list(flows.values()),paired_first=pair_first,
                          targets=list(targets.values()),quality_summary=quality,paired_target=paired,
                          paired_target_summary=pair_summary,energy_loss=energy,energy_summary=energy_summary,
                          early_behavior=early,stage_summary=stage_summary).items():
        table(name,rows,("deadline_ms","case","arm"))
    dump(OUT/"analysis.json",dict(safety=summary,quality=quality,paired_quality=pair_summary,
        stages=stage_summary,energy=energy_summary,
        common_all_three={t:len(set.intersection(*(reliable[t,a] for a in ARMS))) for t in LEVELS},fixed_common_reliable=fixed,fixed_common_200_300=low,
        early=[dict(deadline_ms=t,triggered=sum(r["triggered"] for r in early if r["deadline_ms"]==t),
                    completed=sum(r["completed"] for r in early if r["deadline_ms"]==t),
                    resumed=sum(r["resumed"] for r in early if r["deadline_ms"]==t),
                    direct_verified=sum(r["direct_saving_J"]!="" for r in early if r["deadline_ms"]==t),
                    direct_saved=sum(r["direct_saving_J"]!="" and float(r["direct_saving_J"])>0
                                     for r in early if r["deadline_ms"]==t),
                    direct_saving_median_J=get_median(float(r["direct_saving_J"]) for r in early
                        if r["deadline_ms"]==t and r["direct_saving_J"]!=""),
                    elapsed_median_s=get_median(float(r["actual_s"]) for r in early
                        if r["deadline_ms"]==t and r["actual_s"]!=""),
                    hits_by_stage=dict(Counter(r["first_quality_stage"] for r in early
                        if r["deadline_ms"]==t and r["first_quality_stage"] is not None)))
                for t in LEVELS],
        pairs_first=[dict(deadline_ms=t,comparator=a,common=len(v),
                          median_saving_s=median(v) if v else None)
            for t in LEVELS for a in ARMS[1:]
            for v in [[r["saving_s"] for r in pair_first if r["deadline_ms"]==t and
                       r["comparator"]==a and r["saving_s"] is not None]]]))
    print("Validated 324 distinct registrations and recomputed quality at five tolerances")


if __name__=="__main__":
    main()
