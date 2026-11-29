"""Score only independent inputs, with separate unit, flow and matched-target denominators."""
import csv,gzip,json
from collections import Counter
from pathlib import Path
from statistics import mean,median
HERE=Path(__file__).resolve().parent
OUT=HERE/"results"
ARMS="ABCR"
PAIRS=(("A","B"),("B","C"),("A","C"),("R","C"))
def load(name):
    with (OUT/(name+".csv")).open(encoding="utf8",newline="") as f:return list(csv.DictReader(f))
def save(name,rows):
    fields=list(dict.fromkeys(k for r in rows for k in r))
    with (OUT/(name+".csv")).open("w",encoding="utf8",newline="") as f:
        w=csv.DictWriter(f,fields,lineterminator="\n");w.writeheader();w.writerows(rows)
def events(path):
    return [json.loads(b) for b in gzip.decompress(path.read_bytes()).splitlines() if b.endswith(b"}")] if path.exists() else []
def value(r,k):return float(r[k]) if r.get(k) not in (None,"") else None
def med(arr):
    seq=[v for v in arr if v is not None]
    return median(seq) if seq else None
def run():
    inputs=json.loads((HERE/"registration/cases.json").read_bytes())["cases"]
    cert=load("certificates");cells=load("cells");slots=load("mapping_slots")
    by={(r["case"],r["arm"],int(r["rep"])):r for r in cells}
    points={};flow=[];target=[];pairs=[];stages=[];summaries=[];goal_summary=[]
    for o in inputs:
        code=o["id"]
        js={};ref_hi=[float(c["hi"]) for c in cells if c["case"]==code and c["arm"]=="R" and c["safe"]=="1"]
        ref=median(ref_hi) if len(ref_hi)>=2 else None
        for arm in ARMS:
            for rep in (1,2,3):
                k=(code,arm,rep);row=by.get(k,{})
                raw=[r for r in cert if (r["case"],r["arm"],int(r["rep"]))==k]
                safe=[r for r in raw if r["status"]=="SAFE"]
                cap=60 if arm=="R" else 20
                root=OUT/"logs"/code/f"r{rep}-{arm}-{cap}"
                sc,ps,ed,rf,layers=[events(root/(n+".jsonl.gz")) for n in ("search","pause","early","refine","layers")]
                received=[e for e in sc if e["event"]=="certificate" and e["t"]<=cap]
                raw_safe=next((e for e in received if e["point"]["status"]=="SAFE"),{})
                best=None
                for e in safe:
                    if best is None or float(e["hi"])<float(best["lo"]):best=e
                assert (row.get("plan") or None)==(best["plan"] if best else None)
                assert not safe or float(safe[0]["t"])==float(row["first"])
                assert all(float(e["peak_C"])<=80 and float(e["slack_ms"])>=0 for e in safe)
                cur=dict(case=code,arm=arm,rep=rep,cap=cap,recorded=int(bool(row)),safe=int(bool(safe)),first=value(row,"first"),
                         J=value(row,"J"),lo=value(row,"lo"),hi=value(row,"hi"),final=best["stage"] if best else None,plan=best["plan"] if best else None,
                         final_mapping=best["mapping"] if best else None,peak_C=value(best,"peak_C") if best else None,slack_ms=value(best,"slack_ms") if best else None)
                if best:cause="safe"
                elif not row:cause="unstarted"
                elif row["stop"] in ("fault","cpu_guard"):cause=row["stop"]
                elif sc and sc[-1]["event"]=="begin" and sc[-1].get("task")=="search_cert":cause="certificate_cutoff"
                elif received:cause="no_SAFE_among_delivered"
                elif any(e.get("task")=="construct" and e["event"]=="end" and e.get("terminals")==0 for e in sc):cause="no_terminal_returned"
                else:cause="construction_incomplete"
                cur["outcome"]=cause
                nominated=[s for s in slots if (s["case"],s["arm"],int(s["rep"]))==k]
                hot=[s for s in nominated if s["status"]=="HOT"]
                selection=next((e for e in rf if e.get("task")=="selection" and e["event"]=="end"),{})
                orig=selection.get("original_seeds",selection.get("seeds",[]))
                rawhot={r["plan"] for r in raw if r["stream"]=="search" and r["status"]=="HOT"}
                assert set(orig)&rawhot=={s["seed"] for s in hot}
                assert len(nominated)==len({s["mapping"] for s in nominated})<=4
                status="fixed"
                if arm=="C":
                    if not ps: status="no_safe" if not safe else "late_first_safe" if float(row["first"])>14 else "eligible_no_start"
                    elif any(e["event"]=="stage_end" and e["t"]<=ps[0]["until"] for e in ed):status="complete"
                    else:status="deadline" if len(ps)==1 or ps[-1].get("rc") in (-14,-9,90) else "incomplete"
                if ps and len(ps)==2:
                    assert ps[0]["pid"]==ps[1]["pid"] and ps[0]["seen"]==ps[1]["seen"] and ps[0]["rank"]==ps[1]["rank"]
                    assert abs(ps[1]["search_deadline"]-17)<1e-8
                probes=[r for r in raw if r["stream"]=="early"]
                stages.append(dict(**cur,process_stop=row.get("stop","unstarted"),search_certs=row.get("search_certs"),generated=row.get("generated"),
                    first_terminal_s=next((e["t"] for e in sc if e["event"]=="end" and e.get("task")=="construct" and e.get("terminals",0)>0),None),
                    returned_certs=len(raw),safe_certs=len(safe),hot_search=sum(e["point"]["status"]=="HOT" for e in received),
                    max_safe_peak_C=max((float(r["peak_C"]) for r in safe),default=None),min_safe_slack_ms=min((float(r["slack_ms"]) for r in safe),default=None),
                    early_status=status,early_start=ps[0]["start_s"] if ps else None,early_cut=ps[0]["until"] if ps else None,
                    early_delivery=probes[0]["t"] if probes else None,resume=ps[-1]["t"] if len(ps)==2 else None,occupied_s=value(row,"early_occupied_s"),
                    early_gain_J=value(row,"early_improvement_J"),early_winner=int(bool(best) and best["stage"]=="early/direct"),post_resume_certs=row.get("search_after_resume"),
                    tail_nominated=sum(s["slot"]!="early" for s in nominated),tail_completed=int(row.get("tail_finished",0)),hot_eligible=int(bool(selection.get("eligible"))),
                    hot_retained=len(hot),hot_recovered=sum(any(r["stage"]=="map"+s["slot"][4:]+"/direct" and r["status"]=="SAFE" for r in raw) for s in hot)))
                for tag,mul in (("strict",1),("tol",1.01)):
                    threshold=ref*mul if ref is not None else None
                    hit=next((r for r in safe if threshold is not None and float(r["hi"])<=threshold),{})
                    cur[tag]=value(hit,"t");cur[tag+"_stage"]=hit.get("stage")
                    target.append(dict(case=code,arm=arm,rep=rep,target=tag,upper_target_J=threshold,reliable_reference=int(ref is not None),hit=int(bool(hit)),
                        first_hit_s=cur[tag],stage=hit.get("stage"),plan=hit.get("plan"),upper_at_hit=hit.get("hi"),
                        outcome="hit" if hit else "no_reference" if ref is None else cause if not safe else "above_target"))
                points[k]=cur
            group=[points[code,arm,r] for r in (1,2,3)]
            js[arm]=med(r["J"] for r in group)
        for arm in ARMS:
            group=[points[code,arm,r] for r in (1,2,3)]
            good=sum(r["safe"] for r in group)
            flow.append(dict(case=code,word=o["word"],windows=o["windows"],load=o["group"],requests=o["requests"],over_1280=int(o["over_1280"]),arm=arm,
                safe=good,reliable=int(good>=2),median_first_s=med(r["first"] for r in group),median_J=js[arm],ref_upper=ref,
                ref_gap_pct=100*(js[arm]/js["R"]-1) if js[arm] is not None and ref is not None else None,
                strict=sum(r["strict"] is not None for r in group),tol=sum(r["tol"] is not None for r in group)))
        for base,test in PAIRS:
            for rep in (1,2,3):
                a,b=points[code,base,rep],points[code,test,rep]
                ok=a["safe"] and b["safe"];w="unpaired" if not ok else "test" if b["hi"]<a["lo"] else "base" if a["hi"]<b["lo"] else "tie"
                p=dict(case=code,base=base,test=test,rep=rep,base_J=a["J"],test_J=b["J"],interval_winner=w,test_minus_base_pct=100*(b["J"]/a["J"]-1) if ok else None,
                    base_first=a["first"],test_first=b["first"],first_saved_s=a["first"]-b["first"] if ok else None,
                    first_saved_pct=100*(1-b["first"]/a["first"]) if ok else None,first_ratio=a["first"]/b["first"] if ok else None)
                for tag in ("strict","tol"):
                    x,y=a[tag],b[tag]
                    cat="no_reference" if ref is None else "both" if x is not None and y is not None else "base_only" if x is not None else "test_only" if y is not None else "neither"
                    p.update({tag+"_base_s":x,tag+"_test_s":y,tag+"_group":cat,tag+"_saved_s":x-y if cat=="both" else None,
                        tag+"_saved_pct":100*(1-y/x) if cat=="both" else None,tag+"_ratio":x/y if cat=="both" else None})
                pairs.append(p)
    indexed={(r["case"],r["arm"]):r for r in flow}
    for base,test in PAIRS:
        sub=[p for p in pairs if (p["base"],p["test"])==(base,test)]
        diffs={o["id"]:100*(indexed[o["id"],test]["median_J"]/indexed[o["id"],base]["median_J"]-1) for o in inputs if all(indexed[o["id"],a]["reliable"] for a in (base,test))}
        c=Counter(p["interval_winner"] for p in sub)
        summaries.append(dict(base=base,test=test,units=len(sub),common_reliable=len(diffs),avg_pct=mean(diffs.values()) if diffs else None,
            max_degradation_case=max(diffs,key=diffs.get) if diffs else None,max_pct=max(diffs.values(),default=None),wins=c["test"],ties=c["tie"],losses=c["base"],unpaired=c["unpaired"],
            first_faster=sum(p["first_saved_s"] is not None and p["first_saved_s"]>0 for p in sub),common_first=sum(p["first_saved_s"] is not None for p in sub),
            first_saved_s=med(p["first_saved_s"] for p in sub),first_saved_pct=med(p["first_saved_pct"] for p in sub),first_ratio=med(p["first_ratio"] for p in sub)))
        for tag in ("strict","tol"):
            k=Counter(p[tag+"_group"] for p in sub);v=[p for p in sub if p[tag+"_group"]=="both"]
            goal_summary.append(dict(base=base,test=test,target=tag,units=len(sub),both=k["both"],base_only=k["base_only"],test_only=k["test_only"],neither=k["neither"],
                no_reference=k["no_reference"],base_hits=k["both"]+k["base_only"],test_hits=k["both"]+k["test_only"],test_faster=sum(p[tag+"_saved_s"]>0 for p in v),
                median_saved_s=med(p[tag+"_saved_s"] for p in v),median_saved_pct=med(p[tag+"_saved_pct"] for p in v),median_time_ratio=med(p[tag+"_ratio"] for p in v)))
    for file,rows in (("flows",flow),("pairs",pairs),("targets",target),("mechanism",stages),("contrasts",summaries),("target_contrasts",goal_summary)):save(file,rows)
    assert len(stages)==144 and len(target)==288 and len(pairs)==144
if __name__=="__main__":run()
