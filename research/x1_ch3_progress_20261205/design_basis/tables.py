"""Assemble auditable one-factor results and immutable-source comparisons."""
import csv
import gzip
import json

from runner import HERE, PROJECT, OUT, MATRIX, HOLDOUT, MIXED_HEAT, MIXED_REGRESSION, study


def write(name, rows):
    assert rows
    with (HERE/name).open("w",encoding="utf8",newline="") as f:
        w=csv.DictWriter(f,fieldnames=list(dict.fromkeys(k for r in rows for k in r)),lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def indexed():
    folder=PROJECT/"compact/evidence"
    index=json.loads((folder/"index.json").read_bytes())
    archive={}
    for f in sorted(set(index.values())):
        archive.update(json.loads(gzip.decompress((folder/f).read_bytes())))
    assert archive.keys()==index.keys()
    for r in study.table("compact/regression.csv")+study.table("compact/holdout.csv"):
        yield r["tag"],r,archive[r["source"]]


def one(r,ref,d,source,factor):
    assert r["jobs_hash"]==ref["jobs_hash"] and (r["J"] is not None)==(r["status"]=="safe")
    e=float(ref["J"]) if ref["J"] else None
    if r["J"] is not None: assert r["upper_C"]<=float(d["case"]["limit_C"])+1e-7
    return dict(factor=factor,tag=ref["tag"],dimension=len(d["case"]["counts"][0]),scenes=len(d["case"]["counts"]),
                jobs_hash=r["jobs_hash"],baseline_status=ref["status"],status=r["status"],
                baseline_J=e,J=r["J"],increase_pct=100*(r["J"]/e-1) if e and r["J"] else None,
                upper_C=r.get("upper_C"),peak_C=r.get("peak_C"),winner=r.get("winner"),baseline_winner=ref["winner"],
                route=r.get("route"),screen_checks=r.get("checks"),seeds=r.get("seeds"),maps=r.get("distinct_maps"),
                safe_seeds=sum(s[2] for s in r["seed_metrics"]) if "seed_metrics" in r else None,certificates=r.get("certificates"),
                nominations=r.get("nominations"),extra_trace_certifications=2*int(r.get("nominations") or 0) if factor=="Repeat2" else 0,recovery=r.get("recovery"),wall_s=r.get("wall_s"),first_safe_s=r.get("first_safe_s"),
                menu_s=r.get("stages",{}).get("menu"),candidate_s=r.get("stages",{}).get("candidate"),
                refine_s=r.get("stages",{}).get("refine"),certificate_s=r.get("stages",{}).get("certificate"),
                source=source,baseline_source=ref["source"])


def tables():
    ref={tag:(r,d) for tag,r,d in indexed()}
    rows=[]
    for tag in MIXED_HEAT:
        path=OUT/f"Default_{tag}.json.gz"
        d=json.loads(gzip.decompress(path.read_bytes()))
        assert (0<sum(s[2] for s in d["seed_metrics"])<d["seeds"]) or d["status"]=="invalid_history",tag
        ref[tag]=(dict(d,source="raw/"+path.name),d)
    audits={}
    for p in sorted(OUT.glob("*.json.gz")):
        r=json.loads(gzip.decompress(p.read_bytes()))
        arm,tag=r["arm"],r["tag"]
        base,receipt=ref[tag]
        assert r["case"]==receipt["case"],p
        rows.append(one(r,base,receipt,"raw/"+p.name,arm))
        audits["raw/"+p.name]=r
    for arm,tags in {k:(*v,*HOLDOUT.get(k,())) for k,v in MATRIX.items()}.items():
        for tag in tags:
            assert any(r["tag"]==tag and r["factor"]==arm for r in rows),(arm,tag)
    for r in study.table("release/factor_controls.csv"):
        arm=r["arm"]
        if arm not in {"Recipe1","Recipe5","Map1","Map2","MixedPrefix","RecipeOnly","NoRecovery","NoLink","OneCapacity",
                       "NoRepresentatives","NoPotential","Quota11","FixedFinish","ReferenceDVFS","NoDVFS"}:continue
        base,receipt=ref[r["tag"]]
        if any(e["factor"]==arm and e["tag"]==r["tag"] for e in rows): continue
        if arm=="MixedPrefix":
            r.update(checks=receipt.get("attempts"),seeds=receipt.get("seeds"),distinct_maps=receipt.get("maps"),
                     certificates=receipt.get("certificates"),seed_metrics=[(e["id"],0,receipt["certs"][e["id"]]["safe"])
                            for e in receipt["events"] if e["stage"]=="construct"])
        r["J"]=float(r["J"]) if r["J"] else None
        r["upper_C"]=float(r["upper_C"]) if r["upper_C"] else None
        source=("release/"+r["source"]) if r["source"].startswith("evidence/") else ("compact/"+r["source"])
        rows.append(one(r,base,receipt,source,"Published" if arm=="MixedPrefix" else arm))
    write("factors.csv",rows)
    # Both branches are identical unless safe and hot seeds coexist.
    discharge=[]
    triggered=set()
    for tag,r,d in indexed():
        if r["panel"] not in ("formal","thermal","mixed_thermal","prior_holdout","new_holdout"):
            continue
        e=[d["certs"][v["id"]]["safe"] for v in d["events"] if v["stage"]=="construct"]
        if 0<sum(e)<len(e):
            triggered.add(tag)
            key=f"raw/HotMixedOne_{tag}.json.gz"
            run=audits[key]
            assert {v["id"] for v in d["events"] if v["stage"]=="construct"}=={q[0] for q in run["seed_metrics"]}
        else:
            key="compact/"+r["source"]
            run=d
        discharge.append(dict(tag=tag,panel=r["panel"],jobs_hash=r["jobs_hash"],seeds=len(e),safe_seeds=sum(e),
            status=run["status"],baseline_status=r["status"],J=run["J"],baseline_J=r["J"],winner=run["winner"],source=key,
            increase_pct=100*(run["J"]/float(r["J"])-1) if r["J"] and run["J"] else None))
    assert triggered==set(MIXED_REGRESSION)
    write("mixed_regression.csv",discharge)
    for kind in ("proxy","micro","quota","serial"):
        files=sorted(OUT.glob(kind+"_*.json"))
        if not files:continue
        data=[json.loads(f.read_bytes()) for f in files]
        if kind=="proxy":
            write("proxy_candidates.csv",[r for a,b in data for r in a])
            write("proxy_summary.csv",[r for a,b in data for r in b])
        elif kind=="quota":
            write("quota_pairs.csv",[r for a in data for r in a])
        elif kind=="micro":
            write("micro_exact.csv",data)
        else:
            write("timing.csv",[r for a in data for r in a])
    # Pack before publication. Each raw row includes the case, winning plan,
    # nomination and seed/certificate evidence, with its original raw key.
    archive=HERE/"evidence";archive.mkdir(exist_ok=True)
    groups=[];current={}
    def pack(d):
        return gzip.compress(json.dumps(d,allow_nan=False,separators=(",",":")).encode(),mtime=0)
    for key,row in audits.items():
        if current and len(pack(dict(current,**{key:row})))>70000:
            groups.append(current);current={}
        current[key]=row
    if current:groups.append(current)
    index={}
    for i,group in enumerate(groups,1):
        name=f"batch_{i:02}.json.gz"
        (archive/name).write_bytes(pack(group))
        assert json.loads(gzip.decompress((archive/name).read_bytes()))==group
        index.update({k:name for k in group})
    (archive/"index.json").write_bytes((json.dumps(index,indent=2)+"\n").encode())
    print(len(rows),"factor rows;",len(audits),"raw runs in",len(groups),"bundles")


if __name__=="__main__":
    tables()
