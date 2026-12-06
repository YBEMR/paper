"""Align environmental and size panels with the final configuration."""
import csv
from contextlib import ExitStack
import json
from pathlib import Path
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

HERE=Path(__file__).resolve().parent
PROJECT=HERE.parent
sys.path[:0]=[str(PROJECT/"confirmation"),str(PROJECT)]
import study_params as engine

sys.path.insert(0,str(PROJECT/"confirmation"))
from analyze import references
from compact.controls import ROWS,config,signature
sys.path.insert(0,str(HERE))
from regression import GRID,write_here


def csv_rows(path):
    with path.open(encoding="utf8",newline="") as f:
        return list(csv.DictReader(f))


def solve(row,profile):
    from synthesis.worker import algorithm,formal,x
    c=config(next(r for r in ROWS if r["run"]==row["tag"]))
    with ExitStack() as stack:
        engine.configure(profile,stack,None)
        v=algorithm.solve_one(c,map_rule="MixedPrefix")
        if "jobs_hash" not in v:
            assert v["status"]=="proven_infeasible" and len(c["counts"][0])==2
            j,_=formal.workload(c["counts"],c["scene_s"],10*c["deadline_ms"],10*c["tail_ms"])
            v["jobs_hash"]=x.schedule_hash(j)
        assert v["jobs_hash"]==row["jobs_hash"]
        cert=v["certificate"] or {}
        if v["winner"]:
            assert cert["upper"]<=c["limit_C"]+1e-7 and x.schedule_hash(x.np.asarray(v["plan"]))==v["winner"]
        stats=v.get("search") or {}
        checks=stats.get("screen_attempts",stats.get("attempts",0))
        assert checks<=profile["checks"] and not stats.get("timeout")
        return dict(tag=row["tag"],case=c,jobs_hash=v["jobs_hash"],status=v["status"],winner=v["winner"],
                    J=cert.get("J"),peak_C=cert.get("peak"),upper_C=cert.get("upper"),checks=checks,
                    source="controlled_entry")


def controlled(profile, matrix):
    name="four" if len(profile["capacity"])==4 else "five"
    catalog=[r for r in csv_rows(PROJECT/"release/conditions.csv") if r["panel"]=="controlled"]
    registered={signature(d["case"]):tag for tag,(_,d) in references().items()}
    by_tag={r["tag"]:r for r in csv_rows(matrix)}
    config_by_tag={r["run"]:config(r) for r in ROWS}
    rows={}
    jobs=[]
    for row in catalog:
        tag=row["tag"]
        if (match:=registered.get(signature(config_by_tag[tag]))) is not None:
            r=by_tag[match]
            assert r["jobs_hash"]==row["jobs_hash"],(tag,match)
            rows[tag]=dict(tag=tag,**{k:r[k] for k in ("jobs_hash","status","winner","J","peak_C","upper_C")},
                           checks=r.get("checks",r.get("attempts")),source=f"{matrix.name}#{match}")
        else:
            jobs.append(tag)

    temp=HERE/"raw"
    temp.mkdir(exist_ok=True)
    profile_path=temp/f"controlled_{name}.json"
    profile_path.write_bytes(json.dumps(profile).encode())
    def one(tag):
        dst=temp/f"controlled_{name}_{tag}.json"
        if not dst.exists():
            subprocess.run([sys.executable,"-X","utf8",__file__,"worker",tag,str(profile_path),str(dst)],check=True)
        return json.loads(dst.read_bytes())
    with ThreadPoolExecutor(3) as pool:
        for result in pool.map(one,jobs):
            rows[result["tag"]]=result
    result=[]
    for row in catalog:
        r=rows[row["tag"]]
        old=float(row["J"]) if row["J"] else None
        current=float(r["J"]) if r["J"] else None
        result.append(dict(tag=row["tag"],jobs_hash=r["jobs_hash"],status=r["status"],winner=r["winner"],
                           J=current,peak_C=r.get("peak_C"),upper_C=r.get("upper_C"),checks=r.get("checks"),source=r["source"],
                           previous_status=row["status"],previous_J=old,
                           increase_pct=100*(current/old-1) if current and old else None))
    write_here(f"controlled_{name}.csv",result)
    return result


if __name__=="__main__":
    if len(sys.argv)>1 and sys.argv[1]=="worker":
        tag,settings,dest=sys.argv[2:]
        row=next(r for r in csv_rows(PROJECT/"release/conditions.csv") if r["tag"]==tag)
        result=solve(row,json.loads(Path(settings).read_bytes()))
        Path(dest).write_bytes((json.dumps(result,allow_nan=False)+"\n").encode())
    else:
        profile=json.loads((PROJECT/"confirmation/final_config.json").read_bytes())["configuration"]
        if sys.argv[1:]==["four"]:
            profile=dict(profile,capacity=GRID)
            matrix=HERE/"four_cuts_regression.csv"
        else:
            matrix=PROJECT/"confirmation/check384_regression.csv"
        print(len(controlled(profile,matrix)),"controlled runs verified")
