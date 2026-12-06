"""Same-host independent process timings, after the quality runs finish."""
import csv
import json
import subprocess
import sys
from statistics import median

from study_params import HERE,OUT,process,spec
sys.path.insert(0,str(HERE))
from analyze import write,references
from recommend import recommend,matrix_path


def measure():
    compare=recommend()
    if compare=="Default":
        d=json.loads((HERE/"combinations.json").read_bytes())
        compare=next(iter(d),None)
    if compare is None:
        return
    config=spec(compare)
    if config["seeds"]==12:
        tags=("same_flow_19","four_mix_8")
    elif config["pool"]==64:
        tags=("D1_25","same_flow_19")
    elif config["checks"]<1536:
        tags=("PLLI","heavy_8")
    else:
        tags=("D2_30","four_mix_8")
    all_rows=[]
    for rep in range(1,4):
        for i,tag in enumerate(tags):
            for a in (("Default",compare) if (rep+i)%2 else (compare,"Default")):
                f=OUT/f"timing_{a}_{tag}_{rep}.json"
                if not f.exists():
                    out=subprocess.check_output([sys.executable,"-X","utf8",__file__,a,tag],encoding="utf8")
                    f.write_bytes(out.encode())
                row=json.loads(f.read_bytes())
                if a=="Default": assert row["winner"]==references()[tag][1]["winner"]
                all_rows.append(dict(tag=tag,arm=a,rep=rep,wall_s=row["wall_s"],first_safe_s=row["first_safe_s"],
                    status=row["status"],J=row["J"],winner=row["winner"],attempts=row["attempts"],seeds=row["seeds"],
                    certificates=row["certificates"],**row["stages"]))
                print(a,tag,rep,round(row["wall_s"],3),flush=True)
    write("timing.csv",all_rows)
    summary=[]
    for tag in tags:
        for a in ("Default",compare):
            rr=[r for r in all_rows if r["tag"]==tag and r["arm"]==a]
            assert len(rr)==3 and len({r["winner"] for r in rr})==1
            win=rr[0]["winner"]
            if a!="Default":
                source=HERE/matrix_path(a)
                if source.exists():
                    match=[r for r in csv.DictReader(source.open(encoding="utf8")) if r["arm"]==a and r["tag"]==tag]
                    if match: assert (win or "")==match[0]["winner"]
            summary.append(dict(tag=tag,arm=a,wall_median_s=median(r["wall_s"] for r in rr),
                wall_min_s=min(r["wall_s"] for r in rr),wall_max_s=max(r["wall_s"] for r in rr),
                first_safe_median_s=median(r["first_safe_s"] for r in rr if r["first_safe_s"] is not None) if win else None))
    write("timing_summary.csv",summary)


if __name__=="__main__":
    if len(sys.argv)==3:
        print(json.dumps(process(sys.argv[1],[sys.argv[2]],timing=True),allow_nan=False))
    else:
        measure()
