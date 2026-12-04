"""Reduce the new timing and electrothermal certificates to common-pool comparisons."""
from collections import defaultdict
from common import LIMITS,OUT,R,dump_csv,read_csv

KEYS=("pair","flow","duration_s","model","route","ambient_C","entry","feedback")

def summarize():
    detailed=read_csv(OUT/"continuous.csv.gz")
    groups=defaultdict(list)
    for r in detailed:
        groups[tuple(r[x] for x in KEYS)].append(r)
    results=[]
    for key,items in groups.items():
        context=dict(zip(KEYS,key))
        rank=sorted(items,key=lambda x:(float(x["energy_J"]),float(x["hotspot_hi_C"]),x["actions"]))
        coldest=min(items,key=lambda x:float(x["hotspot_hi_C"]))
        for limit in LIMITS:
            field=f"status_{limit}"
            safe=[x for x in rank if x[field]=="safe"]
            first=rank[0]
            best=safe[0] if safe else None
            results.append(context|dict(limit_C=limit,candidates=len(items),safe=len(safe),
                unresolved=sum(x[field]=="unresolved" for x in items),classification=
                "lowest_safe" if first[field]=="safe" else
                "alternative" if safe and first[field]=="hot" else "unresolved_low" if safe else "no_safe_in_pool",
                min_action=first["actions"],min_roles=first["roles"],min_J=first["energy_J"],min_hot=first["hotspot_hi_C"],
                entry_peak=first["entry_peak_C"],lowest_peak=coldest["hotspot_hi_C"],lowest_peak_J=coldest["energy_J"],
                best_safe_action=best["actions"] if best else None, best_safe_roles=best["roles"] if best else None,
                best_safe_J=best["energy_J"] if best else None,best_safe_hot=best["hotspot_hi_C"] if best else None,
                energy_cost_pct=100*(float(best["energy_J"])/float(first["energy_J"])-1) if best else None,
                cooler_delta_C=float(first["hotspot_hi_C"])-float(coldest["hotspot_hi_C"])))
    dump_csv("continuous_ranking.csv.gz",results)
    noentry=lambda r: tuple(r[k] for k in KEYS if k!="entry")
    cold_by={(*noentry(r),r["limit_C"]):r for r in results if r["entry"]=="cold"}
    paired=[]
    for hot in results:
        cold=cold_by.get((*noentry(hot),hot["limit_C"]))
        if hot["entry"]=="history" and cold is not None:
            paired.append({k:hot[k] for k in KEYS if k!="entry"}|dict(limit_C=hot["limit_C"],
                cold_min_hot=cold["min_hot"],history_min_hot=hot["min_hot"],
                same_min_action=hot["min_action"]==cold["min_action"],
                same_safe_pick=hot["best_safe_action"]==cold["best_safe_action"],
                cold_class=cold["classification"],history_class=hot["classification"]))
    dump_csv("history_pairs.csv",paired)
    print("Covered",len(detailed),"replays;",len(results),"ranking rows;",len(paired),"history pairs",flush=True)

def algorithms():
    path=OUT/"algorithm.csv"
    if not path.is_file():
        return
    runs=read_csv(path)
    groups=defaultdict(dict)
    for run in runs:
        groups[run["case"],run["repeat"]][run["arm"]]=run
    pairs=[]
    for (case,repeat),rows in groups.items():
        for arm in R["algorithm"]["arm"][1:]:
            if "full" not in rows or arm not in rows:
                continue
            a,b=rows["full"],rows[arm]
            safe=(a["safe"],b["safe"])==("True","True")
            pairs.append(dict(case=case,model=a["model"],flow=a["flow"],repeat=repeat,contrast=arm,
                   both_safe=safe,full_safe=a["safe"],other_safe=b["safe"],
                   full_first_s=a["first_s"],other_first_s=b["first_s"],
                   full_J=a.get("energy_J"),other_J=b.get("energy_J"),
                   savings_pct=100*(1-float(a["energy_J"])/float(b["energy_J"])) if safe else None))
    dump_csv("algorithm_pairs.csv",pairs)

if __name__=="__main__":
    summarize()
    algorithms()
