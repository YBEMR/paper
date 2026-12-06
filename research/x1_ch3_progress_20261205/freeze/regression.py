"""Compare the four-cut experiment against the confirmed 384-check profile."""
import csv
import json
import sys
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import subprocess

HERE=Path(__file__).resolve().parent
PROJECT=HERE.parent
sys.path[:0]=[str(PROJECT/"confirmation"),str(PROJECT)]
import study_params as engine

sys.path.insert(0,str(PROJECT/"confirmation"))
from analyze import bundles,grade,references

ARM="FourCuts384"
GRID=(10000,9800,9500,9000)
engine.OPTIONS[ARM]={"capacity":GRID,"checks":384}
engine.OUT=HERE/"raw"


def base_rows():
    with (PROJECT/"confirmation/check384_regression.csv").open(encoding="utf8") as f:
        return {r["tag"]:r for r in csv.DictReader(f)}


def historical(tag):
    key=engine.OLD.get(("Drop8500",tag))
    if not key:
        return None
    r=bundles("design_basis")[key]
    # The preceding control used the identical four-cut quota menu and retained
    # the 1,536 ceiling. A ceiling above its actual replay count is inert.
    if int(r["checks"])>=384:
        return None
    return r, "design_basis/evidence/index.json#"+key


def run():
    groups=defaultdict(list)
    ref=references()
    for tag,(row,d) in ref.items():
        if engine.receipt(ARM,tag).exists() or historical(tag) or d["status"]=="invalid_history":
            continue
        c=engine.study.condition(tag)
        profile=(len(c["counts"][0]),c.get("profile",c["plant"].split("-")[-1]))
        groups[profile,c["limit_C"]].append(tag)
    chunks=[v[i:i+8] for v in groups.values() for i in range(0,len(v),8)]
    def one(tags):
        subprocess.run([sys.executable,"-X","utf8",__file__,"worker",*tags],check=True)
    with ThreadPoolExecutor(4) as pool:
        list(pool.map(one,chunks))
    collect()


def collect():
    base=base_rows()
    rows=[]
    audit={}
    for tag,(main,d) in references().items():
        rpath=engine.receipt(ARM,tag)
        if rpath.exists():
            v=engine.read(rpath)
            src=f"raw/{rpath.name}"
            audit[src]=v
            assert v["config"]==dict(engine.spec(ARM),capacity=list(GRID))
        elif old:=historical(tag):
            v,src=old
        else:
            assert d["status"]=="invalid_history"
            v,src=d,"compact/evidence/index.json#"+main["source"]+";history"
        b=base[tag]
        assert b["jobs_hash"]==v["jobs_hash"] and v["case"]==d["case"]
        assert bool(v["J"])==(v["status"]=="safe")
        if v["J"]: assert v["upper_C"]<=v["case"]["limit_C"]+1e-7
        baseline=float(b["J"]) if b["J"] else None
        p=100*(v["J"]/baseline-1) if v["J"] and baseline else None
        rows.append(dict(tag=tag,panel=main["panel"],classes=len(d["case"]["counts"][0]),jobs_hash=v["jobs_hash"],
                    baseline_status=b["status"],status=v["status"],baseline_J=baseline,J=v["J"],increase_pct=p,
                    baseline_winner=b["winner"],winner=v["winner"],upper_C=v.get("upper_C"),peak_C=v.get("peak_C"),
                    checks=v.get("attempts",v.get("checks")),baseline_checks=b["attempts"],seeds=v.get("seeds"),
                    maps=v.get("maps",v.get("distinct_maps")),certificates=v.get("certificates"),source=src))
    assert len(rows)==109
    write_here("four_cuts_regression.csv",rows)
    panels={p:grade([r for r in rows if r["panel"]==p]) for p in dict.fromkeys(r["panel"] for r in rows)}
    # Apply the same gate as 249e2ea. Among acceptable settings, prioritize
    # preservation of the maximum case-level energy before fewer parameters.
    engineering=all(v["pass_gate"] for v in panels.values())
    adopt=engineering and all(v["worst_pct"]<=1e-6 for v in panels.values())
    result=dict(reference="Check384",trial=ARM,engineering_gate=engineering,adopt=adopt,
                choice="four_cuts" if adopt else "five_cuts",panels=panels,
                adoption_rule="engineering gate and no increase beyond 0.000001 percentage points")
    (HERE/"four_cuts_decision.json").write_bytes((json.dumps(result,indent=2)+"\n").encode())
    pack(audit)
    print(json.dumps(result),flush=True)


def write_here(name,rows):
    with (HERE/name).open("w",encoding="utf8",newline="") as f:
        writer=csv.DictWriter(f,fieldnames=list(rows[0]),lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def pack(records):
    import gzip
    path=HERE/"evidence"
    path.mkdir(exist_ok=True)
    index={}
    groups=[list(records.items())[i:i+24] for i in range(0,len(records),24)]
    for i,group in enumerate(groups,1):
        name=f"batch_{i:02d}.json.gz"
        d=dict(group)
        raw=json.dumps(d,separators=(",",":"),allow_nan=False).encode()
        (path/name).write_bytes(gzip.compress(raw,mtime=0))
        assert engine.read(path/name)==d
        index.update((key,name) for key in d)
    (path/"index.json").write_bytes((json.dumps(index,indent=2)+"\n").encode())


if __name__=="__main__":
    engine.OUT.mkdir(exist_ok=True)
    if sys.argv[1:2]==["worker"]:
        engine.process(ARM,sys.argv[2:])
    else:
        run()
