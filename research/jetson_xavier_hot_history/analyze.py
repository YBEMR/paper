"""Summarize matched runs and keep independent-pool and algorithm labels distinct."""
import csv
from itertools import combinations
from statistics import median

from common import C, HERE, SOURCE, make, read, write, table


def main():
    histories=read("histories.json")
    pool=read("pool_records.json.gz")
    runs=read("runs.json.gz")
    stage=read("stage_trace.json.gz")
    schedules=read("schedules.json.gz")
    paired,rows,extras=[],[],[]
    roll={}
    for model,hist in histories.items():
        for label,condition in hist.items():
            for flow,windows in C.FLOWS.items():
                for arm in ("Full","Load-risk","Ref-DP"):
                    k0=f"{model}/{label}/{flow}"
                    ks=[f"{k0}/{i}/{arm}" for i in range(1,4)]
                    if not all(k in runs for k in ks):
                        continue
                    points=[runs[k] for k in ks if runs[k]["admission"]=="run"]
                    safe=[p for p in points if p["safe"]]
                    row={"model":model,"history":label,"flow":flow,"arm":arm,"admitted":len(points),
                         "safe":len(safe),"reliable":len(safe)==3,
                         "median_J":median(p["selected"]["energy_J"] for p in safe) if safe else None,
                         "first_s":median(p["first_safe_s"] for p in safe) if safe else None,
                         "seed_wins":sum(p.get("stage")=="seed" for p in safe),
                         "reset_false_hot":sum(p.get("selected",{}).get("status")=="hot"
                                  and p.get("reset",{}).get("status")=="safe" for p in points),
                         "reset_delta_C":[p["selected"]["hot_hi_C"]-p["reset"]["hot_hi_C"]
                             for p in points if "hot_hi_C" in p.get("selected",{})]}
                    rows.append(row)
                    roll[k0+"/"+arm]=row
                L,F=(roll.get(k0+"/"+a) for a in ("Load-risk","Full"))
                if L and F:
                    paired.append({"model":model,"history":label,"flow":flow,"full_safe":F["safe"],
                        "load_safe":L["safe"],"full_J":F["median_J"],"load_J":L["median_J"],
                        "full_minus_load_J":F["median_J"]-L["median_J"] if
                            F["median_J"] is not None and L["median_J"] is not None else None,
                        "full_has_extra_coverage":F["safe"]>L["safe"]})
    for k,r in runs.items():
        if not r.get("safe"):
            continue
        model,history,flow,rep,arm=k.split("/")
        w=schedules[f"{model}/{history}/{flow}/{r['witness']}"]
        seq=tuple(tuple(a) for a in w["recipe"])
        candidates=pool[model][history+"/"+flow]
        shape=[]
        mapping=[]
        for x in candidates:
            p=((tuple(x["light"]),)*8 if x["light"] else ())+(tuple(x["heavy"]),)*(8 if x["light"] else 16)
            if tuple(a[1:] for a in p)==tuple(a[1:] for a in seq):
                mapping.append(x)
            if p==seq:
                shape.append(x)
        in_pool=False
        if shape:
            plan=make(C.FLOWS[flow],seq,w["initial_clock_index"])
            frozen_clock=C.clock_runs(plan.clocks[plan.who==0])
            in_pool=frozen_clock==w["GPU_clock_runs"]
        extras.append({"run":k,"in_pool_exact":in_pool,"in_pool_mapping":bool(mapping)})
    split={}
    for (label,arm) in sorted({(r["history"],r["arm"]) for r in rows}):
        z=[r for r in rows if r["history"]==label and r["arm"]==arm]
        sub=[x for k,x in stage.items() if k.split("/")[1]==label and k.split("/")[-1]==arm]
        split[label+"/"+arm]={
            "safe":sum(r["safe"] for r in z),"admitted":sum(r["admitted"] for r in z),
            "reliable":sum(r["reliable"] for r in z),"cells":len(z),
            "seed_wins":sum(r["seed_wins"] for r in z),
            "stage":{name:{s:sum(sum(r["status"]==s for r in x["certificates"][name]) for x in sub)
                           for s in ("safe","hot","unresolved","deadline","no_dp_path")}
                        for name in ("seed","search","DP")}}
    periodic=list(csv.DictReader((HERE/"periodic_menu.csv").open(encoding="utf8")))
    inversions={}
    for boundary in ("A","B"):
        variants=[v+"_"+boundary for v in ("gpu_hot","symmetric","dla_hot")]
        pairs={}
        for a,b in combinations(variants,2):
            pa={x["id"]:float(x["hot_hi_C"]) for x in periodic if x["model"]==a and x["hot_hi_C"]}
            pb={x["id"]:float(x["hot_hi_C"]) for x in periodic if x["model"]==b and x["hot_hi_C"]}
            deltas=[(pa[x]-pa[y],pb[x]-pb[y]) for x,y in combinations(pa.keys()&pb.keys(),2)]
            pairs[a+"/"+b]=sum(u*v<0 and min(abs(u),abs(v))>1e-8 for u,v in deltas)
        inversions[boundary]=pairs
    past=list(csv.DictReader((SOURCE/"xavier_trials_summary.csv").open(encoding="utf8")))
    assert len(past)==108
    reset_pool=[]
    for model,groups in pool.items():
        for flow in C.FLOWS:
            idle={r["id"]:r for r in groups["H0/"+flow]}
            for age in ("H600L","H120","H240","Hnear"):
                if age+"/"+flow not in groups:
                    continue
                pairs=[(r,idle[r["id"]]) for r in groups[age+"/"+flow]
                       if "hot_hi_C" in r and "hot_hi_C" in idle[r["id"]]]
                reset_pool.append({"model":model,"history":age,"flow":flow,"compared":len(pairs),
                    "hot_to_safe_by_reset":sum(a["status"]=="hot" and b["status"]=="safe" for a,b in pairs),
                    "unresolved_to_safe_by_reset":sum(a["status"]=="unresolved" and b["status"]=="safe"
                                                       for a,b in pairs),
                    "max_peak_delta_C":max(a["hot_hi_C"]-b["hot_hi_C"] for a,b in pairs)})
    table("paired_cells.csv",paired)
    table("coverage.csv",rows)
    table("pool_reset.csv",reset_pool)
    write("summary.json",{"formal":split,"past":{"rows":len(past),"safe":sum(x["safe"]=="True" for x in past)},
          "outside":extras,"rank_reversals":inversions,
          "reset_hot_to_safe":sum(r["reset_false_hot"] for r in rows),
          "max_reset_peak_underestimate_C":max(d for r in rows for d in r["reset_delta_C"])})


if __name__=="__main__":
    main()
