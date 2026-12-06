"""Verify published comparisons, exact case identities and the supported solver entry points."""
import argparse
import csv
import json
import subprocess
import sys
import tempfile
from pathlib import Path

HERE=Path(__file__).resolve().parent
PROJECT=HERE.parent


def rows(name):
    with (HERE/name).open(encoding="utf8",newline="") as stream:
        return list(csv.DictReader(stream))


def check():
    cases={r["tag"]:r for r in rows("conditions.csv")}
    assert len(cases)==127 and sum(r["panel"]=="formal" and r["status"]=="safe" for r in cases.values())==85
    pairs=rows("baseline_pairs.csv")
    for r in pairs:
        c=cases[r["tag"]]
        assert (r["jobs_hash"],r["winner"],r["status"])==(c["jobs_hash"],c["winner"],c["status"])
        if r["saving_pct"]:
            assert abs(float(r["saving_pct"])-100*(1-float(c["J"])/float(r["baseline_J"])))<1e-8
    controls=rows("factor_controls.csv")
    assert sum(r["kind"]=="rerun" for r in controls)==24
    assert len(rows("random_seeds.csv"))==57
    for r in rows("timing_runs.csv"):
        if r["first_safe_s"]:
            assert 0<=float(r["first_safe_s"])<=float(r["wall_s"])
        if r["batch"]=="release":
            tag,arm=r["tag"],r["arm"]
            if arm=="MixedPrefix": expected=cases[tag]["winner"]
            elif arm=="Random": expected=next(x["baseline_winner"] for x in rows("random_seeds.csv") if x["tag"]==tag and x["seed"]=="17")
            else: expected=next(x["baseline_winner"] for x in pairs if x["tag"]==tag and x["arm"]==arm)
            assert r["winner"]==expected,(tag,arm)
    return cases


def entry(cases):
    sys.path.insert(0,str(PROJECT))
    from final_algorithm import algorithm
    from compact import solve as compat
    assert compat.solve is algorithm.solve and compat.records is algorithm.records
    old={r["case"]:r for r in csv.DictReader((PROJECT/"synthesis/regression.csv").open())}
    inputs=[("D1_25","default"),("four_mix_8","alias"),("PHHI@49.6","default"),
            ("T1_4","default"),("tight","default"),("PHHI_None_40_80_Proposed_1","default"),
            ("four_shift7","default"),("D1_25","Adaptive")]
    checks=[]
    with tempfile.TemporaryDirectory() as temp:
        for tag,mode in inputs:
            f=PROJECT/("compact/solve.py" if mode=="alias" else "final_algorithm/algorithm.py")
            output=Path(temp)/"result.json"
            cmd=[sys.executable,"-X","utf8",str(f),"--case",tag,"--out",str(output)]
            cmd.extend(["--map-rule","Adaptive" if mode=="Adaptive" else "MixedPrefix"])
            subprocess.run(cmd,check=True)
            v=json.loads(output.read_bytes())
            r=old[tag] if mode=="Adaptive" else cases[tag]
            assert (v["winner"] or "")==r["winner"] and v["status"]==r["status"]
            assert v["jobs_hash"]==r["jobs_hash"]
            if v["winner"]:assert abs(v["certificate"]["J"]-float(r["J"]))<1e-7
            checks.append(dict(tag=tag,entry=f.relative_to(PROJECT).as_posix(),option=mode,status=v["status"],winner=v["winner"]))
    with (HERE/"entry_checks.csv").open("w",newline="") as f:
        w=csv.DictWriter(f,fieldnames=checks[0].keys(),lineterminator="\n");w.writeheader();w.writerows(checks)


if __name__=="__main__":
    parser=argparse.ArgumentParser();parser.add_argument("--entry",action="store_true")
    c=check()
    if parser.parse_args().entry:entry(c)
    print("Verified condition, baseline, factor and timing records.")
