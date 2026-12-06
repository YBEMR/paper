"""Generate paired per-condition summaries from saved certificates."""
import csv
import gzip
import json
from pathlib import Path
from statistics import mean

HERE=Path(__file__).resolve().parent
CFG=json.loads((HERE/"design.json").read_text())
def read(key):return json.loads(gzip.decompress((HERE/"results"/(key+".json.gz")).read_bytes()))
def write(name,rows):
    with (HERE/name).open("w",newline="",encoding="utf8") as f:
        writer=csv.DictWriter(f,fieldnames=list(rows[0]));writer.writeheader();writer.writerows(rows)
def gain(a,b):return 100*(a-b)/a
def main():
    flows=[];table=[]
    for c in CFG["cases"]:
        r=read(c["id"]);cert=r["certificates"]
        winner=r["methods"]["Proposed"]["winner"]
        for arm in CFG["methods"]:
            v=r["methods"][arm];w=cert.get(v["winner"],{})
            flows.append(dict(case=c["id"],profile=c["profile"],counts=json.dumps(c["counts"]),requests=len(r["jobs"]),
                deadline_ms=c["deadline_ms"],entry_C=r["history"]["entry_peak"],method=arm,safe=bool(w),
                J=w.get("J"),saving_pct=gain(w["J"],cert[winner]["J"]) if w and winner else None,
                upper_C=w.get("upper"),min_slack_ms=w.get("slack_ms"),switches=w.get("switches"),
                crosses_scene=w.get("cross"),certificates=v["certs"],timing_failures=v["timing_failures"],winner=v["winner"]))
    for profile in CFG["dla_activity_multiplier"]:
        for arm in CFG["methods"]:
            z=[r for r in flows if r["profile"]==profile and r["method"]==arm]
            valid=[v for v in z if v["saving_pct"] is not None];gs=[v["saving_pct"] for v in valid]
            table.append(dict(profile=profile,method=arm,registered=len(z),delivered=sum(v["safe"] for v in z),paired=len(gs),
                mean_J=mean(v["J"] for v in valid),mean_saving_pct=mean(gs),min_pct=min(gs),max_pct=max(gs),
                wins=sum(g>1e-4 for g in gs),ties=sum(abs(g)<=1e-4 for g in gs),losses=sum(g < -1e-4 for g in gs)))
    write("flows.csv",flows);write("summary.csv",table)
    tight=[]
    bounds={r["case"]:float(r["tight_lower_J"]) for r in csv.DictReader((HERE.parent/"formal_energy"/"bounds.csv").open())}
    for cid in CFG["tight_cases"]:
        r=read("tight_"+cid)
        energies={}
        for phase,records in [("class_quota",r["entries"]),("beam",read("beam_"+cid)["trials"]),("splice",read("splice_"+cid)["trials"])]:
            for stage in ("raw","joint"):
                energies[phase+"_"+stage+"_J"]=min((q[stage]["J"] for q in records if stage in q and q[stage]["safe"]),default=None)
        old=r["source_J"];strong=r["strong_J"];best=min(v for v in [old,strong,*energies.values()] if v is not None)
        lb=bounds.get(cid)
        tight.append(dict(case=cid,formal_J=old,CAuWS_joint_J=strong,**energies,best_safe_J=best,
                          saving_vs_formal_pct=gain(old,best),saving_vs_CA_joint_pct=gain(strong,best),
                          tight_LB_J=lb,gap_pct=100*(best/lb-1) if lb else None))
    write("tight_summary.csv",tight)
if __name__=="__main__":main()
