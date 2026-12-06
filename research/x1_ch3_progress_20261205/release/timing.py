"""Cold single-process measurements, with the same clock boundaries for every method."""
import json
from pathlib import Path
from statistics import median
import subprocess
import sys
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parent
sys.path.insert(0, str(PROJECT))
STAGES=("setup","lower","menu","candidate","construct","nomination","certificate","refine")
CASES={"PHHI":("MixedPrefix","Zhou-based","CAuWS+joint","Random"),
       "four_mix_4":("MixedPrefix","CAuWS+joint")}


def collect():
    for rep in range(1,4):
        for tag, methods in CASES.items():
            order=methods[rep-1:] + methods[:rep-1]
            for method in order:
                out=HERE/"timings"/f"{tag}_{method}_{rep}.json"
                if not out.exists():
                    subprocess.run([sys.executable,"-X","utf8",__file__,tag,method,str(rep)],check=True)


def report():
    from tables import table, write
    rows=[]
    for source,filename in (("synthesis","synthesis/timing.csv"),("compact","compact/timing.csv")):
        for r in table(filename):
            tag=r.get("tag",r.get("case"))
            if source=="synthesis" and float(r["limit_C"])!=80:
                tag+=f"@{float(r['limit_C']):g}"
            rows.append(dict(batch=source,tag=tag,arm=r["arm"],rep=r["rep"],status=r["status"],winner=r["winner"],
                             **{k:r.get(k) for k in ("J","wall_s","first_safe_s",*STAGES)},source=filename))
    for f in sorted((HERE/"timings").glob("*.json")):
        d=json.loads(f.read_bytes())
        rows.append(dict(batch="release",tag=d["case"],arm=d["arm"],rep=d["rep"],status=d["status"],winner=d["winner"],
            **{k:d.get(k) for k in ("J","wall_s","first_safe_s",*STAGES)},source="timings/"+f.name))
    assert sum(r["batch"]=="release" for r in rows)==sum(map(len,CASES.values()))*3
    write("timing_runs.csv",rows)
    summaries=[]
    for batch,tag,arm in sorted({(r["batch"],r["tag"],r["arm"]) for r in rows}):
        group=[r for r in rows if (r["batch"],r["tag"],r["arm"])==(batch,tag,arm)]
        assert len(group)==3
        def numbers(k):
            return [float(r[k]) for r in group if r[k] is not None and r[k]!=""]
        summaries.append(dict(batch=batch,tag=tag,arm=arm,repeats=len(group),safe=sum(r["status"]=="safe" for r in group),
            min_s=min(numbers("wall_s")),max_s=max(numbers("wall_s")),
            **{k:median(numbers(k)) if numbers(k) else None for k in ("wall_s","first_safe_s",*STAGES)}))
    write("timing_summary.csv",summaries)


if __name__=="__main__":
    if len(sys.argv)==1:
        collect()
        report()
    elif sys.argv[1]=="report":
        report()
    else:
        from synthesis import worker
        tag,method,rep=sys.argv[1:]
        with patch.object(worker,"RULES",worker.RULES+("MixedPrefix",)):
            d=worker.solve(tag,method,80,True)
        d["rep"]=int(rep)
        dest=HERE/"timings"/f"{tag}_{method}_{rep}.json"
        dest.parent.mkdir(exist_ok=True)
        dest.write_bytes((json.dumps(d,default=worker.x.cm.serial,allow_nan=False)+"\n").encode())
        print(tag,method,rep,d["wall_s"],flush=True)
