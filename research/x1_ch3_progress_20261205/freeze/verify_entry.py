"""Check the default and reference production entries against frozen evidence."""
import csv
import json
from pathlib import Path
import subprocess
from concurrent.futures import ThreadPoolExecutor
import sys
import tempfile

HERE=Path(__file__).resolve().parent
PROJECT=HERE.parent
sys.path.insert(0,str(PROJECT))
from final_algorithm import algorithm

CASES = (
    ("PLLI","api"), ("heavy_8","default"), ("four_mix_8","default"),
    ("PHLI@48.32","default"), ("PHHI@49.6","default"), ("T1_4","default"), ("tight","default"),
    ("PHHI_None_40_80_Proposed_1","default"), ("PLLI","reference"), ("four_mix_8","reference"),
)


def table(p):
    with p.open(encoding="utf8",newline="") as f:
        return {r["tag"]:r for r in csv.DictReader(f)}


def audit():
    profile=json.loads((PROJECT/"final_algorithm/frozen_profile.json").read_bytes())
    assert algorithm.OFFICIAL_RULE==profile["map_rule"]
    final=table(HERE/"conditions.csv")
    original=table(PROJECT/"release/conditions.csv")
    cap=table(PROJECT/"confirmation/check384_regression.csv")
    def one(item):
        tag,mode=item
        if mode=="api":
            case=algorithm.registered_cases()[tag]
            v=algorithm.solve(case)
        else:
            with tempfile.TemporaryDirectory() as temp:
                path=Path(temp)/"run.json"
                command=[sys.executable,"-X","utf8",str(PROJECT/"final_algorithm/algorithm.py"),"--case",tag,"--out",str(path)]
                if mode=="reference":
                    command.extend(["--map-rule",profile["reference_map_rule"]])
                subprocess.run(command,check=True)
                v=json.loads(path.read_bytes())
        expected=(original if mode=="reference" else final)[tag]
        assert(expected["winner"]==((v["winner"]) or "") and expected["status"]==v["status"]
               and expected["jobs_hash"]==v["jobs_hash"]),(tag,mode)
        m=v.get("search") or {}
        n=m.get("screen_attempts",m.get("attempts",0))
        maximum=profile["reference_checks"] if mode=="reference" else profile["max_checks"]
        assert n<=maximum and m.get("certs",0)<=24,(tag,mode,n)
        if expected["winner"]:
            c=v["certificate"]
            assert abs(c["J"]-float(expected["J"]))<1e-7
            assert abs(c["upper"]-float(expected["upper_C"]))<1e-7
        if mode!="reference" and expected.get("screen_checks"):
            assert n==int(expected["screen_checks"])
        if mode=="reference" and tag=="PLLI":
            assert n==int(cap[tag]["baseline_attempts"]) and n>profile["max_checks"]
        print(tag,mode,n,v["status"],flush=True)
        return dict(tag=tag,entry=mode,configured_checks=maximum,checks=n,status=v["status"],
                    jobs_hash=v["jobs_hash"],winner=v["winner"],route=m.get("route"))
    with ThreadPoolExecutor(3) as pool:
        rows=list(pool.map(one,CASES))
    with (HERE/"entry_checks.csv").open("w",encoding="utf8",newline="") as f:
        w=csv.DictWriter(f,fieldnames=rows[0],lineterminator="\n");w.writeheader();w.writerows(rows)


if __name__=="__main__":
    audit()
