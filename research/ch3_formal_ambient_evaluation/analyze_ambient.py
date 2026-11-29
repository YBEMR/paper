"""Matched-temperature energy, common support, coverage and disjoint diagnostic sets."""
from collections import Counter,defaultdict
from itertools import combinations
from statistics import mean,median

from ambient_data import ARMS,CASES,HERE,PARTS,PEAKS,TEMPS,data,eligible35,read_csv,write


def summary(values):
    return dict(mean=mean(values),median=median(values),min=min(values),max=max(values)) if values else dict.fromkeys(("mean","median","min","max"))


def joined(cases):
    return ",".join(sorted(cases))


def main():
    reuse=eligible35()
    cells,flows,pairs,certs=data("cells"),data("flow_results"),data("flow_pairs"),data("certificates")
    codes=[o["id"] for o in CASES]
    index={(int(r["ambient"]),r["case"],r["arm"]):r for r in flows}
    pi={(int(r["ambient"]),r["case"],r["other"]):r for r in pairs}
    ci={(int(r["ambient"]),r["case"],r["arm"],int(r["rep"])):r for r in cells}
    reason_file=HERE/"config/blocked_cells.csv"
    reasons={(int(r["ambient"]),r["case"],r["arm"],int(r["rep"])):r["reason"] for r in read_csv(reason_file)} if reason_file.is_file() else {}
    census=[]
    for t in TEMPS:
        for c in codes:
            for a in ARMS:
                for rep in (1,2,3):
                    k=t,c,a,rep
                    r=ci.get(k)
                    assert not (r and k in reasons)
                    state=("success" if int(r["safe"]) else "failed") if r else "blocked"
                    census.append(dict(ambient=t,batch="historical35" if t==35 else "new",case=c,arm=a,rep=rep,
                                       state=state,reason=r["outcome"] if r else reasons.get(k,"no closed receipt; see batch account")))
    write("census",census,("ambient","case","arm","rep","state","reason"))
    sample=[]
    temp_pairs=[]
    temp_summary=[]
    fixed=[]
    fixed_pair=[]
    fixed_pair_points=[]
    fixed_changes=[]
    fixed_change_summary=[]
    reasons_changed=[]
    for a in ARMS:
        valid={t:{c for c in codes if int(index[t,c,a]["reliable"])} for t in TEMPS}
        common_all=set.intersection(*(valid[t] for t in TEMPS)) if reuse else set()
        for t in TEMPS:
            vals=[float(index[t,c,a]["J"]) for c in sorted(common_all)]
            for c in codes:
                sample.append(dict(arm=a,ambient=t,case=c,reliable=int(c in valid[t]),fixed_three=int(c in common_all),
                                   fixed_J=index[t,c,a]["J"] if c in common_all else None))
            fixed.append(dict(arm=a,ambient=t,n=len(common_all),cases=joined(common_all),mean_J=mean(vals) if vals else None,
                              median_J=median(vals) if vals else None,eligible35=int(reuse)))
        for lo,hi in combinations(TEMPS,2):
            permitted=(35 not in (lo,hi)) or reuse
            both=valid[lo]&valid[hi] if permitted else set()
            changes=[]
            fixed_vals=[]
            for c in codes:
                x,y=index[lo,c,a],index[hi,c,a]
                change=(float(y["J"])/float(x["J"])-1)*100 if c in both else None
                delta=float(y["J"])-float(x["J"]) if c in both else None
                one=dict(arm=a,low_C=lo,high_C=hi,case=c,low_reliable=x["reliable"],high_reliable=y["reliable"],
                         paired=int(c in both),fixed_three=int(c in common_all),J_low=x["J"],J_high=y["J"],
                         difference_J=delta,change_pct=change,comparison_eligible=int(permitted))
                temp_pairs.append(one)
                if change is not None:
                    changes.append(change)
                if c in common_all:
                    fixed_changes.append(one)
                    fixed_vals.append(change)
                if int(x["reliable"])!=int(y["reliable"]):
                    reasons_changed.append(dict(arm=a,case=c,low_C=lo,high_C=hi,low_safe=x["safe"],high_safe=y["safe"],
                                                low_reliable=x["reliable"],high_reliable=y["reliable"]))
            base=dict(arm=a,low_C=lo,high_C=hi,n=len(both),cases=joined(both),comparison_eligible=int(permitted),
                      low_only=len(valid[lo]-valid[hi]),high_only=len(valid[hi]-valid[lo]),neither=12-len(valid[lo]|valid[hi]))
            temp_summary.append(dict(**base,**{k+"_change_pct":v for k,v in summary(changes).items()}))
            fixed_change_summary.append(dict(arm=a,low_C=lo,high_C=hi,n=len(common_all),cases=joined(common_all),
                                       **{k+"_change_pct":v for k,v in summary(fixed_vals).items()}))
        if a=="Proposed":
            continue
        allpair={c for c in codes if all(int(pi[t,c,a]["common"]) for t in TEMPS)} if reuse else set()
        for t in TEMPS:
            vals=[float(pi[t,c,a]["saving_pct"]) for c in sorted(allpair)]
            fixed_pair.append(dict(other=a,ambient=t,n=len(allpair),cases=joined(allpair),
                                   **{k+"_saving_pct":v for k,v in summary(vals).items()}))
            for c in codes:
                fixed_pair_points.append(dict(other=a,ambient=t,case=c,in_fixed=int(c in allpair),
                                     saving_pct=pi[t,c,a]["saving_pct"] if c in allpair else None))
    for name,rows,fallback in (
        ("temperature_membership",sample,("arm","ambient","case","fixed_three")),
        ("temperature_pairs",temp_pairs,("arm","low_C","high_C","case","change_pct")),
        ("temperature_comparisons",temp_summary,("arm","low_C","high_C","n","mean_change_pct")),
        ("fixed_temperature_energy",fixed,("arm","ambient","n","mean_J","cases")),
        ("fixed_temperature_changes",fixed_changes,("arm","low_C","high_C","case","change_pct")),
        ("fixed_temperature_comparisons",fixed_change_summary,("arm","low_C","high_C","n","mean_change_pct")),
        ("fixed_pair_savings",fixed_pair,("other","ambient","n","mean_saving_pct","cases")),
        ("fixed_pair_flows",fixed_pair_points,("other","ambient","case","in_fixed","saving_pct")),
        ("changed_coverage",reasons_changed,("arm","case","low_C","high_C","low_safe","high_safe"))):
        write(name,rows,fallback)

    peaks=[{k:r[k] for k in ("ambient","batch","source_commit","case","arm","rep","plan","J","peak_C","thermal_margin_C","slack_ms",*PEAKS)}
           for r in cells if int(r["safe"])]
    write("safe_peaks",peaks,("ambient","case","arm","rep","peak_C","thermal_margin_C"))
    unique={}
    for r in certs:
        if not int(r["eligible"]) or r["status"]=="SAFE":
            continue
        k=tuple(r[n] for n in ("ambient","case","arm","rep","plan"))
        if k not in unique:
            unique[k]={n:r[n] for n in ("ambient","batch","source_commit","case","arm","rep","plan","status","peak_C","thermal_margin_C",
                                        "slack_ms","thermal_excess_C","deadline_excess_ms",*PEAKS)}
            unique[k]["run_safe"]=ci[int(r["ambient"]),r["case"],r["arm"],int(r["rep"])]["safe"]
            unique[k]["certified_occurrences"]=0
            unique[k]["first_t"]=r["t"]
        assert unique[k]["status"]==r["status"]
        unique[k]["certified_occurrences"]+=1
    failures=list(unique.values())
    write("failed_candidates",failures,("ambient","case","arm","rep","plan","status","peak_C","thermal_margin_C","certified_occurrences"))
    counts=[]
    for t in TEMPS:
        for a in ARMS:
            matches=[r for r in failures if int(r["ambient"])==t and r["arm"]==a]
            ok=[r for r in peaks if int(r["ambient"])==t and r["arm"]==a]
            for status in ("HOT","OUT_OF_MODEL","UNRESOLVED"):
                block=[r for r in matches if r["status"]==status]
                counts.append(dict(ambient=t,arm=a,status=status,unique_run_plan=len(block),
                              deliveries=sum(r["certified_occurrences"] for r in block),
                              distinct_cells=len({(r["case"],r["rep"]) for r in block}),
                              max_peak_upper_C=max((float(r["peak_C"]) for r in block),default=None),
                              max_excess_over_80_C=max((float(r["thermal_excess_C"]) for r in block),default=None)))
    write("candidate_status",counts,("ambient","arm","status","unique_run_plan"))
    reps={(int(r["ambient"]),r["case"],r["arm"]):r for r in data("representatives")}
    components=[]
    for row in temp_pairs:
        if not row["paired"]:
            continue
        lo,hi,c,a=row["low_C"],row["high_C"],row["case"],row["arm"]
        x,y=reps[lo,c,a],reps[hi,c,a]
        delta=float(y["J"])-float(x["J"])
        diffs={k:float(y[k])-float(x[k]) for k in PARTS}
        assert abs(sum(diffs.values())-delta)<2e-8
        components.append(dict(arm=a,case=c,low_C=lo,high_C=hi,fixed_three=row["fixed_three"],
                               low_rep=x["rep"],high_rep=y["rep"],total_delta_J=delta,**diffs))
    write("temperature_components",components,("arm","case","low_C","high_C","total_delta_J",*PARTS))
    assert len(census)==756 and len(temp_pairs)==252 and len(sample)==252 and len(fixed_pair_points)==216


if __name__=="__main__":
    main()

