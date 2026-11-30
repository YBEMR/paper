"""Pair simultaneous ablation runs and recover five target tolerances from delivered incumbents."""
from collections import Counter,defaultdict
import json
from pathlib import Path
from statistics import mean,median
import sys

HERE=Path(__file__).resolve().parent
OUT=HERE/"results"
sys.path.insert(0,str(HERE.parent/"ch3_formal_energy_evaluation"))
import formal_data as data
from formal_data import CASES,dump,table

data.TABLES=OUT/"tables"
ARMS=("A","B","C","R")
SHORT=ARMS[:3]
CASES_IDS=tuple(r["id"] for r in CASES)
PAIRS=(("B","A"),("C","B"),("C","A"),("C","R"),("A","R"),("B","R"))
TOL=(0,1,2,3,5)
WORK=("first_complete_pool_s","first_s","finished_constructs","full_window_expansions",
      "furthest_window","terminal_candidates","quota_checks","quota_groups","search_certificates","all_certificates",
      "construct_score","certify_write","early_refine","tail_refine","search_kernel_s","dp_kernel_s",
      "tail_nominated","tail_started","tail_completed")


def key(r):
    return r["case"],r["arm"],int(r["rep"])


def number(row,name):
    return float(row[name]) if row.get(name) not in (None,"") else None


def med(x):
    v=[r for r in x if r is not None]
    return median(v) if v else None


