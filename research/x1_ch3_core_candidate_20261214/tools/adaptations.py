"""Independent adaptations from the archived side branch. No solver invocation."""
from pathlib import Path
import sys,subprocess,statistics
sys.path.insert(0,str(Path(__file__).resolve().parent))
from evidence import *
from replay import check

def read(root):
    m={r["tag"]:r for r in rows(ROOT/"migration.csv") if r["panel"]=="formal"}
    plans={}; requests=[]; evidence=[]
    assert len(m)==88
    for r in rows(root/"tables/formal_pairs.csv"):
        t=r["tag"];ref=m[t]
        assert r["reference_winner"]==ref["core_hash"] and r["jobs_hash"]==ref["jobs_hash"]
        assert maybe(r["reference_J"])==maybe(ref["core_J"]) and r["reference_status"]==ref["status"]
        a=r["method"]
        if a not in ("cauws","niknafs"):continue
        f=root/r["source"];d=data(f)
        assert hashobj([keycase(d["case"]),d["jobs_hash"]])==ref["full_input_hash"]
        assert (d["winner"] or "")==r["winner"] and d["status"]==r["status"] and d["J"]==maybe(r["J"])
        saving=None
        if d["winner"]:
            seq=d["checked_plans"][d["winner"]]
            plans[d["winner"]]=(seq,r["source"])
            requests.append((t,a,"",d["winner"],d["J"]))
            saving=100*(1-float(ref["core_J"])/d["J"])
        evidence.append(dict(tag=t,arm=a,receipt=r["source"],receipt_sha256=sha(f),input_sha256=ref["full_input_hash"],
                   status=d["status"],core_status=ref["status"],winner=d["winner"],core_hash=ref["core_hash"],
                   J=d["J"],core_J=ref["core_J"],saving_pct=saving,old_upper_C=d["upper_C"]))
    assert len(evidence)==176
    return (plans,requests),evidence

if __name__=="__main__":
    folder=Path(sys.argv[1]).resolve()
    pack,items=read(folder)
    if len(sys.argv)>2:
        check(sys.argv[2],pack)
    else:
        for group in ("two","central","dla_high","dla_low"):
            subprocess.run([sys.executable,"-I","-S","-B","-X","utf8",__file__,str(folder),group],check=True)
        tr={(r["tag"],r["arm"]):r for f in OUT.glob("independent_*.csv") for r in rows(f) if "verdict" in r}
        for r in items:
            if r["winner"]:
                a=tr[r["tag"],r["arm"]]
                assert a["winner"]==r["winner"]
                r.update(verdict=a["verdict"],new_upper_C=a["norm_upper_C"],event_C=a["event_peak_C"])
        write(OUT/"adaptations.csv",items)
        arms=("Zhou-based","Li-based","cauws","niknafs")
        frozen=rows(ROOT/"baseline_review.csv")
        joint={a:{r["tag"]:float(r["saving_pct"]) for r in items+frozen if r["arm"]==a and
                  r.get("scope","formal")=="formal" and r["saving_pct"] not in ("",None)} for a in arms}
        inter=sorted(set.intersection(*(set(v) for v in joint.values())))
        write(OUT/"adaptation_summary.csv",[dict(arm=a,paired=len(v),mean_pct=statistics.mean(v.values()),
                     common_n=len(inter),common_mean_pct=statistics.mean(v[t] for t in inter),
                     losses="|".join(sorted(k for k,d in v.items() if d<0)),common_tags="|".join(inter))
                     for a,v in joint.items()])
        print("separate historical study",len(items),len(inter),collections.Counter(r.get("verdict") for r in items))
