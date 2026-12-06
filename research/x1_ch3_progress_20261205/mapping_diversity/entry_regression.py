"""Re-run the public records entry in a fresh process for each registered four-class condition."""
import concurrent.futures
import csv
import json
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace
from experiment import CFG,HERE,PROJECT,archive,formal,x
from selection import read
sys.path.insert(0,str(PROJECT/"final_algorithm"))
import algorithm
sys.path.insert(0,str(PROJECT/"prefinal_quality"))
from audit_energy import Audit


def run(cid):
    old=archive(cid)
    c=old["case"]
    r=next(algorithm.records([c]))
    m=r["methods"]["Proposed"];key=m["winner"]
    historic=old["methods"]["Proposed"]["winner"]
    prior=old["certificates"].get(historic,{})
    proposed=r["certificates"].get(key,{})
    assert r["jobs_hash"]==old["jobs_hash"] and m["certs"]<=24 and len(m.get("seeds_for_joint",[]))<=4
    diag=algorithm.delivery(r)
    four=len(c["counts"][0])==4
    if not four:
        assert key==historic
    elif cid in CFG["discovery"]+CFG["validation"]:
        stage="combo" if cid in CFG["discovery"] else "validation"
        exp=read(stage,cid)["arms"]["Cap2+Potential"]
        assert exp["winner"]==key and exp["picks"]==m.get("seeds_for_joint",[])
        assert exp["seeds"]==[e["id"] for e in m["events"] if e["stage"]=="construct"]
    if key:
        plant,entry,ini,_,j,H=formal.setup(c)
        audit=Audit(SimpleNamespace(j=j,H=H,entry=entry,ini=ini,plant=plant))
        err=audit.check(r["plans"][key],proposed)
    else:err=None
    row=dict(case=cid,classes=len(c["counts"][0]),scenes=len(c["counts"]),profile=c.get("profile","E0"),
             deadline_ms=c["deadline_ms"],history_period=c["history_period"],jobs_hash=r["jobs_hash"],
             frozen_safe=bool(historic),status=diag["status"],prior_winner=historic,winner=key,
             prior_J=prior.get("J"),J=proposed.get("J"),peak_C=proposed.get("peak"),
             saving_pct=100*(prior["J"]-proposed["J"])/prior["J"] if key and historic else None,
             certificates=m["certs"],nominated=len(m.get("seeds_for_joint",[])),energy_error_J=err)
    folder=HERE/"entry_checks";folder.mkdir(exist_ok=True)
    (folder/(cid+".json")).write_text(json.dumps(row))
    print(cid,diag["status"],row["saving_pct"],flush=True)


def main():
    if sys.argv[1]!="--all":
        run(sys.argv[1]);return
    cases=[p.name[:-8] for p in sorted((PROJECT/"deadline_quota/results/four/bounded").glob("*.json.gz"))]
    cases+=["four_mix_3","four_mix_4","four_mix_8","D1_25","H2_25","heavy_3","ratio_8"]
    def worker(cid):
        subprocess.run([sys.executable,"-X","utf8",__file__,cid],check=True)
    with concurrent.futures.ThreadPoolExecutor(3) as ex:list(ex.map(worker,cases))
    rows=[json.loads((HERE/"entry_checks"/(cid+".json")).read_text()) for cid in cases]
    with (HERE/"entry_regression.csv").open("w",newline="") as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]),lineterminator="\n");w.writeheader();w.writerows(rows)


if __name__=="__main__":main()
