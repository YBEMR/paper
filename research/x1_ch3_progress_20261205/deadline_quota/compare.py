"""Produce paired tables from complete certificates, retaining failed flows in denominators."""
import csv
from statistics import mean
from run import CFG,HERE,OUT,load_record

def write(name,rows):
    with (HERE/name).open("w",encoding="utf8",newline="") as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)

def main():
    rows=[];groups={}
    for dim in ("two","four"):
        for file in sorted((OUT/dim/"bounded").glob("*.json.gz")):
            a,b=[load_record(OUT/dim/m/file.name) for m in ("original","bounded")]
            c=a["case"];cid=c["id"];assert a["jobs_hash"]==b["jobs_hash"]
            if dim=="two":group=next(k for k,ids in CFG["two"].items() if cid in ids)
            elif cid=="tight":group="18_ms"
            elif cid in CFG["adjacent_ms"]:group="19_24_ms"
            elif c["profile"]!="central":group="DLA_sensitivity"
            elif c["deadline_ms"]==35:group="ordinary_35"
            else:group="central_25"
            row=dict(tasks=dim,group=group,case=cid,deadline_ms=c["deadline_ms"],jobs=len(a["jobs"]),jobs_hash=a["jobs_hash"])
            for label,r in zip(("old","new"),(a,b)):
                m=r["methods"]["Proposed"];key=m["winner"];v=r["certificates"].get(key,{})
                row.update({label+"_safe":key is not None,label+"_J":v.get("J"),label+"_upper_C":v.get("upper"),
                    label+"_min_slack_ms":v.get("slack_ms"),label+"_winner":key,label+"_certificates":len(m["events"])})
            both=row["old_safe"] and row["new_safe"]
            row.update(same_plan=(row["old_winner"]==row["new_winner"]) if both else None,
                       saving_pct=100*(row["old_J"]-row["new_J"])/row["old_J"] if both else None,
                       diagnosis=b.get("deadline_diagnosis",{}).get("status"))
            rows.append(row);groups.setdefault((dim,group),[]).append(row)
    agg=[]
    for (dim,group),v in groups.items():
        paired=[r for r in v if r["saving_pct"] is not None]
        agg.append(dict(tasks=dim,group=group,total=len(v),old_safe=sum(r["old_safe"] for r in v),
            new_safe=sum(r["new_safe"] for r in v),paired=len(paired),
            mean_old_J=mean(r["old_J"] for r in paired) if paired else None,
            mean_new_J=mean(r["new_J"] for r in paired) if paired else None,
            mean_saving_pct=mean(r["saving_pct"] for r in paired) if paired else None,
            same_safe_plan=sum(r["same_plan"] for r in paired)))
    write("flows.csv",rows);write("summary.csv",agg)
if __name__=="__main__":main()