def main():
    cells={key(r):r for r in data.read("cells")}
    blocked={key(r):r for r in data.read("unstarted")}
    registered={(c,a,r) for c in CASES_IDS for a in ARMS for r in (1,2,3)}
    assert cells.keys().isdisjoint(blocked) and cells.keys()|blocked.keys()==registered
    archive_steps=defaultdict(list)
    for row in data.read("steps"):
        k=key(row)
        if cells[k]["safe"]=="1":
            assert row["eligible"]=="1" and row["status"]=="SAFE"
            archive_steps[k].append(row)
    cert_index=defaultdict(list)
    for r in data.read("certificates"):
        if r["eligible"]=="1":
            cert_index[key(r)].append(r)
    ledger={key(r):r for r in data.read("stage_ledger")}
    observations={k:dict(r,**{name:v for name,v in ledger[k].items() if name not in r}) for k,r in cells.items()}
    outputs={}
    for arm in ARMS:
        for c in CASES_IDS:
            valid=[cells[k] for k in ((c,arm,r) for r in (1,2,3)) if k in cells and cells[k]["safe"]=="1"]
            outputs[c,arm]=dict(case=c,arm=arm,safe_repeats=len(valid),reliable=int(len(valid)>=2),
                J=med(number(r,"J") for r in valid),max_peak_C=max((float(r["peak_C"]) for r in valid),default=None),
                min_slack_ms=min((float(r["slack_ms"]) for r in valid),default=None),
                reference_hi=med(number(r,"hi") for r in valid) if arm=="R" and len(valid)>=2 else None)
    reliable={a:{c for c in CASES_IDS if outputs[c,a]["reliable"]} for a in ARMS}
    per_arm=[]
    for a in ARMS:
        rows=[v for k,v in observations.items() if k[1]==a]
        outcomes=Counter(r["outcome"] for r in rows)
        safe=[r for r in rows if r["safe"]=="1"]
        per_arm.append(dict(arm=a,registered=36,started=len(rows),blocked=36-len(rows),safe=len(safe),
            reliable=len(reliable[a]),outcomes=json.dumps(outcomes,ensure_ascii=False),
            peak_upper_max_C=max((float(r["peak_C"]) for r in safe),default=None),
            min_deadline_slack_ms=min((float(r["slack_ms"]) for r in safe),default=None),
            **{k+"_median":med(number(r,k) for r in rows) for k in WORK}))
    day, work_summary, energy, energy_summary=[],[],[],[]
    targets={}
    for tol in TOL:
        for c,a,r in sorted(registered):
            ref=outputs[c,"R"]["reference_hi"]
            limit=ref*(1+tol/100) if ref is not None else None
            s=next((row for row in archive_steps[c,a,r] if float(row["hi"])<=limit),None) if limit is not None else None
            targets[c,a,r,tol]=dict(case=c,arm=a,rep=r,tolerance_pct=tol,reference_hi=ref,target=limit,
                state="missing_reference" if ref is None else "hit" if s else "miss",
                first_s=float(s["t"]) if s else None,stage=s["stream"] if s else None)
    rates=[]
    for a in ARMS:
        for tol in TOL:
            rows=[r for k,r in targets.items() if k[1]==a and k[3]==tol]
            c=Counter(r["state"] for r in rows)
            valid=36-c["missing_reference"]
            rates.append(dict(arm=a,tolerance_pct=tol,registered=36,with_reference=valid,hit=c["hit"],
                              miss=c["miss"],missing_reference=c["missing_reference"],
                              rate=c["hit"]/valid if valid else None,hit_median_s=med(r["first_s"] for r in rows)))
    target_pairs=[]
    target_summary=[]
    for left,right in PAIRS:
        matched=[]
        differences=[]
        for c in CASES_IDS:
            a,b=outputs[c,left],outputs[c,right]
            valid=c in reliable[left]&reliable[right]
            change=100*(a["J"]/b["J"]-1) if valid else None
            energy.append(dict(left=left,right=right,case=c,left_safe=a["safe_repeats"],right_safe=b["safe_repeats"],
                               left_J=a["J"],right_J=b["J"],jointly_reliable=int(valid),change_pct=change))
            if valid:
                differences.append(change)
            for rep in (1,2,3):
                r1=observations.get((c,left,rep),{})
                r0=observations.get((c,right,rep),{})
                obs=dict(left=left,right=right,case=c,rep=rep,
                         jointly_safe=int(r1.get("safe")==r0.get("safe")=="1"))
                for field in WORK:
                    x,y=number(r1,field),number(r0,field)
                    obs.update({f"left_{field}":x,f"right_{field}":y,f"saving_{field}":y-x if x is not None and y is not None else None})
                if (left,right)==("C","B") and archive_steps[c,"B",rep]:
                    reference_map=archive_steps[c,"B",rep][-1]["mapping_sha256"]
                    tested=cert_index[c,"C",rep]
                    obs.update(B_final_mapping=reference_map,
                        C_certified_B_mapping=int(any(e["mapping_sha256"]==reference_map for e in tested)),
                        C_search_certified_B_mapping=int(any(e["stream"]=="search" and e["mapping_sha256"]==reference_map for e in tested)))
                day.append(obs)
                matched.append(obs)
        counts=Counter("win" if v< -1e-6 else "loss" if v>1e-6 else "tie" for v in differences)
        energy_summary.append(dict(left=left,right=right,common=len(differences),
            mean_change_pct=mean(differences) if differences else None,max_change_pct=max(differences,default=None),
            **{n:counts[n] for n in ("win","tie","loss")}))
        work_summary.append(dict(left=left,right=right,jointly_safe=sum(r["jointly_safe"] for r in matched),
            **{f"{f}_saving_median":med(r[f"saving_{f}"] for r in matched) for f in WORK},
            **{f"{f}_pairs":sum(r[f"saving_{f}"] is not None for r in matched) for f in WORK}))
        for tol in TOL:
            rows=[]
            for c in CASES_IDS:
                for rep in (1,2,3):
                    a,b=(targets[c,k,rep,tol] for k in (left,right))
                    x,y=a["first_s"],b["first_s"]
                    state=("missing_reference" if a["state"]=="missing_reference" else
                           "both" if x is not None and y is not None else "left_only" if x is not None else
                           "right_only" if y is not None else "neither")
                    rows.append(dict(left=left,right=right,tolerance_pct=tol,case=c,rep=rep,state=state,
                                     left_s=x,right_s=y,saving_s=y-x if state=="both" else None,
                                     speedup=y/x if state=="both" else None))
            target_pairs.extend(rows)
            c=Counter(r["state"] for r in rows)
            target_summary.append(dict(left=left,right=right,tolerance_pct=tol,registered=len(rows),
                 **{k:c[k] for k in ("both","left_only","right_only","neither","missing_reference")},
                 median_saving_s=med(r["saving_s"] for r in rows),median_speedup=med(r["speedup"] for r in rows)))
    early=[]
    for k in sorted(registered):
        if k[1]!="C":
            continue
        r=cells.get(k,{})
        fields=("early_started","early_completed","early_resumed","early_timeout","early_elapsed_s","early_pre_J","early_post_J",
                "early_direct_saving_J","early_pre_plan","early_post_plan","early_final_incumbent","tail_nominated",
                "tail_started","tail_completed","hot_nominated","hot_started")
        early.append(dict(case=k[0],arm=k[1],rep=k[2],**{f:r.get(f) for f in fields},
                          hit_stage_0=targets[(*k,0)]["stage"],hit_stage_1=targets[(*k,1)]["stage"]))
    for name,rows in dict(arm_summary=per_arm,flow_summary=list(outputs.values()),paired_work=day,work_summary=work_summary,
         energy_pairs=energy,energy_summary=energy_summary,targets=list(targets.values()),quality_rates=rates,
         target_pairs=target_pairs,target_summary=target_summary,early_behavior=early).items():
        table(name,rows,("case","arm","rep"))
    summary_early={f:sum(int(r[f] or 0) for r in early) for f in
                   ("early_started","early_completed","early_resumed","early_timeout","early_final_incumbent")}
    opportunity=[r for r in day if r["left"]=="C" and r["right"]=="B" and r.get("B_final_mapping")]
    summary_early.update(B_final_mappings=len(opportunity),C_certified_B_mapping=sum(r["C_certified_B_mapping"] for r in opportunity),
        C_search_certified_B_mapping=sum(r["C_search_certified_B_mapping"] for r in opportunity),
        safe_direct=sum(number(r,"early_post_J") is not None for r in early),
        saving_median_J=med(number(r,"early_direct_saving_J") for r in early),
        elapsed_median_s=med(number(r,"early_elapsed_s") for r in early),
        first_hits_early_0=sum(r["hit_stage_0"]=="early" for r in early),
        first_hits_early_1=sum(r["hit_stage_1"]=="early" for r in early))
    dump(OUT/"analysis.json",dict(arms=per_arm,work=work_summary,energy=energy_summary,quality=rates,
                                  paired_quality=target_summary,early=summary_early))
    print("Validated 144 registrations, formal paired results and five quality tolerances")


if __name__=="__main__":
    main()
