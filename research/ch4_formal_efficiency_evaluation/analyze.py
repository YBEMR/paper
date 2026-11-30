"""Rebuild the comparisons from delivered safety certificates and verify the slim archive."""
from collections import Counter, defaultdict
from hashlib import file_digest, sha256
from pathlib import Path
from statistics import mean, median
import json
import sys
import tarfile

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/"ch3_formal_energy_evaluation"))
import formal_data as data
OUT=HERE/"results"
data.TABLES=OUT/"tables"
ARMS=("Ch4","Ch3-20","Ch3-60","Zhou-P1","Li-P1","GA","C2","ZQ","LQ")
REG={o["id"]:o for o in data.CASES}
DELTAS=(0,1,2,3,5)
SHORT=tuple(a for a in ARMS if a!="Ch3-60")


def key(r):
    return r["case"],r["arm"],int(r["rep"])


def val(rows, field, fn=median):
    a=[float(r[field]) for r in rows if r and r.get(field) not in (None,"")]
    return fn(a) if a else None


def index(rows):
    out=defaultdict(list)
    for row in rows:
        out[key(row)].append(row)
    return out


def main():
    book=data.read_json(OUT/"storage_ledger.json")
    cells=data.read("cells")
    blocked=data.read("unstarted")
    observed={key(r):r for r in cells}
    expected={(c,a,r) for c in REG for a in ARMS for r in (1,2,3)}
    assert len(observed)==len(cells) and set(observed)|{key(r) for r in blocked}==expected
    assert len(cells)+len(blocked)==324
    steps=index(data.read("steps"))
    cert=index(data.read("certificates"))
    snapshots=index(data.read("snapshots"))
    stages=data.read("stage_ledger")
    assert len(stages)==len(cells) and {key(r) for r in stages}==set(observed)
    for r in stages:
        assert abs(sum(float(r[k]) for k in ("init","construct_score","certify_write","early_refine","tail_refine","baseline","other"))-float(r["wall_s"]))<1e-7
    archives={}
    for w in book["waves"]:
        for n,d in w["archive_sha256"].items():
            with (OUT/n).open("rb") as p:assert file_digest(p,"sha256").hexdigest()==d
        for c in w["cases"]:
            with tarfile.open(OUT/"evidence"/(c+".tar.gz"),"r:gz") as t:
                archives[c]=json.load(t.extractfile("index.json"))
    for k,r in observed.items():
        cap=60 if k[1]=="Ch3-60" else 20
        actual=min(float(r["wall"]),cap)
        split=cap-(5 if cap==60 else 3)
        receipt=data.read_json(OUT/"audit"/k[0]/f"r{k[2]}-{k[1]}.json")
        certs=cert[k]
        assert float(r["charged"])==actual and int(r["bound"])==cap
        early=receipt["pause"]
        map_starts=sum(e["event"]=="map_start" for e in receipt["refine"])
        assert map_starts + bool(early)<=4
        if early:
            assert k[1]=="Ch4" and early[0]["search_delivery_s"]<=14 and early[0]["until"]<=17+1e-8
            if early[-1]["event"]=="resume":
                assert early[0]["pid"]==early[-1]["pid"]
        search_end=split if k[1] in {"Ch4","Ch3-20","Ch3-60"} and any(
            e["stream"]=="search" and e["status"]=="SAFE" and e["t"] and float(e["t"])<min(actual,split)
            for e in certs) else actual
        ladder=[]
        for e in certs:
            cap_for=min(actual,early[0]["until"]) if e["stream"]=="early" and early else (
                search_end if e["stream"]=="search" else actual if e["stream"]=="refine" else 0)
            assert (e["eligible"]=="1")==bool(e["t"] and float(e["t"])<=cap_for)
            if e["eligible"]=="1" and e["status"]=="SAFE":
                assert float(e["peak_C"])<=80 and float(e["slack_ms"])>=0
                if not ladder or float(e["hi"])<float(ladder[-1]["lo"]):
                    ladder.append(e)
                    assert "plans/"+e["plan"]+".json" in archives[k[0]]
                    assert "certificates/"+e["certificate_sha256"]+".json" in archives[k[0]]
        assert ladder==steps[k]
        assert r["plan"]==(ladder[-1]["plan"] if ladder else "")
        assert len(snapshots[k])==(6 if cap==60 else 4)
        for s in snapshots[k]:
            assert s["plan"]==next((e["plan"] for e in reversed(ladder) if float(e["t"])<=float(s["seconds"])),"")
    flows=[]
    def at(c,a,i,cut=60):
        return next((e for e in reversed(steps[c,a,i]) if float(e["t"])<=cut),None)
    def outcomes(c,a,cut=60):
        return [p for i in (1,2,3) if (p:=at(c,a,i,cut))]
    groups={}
    for c in REG:
        for a in (*ARMS,"Ch3-60@20"):
            seq=outcomes(c,"Ch3-60" if a=="Ch3-60@20" else a,20 if a=="Ch3-60@20" else 60)
            groups[c,a]=dict(case=c,arm=a,safe=len(seq),reliable=int(len(seq)>=2),J=val(seq,"J"),lo=val(seq,"lo"),hi=val(seq,"hi"),
                worst_peak_C=val(seq,"peak_C",max),min_slack_ms=val(seq,"slack_ms",min),
                requests=REG[c]["requests"],windows=REG[c]["windows"],load=REG[c]["group"])
            flows.append(groups[c,a])
    references={c:groups[c,"Ch3-60"]["hi"] for c in REG}
    targets=[]; hit={}; methods=[]; comparisons=[]; paired=[]; paired_targets=[]
    for c in REG:
        for a in ARMS:
            for i in (1,2,3):
                for d in DELTAS:
                    ref=references[c]
                    threshold=ref*(1+d/100) if ref is not None else None
                    first=next((r for r in steps[c,a,i] if threshold is not None and float(r["hi"])<=threshold),None)
                    t=float(first["t"]) if first else None
                    hit[c,a,i,d]=t
                    targets.append(dict(case=c,arm=a,rep=i,tolerance_pct=d,reference=ref,target=threshold,first_s=t,
                        stage=first["stage"] if first else None,reference_n=groups[c,"Ch3-60"]["safe"]))
    for a in ARMS:
        f=[groups[c,a] for c in REG]
        rec=[r for r in cells if r["arm"]==a]
        methods.append(dict(arm=a,registered=36,started=len(rec),safe=sum(r["safe"] for r in f),
            reliable=sum(r["reliable"] for r in f),first_median_s=val(rec,"first_s"),
            hit_1=sum(hit[c,a,i,1] is not None for c in REG for i in (1,2,3))))
        if a=="Ch4":continue
        for c in REG:
            l,h=groups[c,"Ch4"],groups[c,a]
            common=l["reliable"] and h["reliable"]
            outcome=("win" if l["hi"]<h["lo"] else "loss" if l["lo"]>h["hi"] else "tie") if common else (
                "Ch4_only" if l["reliable"] else "other_only" if h["reliable"] else "neither")
            paired.append(dict(case=c,other=a,common=int(common),outcome=outcome,
                gap_pct=100*(l["J"]/h["J"]-1) if common else None))
            for i in (1,2,3):
                for d in DELTAS:
                    u,v=hit[c,"Ch4",i,d],hit[c,a,i,d]
                    both=u is not None and v is not None
                    paired_targets.append(dict(case=c,other=a,rep=i,tolerance_pct=d,Ch4_s=u,other_s=v,
                        saved_s=v-u if both else None,speedup=v/u if both else None,
                        outcome="no_reference" if references[c] is None else ("both" if both else "Ch4_only" if u is not None else "other_only" if v is not None else "neither")))
        current=[r for r in paired if r["other"]==a]
        status=Counter(r["outcome"] for r in current)
        comparisons.append(dict(other=a,common=sum(r["common"] for r in current),mean_gap_pct=val(current,"gap_pct",mean),
            worst_gap_pct=val(current,"gap_pct",max),**dict(status)))
    matched=[]
    for a in ARMS[1:]:
        for d in DELTAS:
            rows=[r for r in paired_targets if r["other"]==a and r["tolerance_pct"]==d]
            counts=Counter(r["outcome"] for r in rows)
            matched.append(dict(other=a,tol=d,registered=len(rows),**{k:counts[k] for k in ("both","Ch4_only","other_only","neither","no_reference")},
                                median_saved_s=val(rows,"saved_s"),median_speedup=val(rows,"speedup")))
    strata=[]
    for field in ("windows","load"):
        for level in sorted({o[field] if field=="windows" else o["group"] for o in REG.values()}):
            for a in (*ARMS,"Ch3-60@20"):
                rows=[r for r in flows if r[field]==level and r["arm"]==a]
                cases={r["case"] for r in rows}
                name="Ch3-60" if a=="Ch3-60@20" else a
                cap=20 if a=="Ch3-60@20" else 60
                trials=[r for r in cells if r["case"] in cases and r["arm"]==name]
                firsts=[float(r["first_s"]) for r in trials if r["first_s"] and float(r["first_s"])<=cap]
                phase=[] if a=="Ch3-60@20" else [r for r in stages if r["case"] in cases and r["arm"]==name]
                target_n=sum(t is not None and t<=cap for (c,m,i,d),t in hit.items() if d==1 and c in cases and m==name)
                strata.append(dict(grouping=field,level=level,arm=a,flows=len(rows),registered=3*len(rows),
                                   safe=sum(r["safe"] for r in rows),reliable=sum(r["reliable"] for r in rows),
                                   first_median_s=median(firsts) if firsts else None,target_1pct_hits=target_n,
                                   **{k+"_mean_s":val(phase,k,mean) for k in
                                      ("init","construct_score","certify_write","early_refine","tail_refine","baseline","other")}))
    for name,rows in (("methods",methods),("flow_results",flows),("energy_pairs",paired),
        ("energy_comparisons",comparisons),("target_deliveries",targets),("target_pairs",paired_targets),
        ("target_summary",matched),("strata",strata)):
        data.table(name,rows)
    data.dump(OUT/"verification.json",dict(passed=True,registered=324,observations=len(cells),blocked=len(blocked),
        certificates=sum(map(len,cert.values())),safe_improvements=sum(map(len,steps.values())),
        time_snapshots=sum(map(len,snapshots.values())),retained_archives=len(archives),reference_flows=sum(v is not None for v in references.values())))
    print("verified",len(cells),"observations",len(blocked),"blocked",flush=True)


if __name__=="__main__":
    main()
