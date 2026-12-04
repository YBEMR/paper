"""Summarize the paired fixed-schedule certificates without repeating simulation."""
from collections import defaultdict
import csv
import gzip

from models import OUT, REG
from study import csv_save

GROUP = ("mode","pair","basis","flow","duration_s","thermal","ambient_C","entry","feedback")

def main():
    raw=[]
    for name in ("continuous.csv.gz","normalized_long.csv.gz"):
        with gzip.open(OUT/name,"rt",encoding="utf8",newline="") as handle:
            raw.extend(csv.DictReader(handle))
    by = defaultdict(list)
    for row in raw:
        by[tuple(row[key] for key in GROUP)+ (row["reset"],)].append(row)
    ratings=[]
    for key,candidates in by.items():
        context=dict(zip((*GROUP,"reset"),key))
        ordered=sorted(candidates,key=lambda r:(float(r["energy_J"]),float(r["hotspot_hi_C"]),r["actions"]))
        lowest=ordered[0]
        coolest=min(candidates,key=lambda r:(float(r["hotspot_hi_C"]),float(r["energy_J"]),r["actions"]))
        for limit in REG["limit_C"]:
            state="status_"+str(limit)
            feasible=[row for row in ordered if row[state]=="safe"]
            best=feasible[0] if feasible else {}
            ratings.append(context|dict(limit_C=limit,candidates=len(ordered),safe=len(feasible),
                hot=sum(r[state]=="hot" for r in ordered),unresolved=sum(r[state]=="unresolved" for r in ordered),
                low_state=lowest[state],low_action=lowest["actions"],low_J=lowest["energy_J"],
                low_hot_C=lowest["hotspot_hi_C"],cool_action=coolest["actions"],cool_J=coolest["energy_J"],
                cool_hot_C=coolest["hotspot_hi_C"],safe_action=best.get("actions"),safe_J=best.get("energy_J"),
                safe_hot_C=best.get("hotspot_hi_C"),
                thermal_alternative=bool(feasible) and lowest[state]=="hot"))
    csv_save("continuous_ranking.csv.gz",ratings)
    match={tuple(row[k] for k in GROUP)+(row["actions"],row["reset"]):row for row in raw}
    pairs=[]
    for key,left in match.items():
        if key[-1]!="False" or key[:-1]+("True",) not in match:
            continue
        right=match[key[:-1]+("True",)]
        result=dict(zip(GROUP,key))|dict(actions=left["actions"],
                seam_gpu_C=left["seam_gpu_C"],seam_dla_C=left["seam_dla_C"],
                second_peak_delta_C=float(left["second_hot_hi_C"])-float(right["second_hot_hi_C"]),
                total_peak_delta_C=float(left["hotspot_hi_C"])-float(right["hotspot_hi_C"]),
                energy_delta_J=float(left["energy_J"])-float(right["energy_J"]))
        for limit in REG["limit_C"]:
            k="status_"+str(limit)
            result[k+"_inherit"]=left[k]
            result[k+"_reset"]=right[k]
        pairs.append(result)
    csv_save("inheritance.csv.gz",pairs)
    ranked={tuple(row[k] for k in GROUP)+(row["reset"],row["limit_C"]):row for row in ratings}
    decisions=[]
    for key,left in ranked.items():
        counterpart=key[:-2]+("True",key[-1])
        if key[-2]=="False" and counterpart in ranked:
            right=ranked[counterpart]
            decisions.append(dict(zip(GROUP,key[:len(GROUP)]))|dict(limit_C=key[-1],
                changed_safe_pick=left["safe_action"]!=right["safe_action"],
                has_safe_inherit=bool(left["safe_action"]),has_safe_reset=bool(right["safe_action"]),
                inherited_pick=left["safe_action"],reset_pick=right["safe_action"]))
    csv_save("inherited_rank_changes.csv.gz",decisions)
    print("Continuous ranking contexts:",len(ratings),"paired reset certificates:",len(pairs),"rank pairs:",len(decisions))

if __name__=="__main__":
    main()
