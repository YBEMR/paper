"""Verify pinned inputs, join method certificates and write auditable case-level tables."""
import csv
import gzip
import hashlib
import json
import os

from pathlib import Path
from statistics import mean, median
from functools import lru_cache
from collections import defaultdict

HERE=Path(__file__).resolve().parent
BASE="483d57afa46d16489f6db46bc796a72884806bc8"
MULTI="69562acd2dfa47117f397a2dfe68a0fd71eb6156"
P=Path(os.environ.get("X1_PROJECT",HERE.parent))
M=Path(os.environ.get("X1_MULTI_PROJECT",HERE.parent))


def rows(path):
    with path.open(encoding="utf-8-sig",newline="") as f:
        return list(csv.DictReader(f))


def write(name,data):
    keys=list(dict.fromkeys(k for row in data for k in row))
    with (HERE/name).open("w",encoding="utf-8",newline="") as f:
        w=csv.DictWriter(f,keys,lineterminator="\n")
        w.writeheader()
        w.writerows(data)


@lru_cache(maxsize=4)
def read(path):
    return json.loads(gzip.decompress(path.read_bytes()))


def source_audit():
    sources=rows(HERE/"sources_expected.csv")
    for r in sources:
        root=P if r["commit"]==BASE else M
        raw=(root/r["path"]).read_bytes()
        def oid(b):
            return hashlib.sha1(b"blob "+str(len(b)).encode()+b"\0"+b).hexdigest()
        assert r["git_blob"] in (oid(raw),oid(raw.replace(b"\r\n",b"\n"))),r["path"]
    return len(sources)


def case_row(r,c,case,arm,panel,cert,winner,status,source):
    return dict(case=case,arm=arm,panel=panel,classes=len(c["counts"][0]),counts=json.dumps(c["counts"]),
                seconds_per_scene=c["scene_s"],tail_ms=c["tail_ms"],deadline_ms=c["deadline_ms"],
                plant=c["plant"],profile=c.get("profile",""),history_period=c["history_period"],
                jobs_hash=r["jobs_hash"],requests=len(r["jobs"]),entry_C=r["history"]["entry_peak"],
                status=status,J=cert.get("J"),peak_C=cert.get("peak"),upper_C=cert.get("upper"),
                reference_J=cert.get("reference_J"),winner=winner,source=source)


def reuse():
    result=[]
    registry=rows(P/"final_algorithm/regression.csv")
    for a in registry:
        path=P/a["source"]
        assert hashlib.sha256(path.read_bytes()).hexdigest()==a["source_sha256"]
        r=read(path)
        k=a["winner"]
        v=r["certificates"].get(k,{})
        assert r["jobs_hash"]==a["jobs_hash"] and (not k or abs(v["J"]-float(a["energy_J"]))<1e-7)
        result.append(case_row(r,r["case"],a["case"],"Proposed",a["panel"],v,k,a["status"],a["source"]))
    for a in rows(P/"final_algorithm/paired.csv"):
        ref=read(P/a["baseline_source"])
        k=a["baseline_plan"]
        v=ref["certificates"].get(k,{})
        if k:
            assert abs(v["J"]-float(a["baseline_J"]))<1e-7 and v["safe"]
        original=next(q for q in result if q["arm"]=="Proposed" and q["panel"]==a["panel"] and q["case"]==a["case"])
        assert original["jobs_hash"]==ref["jobs_hash"]
        result.append(case_row(ref,ref["case"],a["case"],a["comparison"],a["panel"],v,k,
                               "safe" if k else "undelivered",a["baseline_source"]))
    write("registered.csv",result)
    return result


