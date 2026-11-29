"""Offline comparisons from released incumbent steps. Targets never enter the runner."""
from pathlib import Path
from statistics import mean,median
from collections import Counter
import csv,json
HERE=Path(__file__).resolve().parent
OUT=HERE/"results"
ARMS=("Ch4","Ch3-20","Ch3-60","Zhou-P1","Li-P1","GA","C2","ZQ","LQ")
REG=json.loads((HERE.parent/"ch4_independent_final/registration/cases.json").read_bytes())["cases"]
CASES=[o["id"] for o in REG]
def read(name):
    with (OUT/(name+".csv")).open(encoding="utf8",newline="") as f:return list(csv.DictReader(f))
def write(name,rows):
    fields=list(dict.fromkeys(k for r in rows for k in r))
    with (OUT/(name+".csv")).open("w",encoding="utf8",newline="") as f:
        w=csv.DictWriter(f,fields,lineterminator="\n");w.writeheader();w.writerows(rows)
def med(nums):return median(nums) if nums else None
def avg(nums):return mean(nums) if nums else None
def key(r):return r["case"],r["arm"],int(r["rep"])
def comparison(x,y):
    if not x or not y:return "Ch4_only" if x else ("other_only" if y else "neither")
    if float(x["hi"])<float(y["lo"]):return "win"
    if float(y["hi"])<float(x["lo"]):return "loss"
    return "overlap"
