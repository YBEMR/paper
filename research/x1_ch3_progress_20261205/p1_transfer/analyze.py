"""Paired outcomes, search evidence, and the predefined discovery/confirmation decision."""
import csv
import gzip
import json
import statistics as st
from pathlib import Path
HERE=Path(__file__).resolve().parent
CFG=json.loads((HERE/"design.json").read_text())

def read(path):
    return json.loads(gzip.decompress(path.read_bytes()))

def save(name,rows):
    with (HERE/name).open("w",encoding="utf8",newline="") as out:
        writer=csv.DictWriter(out,fieldnames=list(rows[0]),lineterminator="\n")
        writer.writeheader();writer.writerows(rows)

def main():
    rows=[]; groups={}; signatures={}; traces=[]; quality=[]
    for cid in dict.fromkeys(CFG["primary"]+CFG["validation"]+CFG["targeted_followup"]["cases"]):
        directory=HERE/"runs"/cid
        if not directory.is_dir():continue
        current=read(directory/"X1.json.gz")
        cj=current["certificate"]["J"]
        files=list(sorted(directory.glob("*.json.gz")))+list(sorted((HERE/"x1_runs"/cid).glob("*.json.gz")))
        for f in files:
            if f.name=="X1.json.gz":continue
            r=read(f); cs=r["certificates"]; best=r["winner"]
            family="X1" if "x1_runs" in f.parts else "P1"
            arm=f.name.removesuffix(".json.gz"); seed_ids=r["seeds"]; safe=[cs[k]["J"] for k in seed_ids if cs[k]["safe"]]
            v=cs.get(best,{})
            attempts=r.get("attempts",[])
            rr=dict(case=cid,set="discovery" if cid in CFG["primary"] else "holdout",family=family,arm=arm,
                    jobs_hash=r["jobs_hash"],current_plan=current["current"],current_J=cj,current_peak_C=current["certificate"]["peak"],
                    winner=best,J=v.get("J"),peak_C=v.get("peak"),upper_C=v.get("upper"),slack_ms=v.get("slack",v.get("slack_ms")),
                    saving_vs_X1_pct=100*(cj-v["J"])/cj if best else None,
                    seed_best_J=min(safe) if safe else None,seed_median_J=st.median(safe) if safe else None,
                    seed_count=len(seed_ids),safe_seeds=len(safe),distinct_maps=len({cs[k]["mapping"] for k in seed_ids}),
                    hottest_seed_C=max((cs[k]["peak"] for k in seed_ids),default=None),
                    dp_attempts=len(attempts) if family=="P1" else None,reserve_retries=sum(a["reserve"]>0 for a in attempts) if family=="P1" else None,
                    hot_eligible=r.get("hot_eligible"),hot_nominated=sum(not cs[a["seed"]]["safe"] for a in attempts) if family=="P1" else None,
                    hot_recovered=sum(not cs[a["seed"]]["safe"] and a["result"] and cs[a["result"]]["safe"] or 0 for a in attempts) if family=="P1" else None,
                    certificates=len(cs),timeout=r.get("timeout",False),first_pass_valid=sum(v for _,v in r["stages"][0]["windows"]) if r.get("stages") else None,
                    first_pass_tried=sum(a for a,_ in r["stages"][0]["windows"]) if r.get("stages") else None)
            assert rr["jobs_hash"]==current["jobs_hash"] and rr["certificates"]<=24
            rows.append(rr)
            groups.setdefault((rr["set"],family,arm),[]).append(rr)
            signatures[cid,family,arm]=rr
        for label,pts in [("X1",current["trace"]),("P1",read(directory/"Full.json.gz")["trace"] if (directory/"Full.json.gz").exists() and read(directory/"Full.json.gz").get("trace") else [])]:
            for pt in pts:traces.append(dict(case=cid,method=label,t_s=pt[0]/10000,GPU_C=pt[1],DLA_C=pt[2],spread_C=pt[3],TTP_C=pt[4],sink_C=pt[5]))
        if cid in CFG["primary"]:
            from run import archive
            base=archive(cid)
            frozen=base["methods"]["Proposed"]
            transferred=read(directory/"Full.json.gz")
            for name,seeds,cs,winner in [
                ("X1",[e["id"] for e in frozen["events"] if e["stage"]=="construct"],base["certificates"],frozen["winner"]),
                ("P1",transferred["seeds"],transferred["certificates"],transferred["winner"])]:
                safe=[cs[k]["J"] for k in seeds if cs[k]["safe"]]
                quality.append(dict(case=cid,method=name,seed_count=len(seeds),safe=len(safe),
                    mappings=len({cs[k]["mapping"] for k in seeds}),median_safe_J=st.median(safe),
                    best_safe_J=min(safe),refined_J=cs[winner]["J"],
                    refinement_saving_pct=100*(min(safe)-cs[winner]["J"])/min(safe),
                    hottest_seed_C=max(cs[k]["peak"] for k in seeds)))
    summary=[];qualified=[]
    for (split,family,arm),v in groups.items():
        benefits=[r["saving_vs_X1_pct"] for r in v if r["J"] is not None]
        controls=[(r,signatures.get((r["case"],"P1","Full"))) for r in v]
        p1=[100*(b["J"]-a["J"])/b["J"] for a,b in controls if a["J"] and b and b["J"]]
        summary.append(dict(dataset=split,family=family,arm=arm,total=len(v),safe=len(benefits),paired_mean_J=st.mean(r["J"] for r in v if r["J"]) if benefits else None,
                            mean_saving_vs_X1_pct=st.mean(benefits) if benefits else None,above_point1=sum(b>=.1 for b in benefits),
                            wins=sum(b>.0001 for b in benefits),ties=sum(abs(b)<=.0001 for b in benefits),losses=sum(b<-.0001 for b in benefits),
                            paired_vs_P1=len(p1),mean_saving_vs_P1_pct=st.mean(p1) if p1 else None))
        if (split=="discovery" and arm!="SharedDP" and len(benefits)==len(CFG["primary"]) and
            st.mean(benefits)>=.1 and sum(b>=.1 for b in benefits)>=2):
            qualified.append([family,arm])
    save("flows.csv",rows);save("summary.csv",summary)
    save("temperature_traces.csv",traces);save("candidate_quality.csv",quality)
    followup={r["case"]:r["saving_vs_X1_pct"] for r in rows if r["set"]=="holdout" and r["arm"]=="Q11"}
    (HERE/"decision.json").write_text(json.dumps(dict(discovery_candidates=qualified,validation_cases=CFG["validation"],
          gate=CFG["gate"],targeted_Q11_saving_pct=followup,targeted_mean_pct=st.mean(followup.values()),
          decision="retain_frozen_X1" if not qualified else "evaluate_qualified_candidates"),indent=2)+"\n",encoding="utf8")
if __name__=="__main__":main()