def new_rows():
    result,points,stages=[],[],[]
    receipts=HERE/"receipts"
    files=[f for f in sorted(receipts.glob("*.json.gz")) if not f.name.startswith("multi_")]
    bundle=HERE/"evidence.json.gz"
    if files:
        if len(files)!=172:
            raise ValueError("Expected 172 completed records before replacing the evidence bundle")
        evidence={f.name:read(f) for f in files}
        raw=json.dumps(evidence,separators=(",",":"),allow_nan=False).encode()
        bundle.write_bytes(gzip.compress(raw,mtime=0))
    else:
        evidence=read(bundle)
    for filename,r in sorted(evidence.items()):
        c=r["case"]
        cert=r.get("certificate") or {}
        k=r.get("winner")
        assert len(r["certificates"])<=24
        events=r.get("method",{}).get("events",r.get("events",[]))
        safe=[e["id"] for e in events if r["certificates"][e["id"]]["safe"]]
        assert min(safe,key=lambda i:(r["certificates"][i]["J"],i),default=None)==k
        name=filename[:-8]
        status=r.get("status","safe" if k else "no_safe_schedule_found")
        if not r.get("history",{}).get("safe",True):
            status="invalid_history"
        group="multi_parameter" if name.startswith("official_") else ("four_cold" if name.startswith("four_") else "two")
        row=dict(run=name,panel=group,case=c["id"],arm=r["arm"],classes=len(c["counts"][0]),
                 counts=json.dumps(c["counts"]),scene_s=c["scene_s"],scenes=len(c["counts"]),plant=c["plant"],
                 history_period=c["history_period"],ambient_C=r.get("ambient",35),limit_C=r.get("limit",80),
                 deadline_ms=c["deadline_ms"],tail_ms=c["tail_ms"],jobs_hash=r["jobs_hash"],
                 requests=sum(sum(n) for n in c["counts"])*c["scene_s"],seed=r.get("seed"),rep=r.get("repetition",1),
                 status=status,J=cert.get("J"),reference_J=cert.get("reference_J"),peak_C=cert.get("peak"),
                 upper_C=cert.get("upper"),winner=k,certificates=len(events),
                 nominations=len(r.get("nominations",r.get("method",{}).get("seeds_for_joint",[]))),
                 entry_C=r.get("history",{}).get("entry_peak"),elapsed_s=r.get("elapsed"),
                 first_safe_s=(r["improvements"][0][0] if r.get("improvements") else None),
                 best_seed_J=min((r["certificates"][e["id"]]["J"] for e in events if e["stage"]=="construct"
                                  and r["certificates"][e["id"]]["safe"]),default=None))
        result.append(row)
        if "stages" in r:
            assert abs(sum(r["stages"].values())-r["elapsed"])<1e-6
            stages.append(dict(run=name,**r["stages"]))
            points.extend(dict(run=name,time_s=t,incumbent_J=v) for t,v in r["improvements"])
    write("runs.csv",result)
    write("events.csv",points)
    write("stages.csv",stages)
    return result


def summary(registered,new):
    out=[]
    for panel in ("primary","central"):
        rs=[r for r in registered if r["panel"]==panel]
        final={r["case"]:r["J"] for r in rs if r["arm"]=="Proposed"}
        for arm in dict.fromkeys(r["arm"] for r in rs):
            group=[r for r in rs if r["arm"]==arm]
            pairs=[r for r in group if r["J"] and final[r["case"]]]
            out.append(dict(panel=panel,arm=arm,safe=sum(bool(r["J"]) for r in group),registered=len(group),
                            paired=len(pairs),mean_J=mean(r["J"] for r in pairs),
                            mean_peak_C=mean(r["peak_C"] for r in pairs),max_peak_C=max(r["peak_C"] for r in pairs),
                            mean_saving_pct=mean(100*(1-final[r["case"]]/r["J"]) for r in pairs)))
    rand=defaultdict(list)
    base={r["case"]:r for r in registered if r["panel"]=="primary" and r["arm"]=="Proposed"}
    for r in new:
        if r["arm"]=="Random" and r["case"] in base:
            rand[r["case"]].append(r)
    assert len(rand)==18 and all(len(q)==3 for q in rand.values())
    rnd=[]
    for case,rr in rand.items():
        assert all(q["jobs_hash"]==base[case]["jobs_hash"] for q in rr)
        good=[q for q in rr if q["J"]]
        e=median(q["J"] for q in good) if good else None
        rnd.append(dict(case=case,safe=len(good),attempts=3,X1_J=base[case]["J"],random_median_J=e,
                        random_min_J=min((q["J"] for q in good),default=None),
                        median_peak_C=median(q["peak_C"] for q in good) if good else None,
                        X1_saving_pct=100*(1-base[case]["J"]/e) if e else None))
    write("random_pairs.csv",rnd)
    write("performance.csv",out)
    return rnd


if __name__=="__main__":
    count=source_audit()
    rr=reuse()
    new=new_rows()
    rnd=summary(rr,new)
    print(f"{count} source blobs, {len(rr)} archive rows, {len(new)} runs, {len(rnd)} random pairs")
