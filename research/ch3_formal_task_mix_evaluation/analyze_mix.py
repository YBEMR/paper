"""Matched-load energy, common support, coverage and disjoint diagnostic sets."""
from collections import Counter,defaultdict
from itertools import combinations
from statistics import mean,median

from mix_data import ARMS,CASES,HERE,PARTS,PEAKS,LEVELS,data,read_csv,write


def summary(values):
    return dict(mean=mean(values),median=median(values),min=min(values),max=max(values)) if values else dict.fromkeys(("mean","median","min","max"))


def joined(cases):
    return ",".join(sorted(cases))


def main():
    cells,flows,pairs,certs=data("cells"),data("flow_results"),data("flow_pairs"),data("certificates")
    codes=[o["id"] for o in CASES]
    index={(int(r["mix_pct"]),r["case"],r["arm"]):r for r in flows}
    pi={(int(r["mix_pct"]),r["case"],r["other"]):r for r in pairs}
    ci={(int(r["mix_pct"]),r["case"],r["arm"],int(r["rep"])):r for r in cells}
    reason_file=HERE/"config/blocked_cells.csv"
    reasons={(int(r["mix_pct"]),r["case"],r["arm"],int(r["rep"])):r["reason"] for r in read_csv(reason_file)} if reason_file.is_file() else {}
    census=[]
    for t in LEVELS:
        for c in codes:
            for a in ARMS:
                for rep in (1,2,3):
                    k=t,c,a,rep
                    r=ci.get(k)
                    assert not (r and k in reasons)
                    state=("success" if int(r["safe"]) else "failed") if r else "blocked"
                    census.append(dict(mix_pct=t,batch="new",case=c,arm=a,rep=rep,
                                       state=state,reason=r["outcome"] if r else reasons.get(k,"no closed receipt; see batch account")))
    write("census",census,("mix_pct","case","arm","rep","state","reason"))
    sample=[]
    load_pairs=[]
    load_summary=[]
    fixed=[]
    fixed_pair=[]
    fixed_pair_points=[]
    pair_subset=[]
    pair_subset_points=[]
    fixed_changes=[]
    fixed_change_summary=[]
    reasons_changed=[]
    for a in ARMS:
        valid={t:{c for c in codes if int(index[t,c,a]["reliable"])} for t in LEVELS}
        common_all=set.intersection(*(valid[t] for t in LEVELS))
        for t in LEVELS:
            vals=[float(index[t,c,a]["J"]) for c in sorted(common_all)]
            per_req=[float(index[t,c,a]["mJ_per_request"]) for c in sorted(common_all)]
            for c in codes:
                sample.append(dict(arm=a,mix_pct=t,case=c,reliable=int(c in valid[t]),fixed_three=int(c in common_all),
                                   fixed_J=index[t,c,a]["J"] if c in common_all else None))
            fixed.append(dict(arm=a,mix_pct=t,n=len(common_all),cases=joined(common_all),mean_J=mean(vals) if vals else None,
                              median_J=median(vals) if vals else None,
                              mean_mJ_per_request=mean(per_req) if per_req else None,same_batch=1))
        for lo,hi in combinations(LEVELS,2):
            both=valid[lo]&valid[hi]
            changes=[]
            fixed_vals=[]
            for c in codes:
                x,y=index[lo,c,a],index[hi,c,a]
                change=(float(y["J"])/float(x["J"])-1)*100 if c in both else None
                delta=float(y["J"])-float(x["J"]) if c in both else None
                unit_delta=(float(y["mJ_per_request"])/float(x["mJ_per_request"])-1)*100 if c in both else None
                one=dict(arm=a,low_pct=lo,high_pct=hi,case=c,low_reliable=x["reliable"],high_reliable=y["reliable"],
                         paired=int(c in both),fixed_three=int(c in common_all),J_low=x["J"],J_high=y["J"],
                         low_mJ_per_request=x["mJ_per_request"],high_mJ_per_request=y["mJ_per_request"],
                         difference_J=delta,change_pct=change,per_request_change_pct=unit_delta,comparison_eligible=1)
                load_pairs.append(one)
                if change is not None:
                    changes.append(change)
                if c in common_all:
                    fixed_changes.append(one)
                    fixed_vals.append(change)
                if int(x["reliable"])!=int(y["reliable"]):
                    reasons_changed.append(dict(arm=a,case=c,low_pct=lo,high_pct=hi,low_safe=x["safe"],high_safe=y["safe"],
                                                low_reliable=x["reliable"],high_reliable=y["reliable"]))
            base=dict(arm=a,low_pct=lo,high_pct=hi,n=len(both),cases=joined(both),comparison_eligible=1,
                      low_only=len(valid[lo]-valid[hi]),high_only=len(valid[hi]-valid[lo]),neither=12-len(valid[lo]|valid[hi]))
            per_req=[r["per_request_change_pct"] for r in load_pairs if r["low_pct"]==lo and r["high_pct"]==hi and r["arm"]==a and r["paired"]]
            fixed_req=[r["per_request_change_pct"] for r in fixed_changes if r["low_pct"]==lo and r["high_pct"]==hi and r["arm"]==a]
            load_summary.append(dict(**base,**{k+"_per_request_change_pct":v for k,v in summary(per_req).items()},**{k+"_change_pct":v for k,v in summary(changes).items()}))
            fixed_change_summary.append(dict(**{k+"_per_request_change_pct":v for k,v in summary(fixed_req).items()},arm=a,low_pct=lo,high_pct=hi,n=len(common_all),cases=joined(common_all),
                                       **{k+"_change_pct":v for k,v in summary(fixed_vals).items()}))
        if a=="Proposed":
            continue
        for lo,hi in combinations(LEVELS,2):
            agreed={c for c in codes if all(int(pi[t,c,a]["common"]) for t in (lo,hi))}
            for level in (lo,hi):
                gains=[float(pi[level,c,a]["saving_pct"]) for c in sorted(agreed)]
                pair_subset.append(dict(other=a,low_pct=lo,high_pct=hi,mix_pct=level,n=len(agreed),cases=joined(agreed),
                                   **{k+"_saving_pct":v for k,v in summary(gains).items()}))
                for c in codes:
                    pair_subset_points.append(dict(other=a,low_pct=lo,high_pct=hi,mix_pct=level,case=c,in_fixed=int(c in agreed),
                                                   saving_pct=pi[level,c,a]["saving_pct"] if c in agreed else None))
        allpair={c for c in codes if all(int(pi[t,c,a]["common"]) for t in LEVELS)}
        for t in LEVELS:
            vals=[float(pi[t,c,a]["saving_pct"]) for c in sorted(allpair)]
            fixed_pair.append(dict(other=a,mix_pct=t,n=len(allpair),cases=joined(allpair),
                                   **{k+"_saving_pct":v for k,v in summary(vals).items()}))
            for c in codes:
                fixed_pair_points.append(dict(other=a,mix_pct=t,case=c,in_fixed=int(c in allpair),
                                     saving_pct=pi[t,c,a]["saving_pct"] if c in allpair else None))
    for name,rows,fallback in (
        ("mix_membership",sample,("arm","mix_pct","case","fixed_three")),
        ("mix_pairs",load_pairs,("arm","low_pct","high_pct","case","change_pct")),
        ("mix_comparisons",load_summary,("arm","low_pct","high_pct","n","mean_change_pct")),
        ("fixed_mix_energy",fixed,("arm","mix_pct","n","mean_J","cases")),
        ("fixed_mix_changes",fixed_changes,("arm","low_pct","high_pct","case","change_pct")),
        ("fixed_mix_comparisons",fixed_change_summary,("arm","low_pct","high_pct","n","mean_change_pct")),
        ("pair_subset_savings",pair_subset,("other","low_pct","high_pct","mix_pct","n","cases","mean_saving_pct")),
        ("pair_subset_flows",pair_subset_points,("other","low_pct","high_pct","mix_pct","case","in_fixed","saving_pct")),
        ("fixed_pair_savings",fixed_pair,("other","mix_pct","n","mean_saving_pct","cases")),
        ("fixed_pair_flows",fixed_pair_points,("other","mix_pct","case","in_fixed","saving_pct")),
        ("changed_coverage",reasons_changed,("arm","case","low_pct","high_pct","low_safe","high_safe"))):
        write(name,rows,fallback)

    delivery=defaultdict(Counter)
    for r in certs:
        t,a=int(r["mix_pct"]),r["arm"]
        run=ci[t,r["case"],a,int(r["rep"])]
        if int(r["eligible"]):category="eligible"
        elif not r["t"]:category="unconfirmed"
        elif float(r["t"])>min(60,float(run["wall_s"])):category="past_cell_cutoff"
        else:category="past_search_phase"
        delivery[t,a][category]+=1
    write("delivery_timing",[dict(mix_pct=t,arm=a,**{k:delivery[t,a][k] for k in
         ("eligible","past_cell_cutoff","past_search_phase","unconfirmed")}) for t in LEVELS for a in ARMS],
         ("mix_pct","arm","eligible","past_cell_cutoff","past_search_phase","unconfirmed"))
    peaks=[{k:r[k] for k in ("mix_pct","batch","source_commit","case","arm","rep","plan","J","peak_C","thermal_margin_C","slack_ms",*PEAKS)}
           for r in cells if int(r["safe"])]
    write("safe_peaks",peaks,("mix_pct","case","arm","rep","peak_C","thermal_margin_C"))
    unique={}
    for r in certs:
        if not int(r["eligible"]) or r["status"]=="SAFE":
            continue
        k=tuple(r[n] for n in ("mix_pct","case","arm","rep","plan"))
        if k not in unique:
            unique[k]={n:r[n] for n in ("mix_pct","batch","source_commit","case","arm","rep","plan","status","peak_C","thermal_margin_C",
                                        "slack_ms","thermal_excess_C","deadline_excess_ms",*PEAKS)}
            unique[k]["run_safe"]=ci[int(r["mix_pct"]),r["case"],r["arm"],int(r["rep"])]["safe"]
            unique[k]["certified_occurrences"]=0
            unique[k]["first_t"]=r["t"]
        assert unique[k]["status"]==r["status"]
        unique[k]["certified_occurrences"]+=1
    failures=list(unique.values())
    write("failed_candidates",failures,("mix_pct","case","arm","rep","plan","status","peak_C","thermal_margin_C","certified_occurrences"))
    counts=[]
    for t in LEVELS:
        for a in ARMS:
            matches=[r for r in failures if int(r["mix_pct"])==t and r["arm"]==a]
            for status in ("HOT","OUT_OF_MODEL","UNRESOLVED"):
                block=[r for r in matches if r["status"]==status]
                counts.append(dict(mix_pct=t,arm=a,status=status,unique_run_plan=len(block),
                              deliveries=sum(r["certified_occurrences"] for r in block),
                              distinct_cells=len({(r["case"],r["rep"]) for r in block}),
                              max_peak_upper_C=max((float(r["peak_C"]) for r in block),default=None),
                              max_excess_over_80_C=max((float(r["thermal_excess_C"]) for r in block),default=None)))
    write("candidate_status",counts,("mix_pct","arm","status","unique_run_plan"))
    reps={(int(r["mix_pct"]),r["case"],r["arm"]):r for r in data("representatives")}
    components=[]
    for row in load_pairs:
        if not row["paired"]:
            continue
        lo,hi,c,a=row["low_pct"],row["high_pct"],row["case"],row["arm"]
        x,y=reps[lo,c,a],reps[hi,c,a]
        delta=float(y["J"])-float(x["J"])
        diffs={k:float(y[k])-float(x[k]) for k in PARTS}
        assert abs(sum(diffs.values())-delta)<2e-8
        norm_diffs={part.removesuffix("_J")+"_mJ_per_request":1000*(float(y[part])/int(y["requests"])-float(x[part])/int(x["requests"])) for part in PARTS}
        norm_total=1000*(float(y["J"])/int(y["requests"])-float(x["J"])/int(x["requests"]))
        assert abs(sum(norm_diffs.values())-norm_total)<2e-8
        components.append(dict(arm=a,total_delta_mJ_per_request=norm_total,**norm_diffs,case=c,low_pct=lo,high_pct=hi,fixed_three=row["fixed_three"],
                               low_rep=x["rep"],high_rep=y["rep"],total_delta_J=delta,**diffs))
    write("mix_components",components,("arm","case","low_pct","high_pct","total_delta_J",*PARTS))
    assert len(census)==756 and len(load_pairs)==252 and len(sample)==252 and len(fixed_pair_points)==216


if __name__=="__main__":
    main()