def main():
    cells={key(r):r for r in read("cells")}
    steps={}
    for r in read("steps"):steps.setdefault(key(r),[]).append(r)
    def points(c,a,i):return steps.get((c,a,i),[])
    def final(c,a,i,t=60):
        return next((r for r in reversed(points(c,a,i)) if float(r["t"])<=t),None)
    def values(c,a,field,t=60):
        return [float(r[field]) for i in (1,2,3) if (r:=final(c,a,i,t))]
    targets={}
    for c in CASES:
        vals=values(c,"Ch3-60","hi")
        targets[c]=med(vals) if len(vals)>=2 else None
    write("targets",[dict(case=c,reference_safe=len(values(c,"Ch3-60","hi")),strict=targets[c],tol01=targets[c]*1.01 if targets[c] else None) for c in CASES])
    byflow=[];allgoal=[];hits={};sums=[];pair=[];flowpair=[];comp=[];goalcomp=[]
    for c in CASES:
        for a in ARMS:
            vals=values(c,a,"J")
            r60=values(c,"Ch3-60","J")
            firsts=[float(points(c,a,i)[0]["t"]) for i in (1,2,3) if points(c,a,i)]
            byflow.append(dict(case=c,arm=a,n=3,safe=len(vals),reliable=int(len(vals)>=2),first_median_s=med(firsts),J=med(vals),lo=med(values(c,a,"lo")),hi=med(values(c,a,"hi")),peak_max_C=max(values(c,a,"peak_C"),default=None),slack_min_ms=min(values(c,a,"slack_ms"),default=None),gap_to_long_pct=100*(med(vals)/med(r60)-1) if len(vals)>=2 and len(r60)>=2 else None))
            for i in (1,2,3):
                for name,factor in (("strict",1),("tol01",1.01)):
                    target=targets[c]*factor if targets[c] else None
                    hit=next((r for r in points(c,a,i) if target and float(r["hi"])<=target),None)
                    h=float(hit["t"]) if hit else None
                    hits[c,a,i,name]=h
                    allgoal.append(dict(case=c,arm=a,rep=i,goal=name,target=target,t=h,stage=hit["stage"] if hit else None,plan=hit["plan"] if hit else None,outcome="reference unavailable" if not target else "hit" if hit else "not reached"))
    for a in ARMS:
        fs=[x for x in byflow if x["arm"]==a]
        safe=sum(r["safe"] for r in fs)
        first=[float(v[0]["t"]) for k,v in steps.items() if k[1]==a]
        gaps=[r["gap_to_long_pct"] for r in fs if r["gap_to_long_pct"] is not None]
        rr=[r for r in cells.values() if r["arm"]==a]
        sums.append(dict(arm=a,group="auxiliary" if a in ("ZQ","LQ") else "main",registered=36,started=len(rr),safe=safe,reliable=sum(r["reliable"] for r in fs),first_success_median_s=med(first),strict_hits=sum(v is not None for k,v in hits.items() if k[1]==a and k[3]=="strict"),tol01_hits=sum(v is not None for k,v in hits.items() if k[1]==a and k[3]=="tol01"),target_eligible=sum(bool(v) for v in targets.values())*3,common_long_flows=len(gaps),gap_to_long_pct=avg(gaps),wall_median_s=med([float(r["wall_s"]) for r in rr]),wall_sum_s=sum(float(r["wall_s"]) for r in rr)))
        if a=="Ch4":continue
        for c in CASES:
            x=values(c,"Ch4","J",20);y=values(c,a,"J",20)
            ix={k:med(values(c,"Ch4",k,20)) for k in ("lo","hi")} if x else None
            iy={k:med(values(c,a,k,20)) for k in ("lo","hi")} if y else None
            flowpair.append(dict(case=c,other=a,n_ch4=len(x),n_other=len(y),J_ch4=med(x),J_other=med(y),interval_result=comparison(ix,iy),saving_pct=100*(1-med(x)/med(y)) if len(x)>=2 and len(y)>=2 else None))
            for i in (1,2,3):
                v=final(c,"Ch4",i,20);w=final(c,a,i,20)
                out=dict(case=c,rep=i,other=a,J_ch4=float(v["J"]) if v else None,J_other=float(w["J"]) if w else None,energy20=comparison(v,w),J_saving_pct=100*(1-float(v["J"])/float(w["J"])) if v and w else None)
                for target in ("first","strict","tol01"):
                    if target=="first":
                        times=[float(points(c,b,i)[0]["t"]) if points(c,b,i) else None for b in ("Ch4",a)]
                    else:times=[hits[c,b,i,target] for b in ("Ch4",a)]
                    left,right=times
                    both=left is not None and right is not None
                    out.update({target+"_ch4_s":left,target+"_other_s":right,target+"_outcome":"no_reference" if target!="first" and not targets[c] else ("both" if both else "Ch4_only" if left is not None else "other_only" if right is not None else "neither"),target+"_saved_s":right-left if both else None,target+"_relative_pct":100*(1-left/right) if both else None,target+"_ratio":right/left if both else None})
                pair.append(out)
        block=[r for r in pair if r["other"]==a];counts=Counter(r["energy20"] for r in block)
        reliable=[r for r in flowpair if r["other"]==a and r["saving_pct"] is not None]
        worst=min(reliable,key=lambda r:r["saving_pct"]) if reliable else {}
        common={r["case"] for r in reliable}
        relcounts=Counter(r["energy20"] for r in block if r["case"] in common)
        comp.append(dict(other=a,common_reliable=len(reliable),mean_saving_pct=avg([r["saving_pct"] for r in reliable]),worst_case=worst.get("case"),worst_saving_pct=worst.get("saving_pct"),**{k:counts[k] for k in ("win","overlap","loss","Ch4_only","other_only","neither")},**{"reliable_"+k:relcounts[k] for k in ("win","overlap","loss","Ch4_only","other_only","neither")}))
        for g in ("first","strict","tol01"):
            counts=Counter(r[g+"_outcome"] for r in block)
            goalcomp.append(dict(other=a,goal=g,n=len(block),**{k:counts[k] for k in ("both","Ch4_only","other_only","neither","no_reference")},**{k:med([r[g+"_"+k] for r in block if r[g+"_"+k] is not None]) for k in ("saved_s","relative_pct","ratio")}))
    for name,rows in (("flow_results",byflow),("target_deliveries",allgoal),("methods",sums),("paired",pair),("flow_paired_20s",flowpair),("equal_budget",comp),("matched_targets",goalcomp)):write(name,rows)
    profiles=[]
    for o in REG:
        for a in ARMS:
            seq=o["word"];row=next(r for r in byflow if r["case"]==o["id"] and r["arm"]==a)
            profiles.append(dict(**row,word=seq,requests=o["requests"],load=o["group"],windows=o["windows"],switches=sum(x!=y for x,y in zip(seq,seq[1:])),max_heavy_run=max(map(len,seq.split("L"))),tol01=sum(hits[o["id"],a,i,"tol01"] is not None for i in (1,2,3))))
    write("input_profiles",profiles)
    grouped=[]
    for field in ("windows","load","max_heavy_run"):
        levels=sorted({r[field] for r in profiles})
        for level in levels:
            for arm in ARMS:
                rows=[r for r in profiles if r[field]==level and r["arm"]==arm]
                gaps=[r["gap_to_long_pct"] for r in rows if r["gap_to_long_pct"] is not None]
                grouped.append(dict(grouping=field,level=level,arm=arm,flows=len(rows),registered=3*len(rows),
                    safe=sum(r["safe"] for r in rows),reliable=sum(r["reliable"] for r in rows),
                    tol01=sum(r["tol01"] for r in rows),long_common=len(gaps),mean_gap_pct=avg(gaps)))
    write("strata",grouped)
    assert len(byflow)==108 and len(allgoal)==648 and len(pair)==288
if __name__=="__main__":main()

