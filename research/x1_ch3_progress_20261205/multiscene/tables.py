"""Generate per-case, per-method, candidate, and continuous-boundary tables."""
import csv
import gzip
import json
import statistics as st
from pathlib import Path

HERE=Path(__file__).resolve().parent
CFG=json.loads((HERE/"design.json").read_text())


def save(name, rows):
    with (HERE/name).open("w",newline="",encoding="utf8") as out:
        w=csv.DictWriter(out,fieldnames=list(rows[0]),lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def main():
    flows,quality,traces,bounds=[],[],[],[]
    for n in CFG["lengths"]:
        for group in CFG["profiles"]:
            cid=f"{group}_{n}"
            path=HERE/"results"/(cid+".json.gz")
            r=json.loads(gzip.decompress(path.read_bytes()))
            certs=r["certificates"]
            methods=r["methods"]
            base=methods.get("Proposed",{})
            winner=base.get("winner")
            for arm in list(dict.fromkeys(CFG["arms"]+["Proposed-no-joint"]+
                        (["Quality40","Quality40-seed"] if group in CFG["quality_probe"]["profiles"] else []))):
                m=methods.get(arm,{})
                key=m.get("winner")
                c=certs.get(key,{})
                safe=bool(key)
                flows.append(dict(case=cid,profile=group,scenes=n,classes=len(r["case"]["counts"][0]),arm=arm,
                     entry_safe=r["history"]["safe"],requests=r["requests"],jobs_hash=r["jobs_hash"],
                     winner=key,safe=safe,J=c.get("J"),J_per_request=c["J"]/r["requests"] if safe else None,
                     lower_J=r.get("lower_J"),gap_to_lower_pct=100*(c["J"]/r["lower_J"]-1) if safe else None,
                     proposed_saving_pct=100*(c["J"]-certs[winner]["J"])/c["J"] if safe and winner else None,
                     same_as_proposed=key==winner if safe and winner else None,peak_C=c.get("peak"),
                     upper_C=c.get("upper"),slack_ms=c.get("slack_ms"),cross=c.get("cross"),
                     switches=c.get("switches"),certificates=m.get("certs",0),
                     attempts=m.get("attempts",0),timing_failures=m.get("timing_failures",0),timeout=m.get("timeout",False)))
            for arm in ["Proposed","Reference-rank","Quality40"]:
                if arm not in methods:continue
                m=methods[arm]
                seeds=[e["id"] for e in m["events"] if e["stage"]=="construct"]
                safe=[k for k in seeds if certs[k]["safe"]]
                vals=[certs[k]["J"] for k in safe]
                win=m["winner"]
                quality.append(dict(case=cid,scenes=n,profile=group,arm=arm,product=m.get("recipe_product"),
                     seeds=len(seeds),safe_seeds=len(safe),distinct_mappings=len({certs[k]["mapping"] for k in seeds}),
                     nominated=len(m.get("seeds_for_joint",[])),median_safe_J=st.median(vals) if vals else None,
                     best_seed_J=min(vals,default=None),final_J=certs[win]["J"] if win else None,
                     refinement_pct=100*(min(vals)-certs[win]["J"])/min(vals) if vals and win else None))
            for row in r.get("boundaries",[]):
                bounds.append(dict(case=cid,scenes=n,profile=group,**row))
            for t,g,d,ttp,sink in r.get("trace",[]):
                traces.append(dict(case=cid,time_s=t/10000,GPU_C=g,DLA_C=d,TTP_C=ttp,sink_C=sink))
    save("flows.csv",flows);save("quality.csv",quality);save("boundaries.csv",bounds);save("temperature.csv",traces)
    summary=[]
    for n in [*CFG["lengths"],"all"]:
        for arm in dict.fromkeys(r["arm"] for r in flows):
            group=[r for r in flows if (n=="all" or r["scenes"]==n) and r["arm"]==arm]
            if not group:continue
            safe=[r for r in group if r["safe"]]
            gain=[r["proposed_saving_pct"] for r in safe if r["proposed_saving_pct"] is not None]
            summary.append(dict(scenes=n,arm=arm,total=len(group),safe=len(safe),
                 paired=len(gain),mean_safe_J=st.mean(r["J"] for r in safe) if safe else None,
                 mean_proposed_saving_pct=st.mean(gain) if gain else None,
                 wins=sum(g>.0001 for g in gain),ties=sum(abs(g)<=.0001 for g in gain),
                 losses=sum(g<-.0001 for g in gain),identical=sum(r["same_as_proposed"] is True for r in group)))
    save("summary.csv",summary)


if __name__=="__main__":
    main()
