"""Compare the rerun baselines with the registered records, ignoring timing."""
from pathlib import Path
import json, sys, lzma, os
sys.path.insert(0,str(Path(__file__).resolve().parent))
import records as io
parent=Path(os.environ.get("PRIOR_DIR",io.ROOT.parent))
logs={t:d["arms"] for t,d in io.rows()}
m=io.manifest()
table=[];exceptions=[]
for g,name in [("original","x1_ch4_lean_dp_20261227"),("holdout","x1_ch4_lean_holdout_20261227")]:
    directory=parent/name
    files=sorted((directory/'observations').glob('batch*.jsonl.xz'))
    pins={p.split("  ")[1]:p.split("  ")[0] for p in (directory/'SHA256SUMS').read_text().splitlines()}
    old={}
    for f in files:
        assert io.hashlib.sha256(f.read_bytes()).hexdigest()==pins['observations/'+f.name]
        with lzma.open(f,"rt") as fp:
            for line in fp:
                t,d=json.loads(line)
                assert t not in old
                old[t]=d
    assert len(old)==1850 and set(old)=={t for t,v in m["meta"].items() if v["group"]==g}
    for arm in ("F4","Freq2"):
        counts=dict(group=g,arm=arm,n=len(old),different_status=0,different_initial_sequence=0,different_winner=0,
                    different_pairs=0,different_checks=0,max_abs_J=0.,max_abs_upper=0.)
        for t,v in old.items():
            a,b=v[arm],logs[t][arm]
            assert a.get("menu")==b.get("menu") and a.get("jobs")==b.get("jobs")
            if a["status"]!=b["status"]: counts["different_status"]+=1
            if [p for p,h in a["pairs"]]!=[p for p,h in b["pairs"]]:counts["different_initial_sequence"]+=1
            if a["pairs"]!=b["pairs"]:counts["different_pairs"]+=1
            if a["checks"]!=b["checks"]:counts["different_checks"]+=1
            if a["winner"]!=b["winner"]:
                counts["different_winner"]+=1
                exceptions.append(dict(group=g,tag=t,method=arm,previous=a["status"],current=b["status"],
                                       previous_w=a["winner"],current_w=b["winner"]))
            if a["winner"] and b["winner"]:
                for k,i in [("max_abs_J",1),("max_abs_upper",3)]:
                    counts[k]=max(counts[k],abs(a["cert"][a["winner"]][i]-b["cert"][b["winner"]][i]))
        table.append(counts)
io.write("prior",table)
io.write("prior_exceptions",exceptions)
print("Compared",sum(r["n"] for r in table),"actual reruns with previous calls")
