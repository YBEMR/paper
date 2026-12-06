"""Run missing studies. Read matching published receipts before scheduling repetitions."""
import argparse
import csv
import json
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE=Path(__file__).resolve().parent
CFG=json.loads((HERE/"design.json").read_bytes())


def run(job):
    case,arm,rep,*limits=job
    cap=limits[0] if limits else 80
    dest=HERE/("samples" if rep else "receipts")/f"{case}_{arm}_{cap:g}_{rep}.json.gz"
    if dest.exists():return
    cmd=[sys.executable,"-X","utf8",str(HERE/"worker.py"),case,arm,"--limit",str(cap)]
    if rep:cmd+=["--timing",str(rep)]
    subprocess.run(cmd,check=True)


def studies():
    yield "four_mix_4","Adaptive",0
    with (HERE.parent/"mapspace/flows.csv").open() as f:
        existing={(r["case"],r["arm"]) for r in csv.DictReader(f)}
    for family in ("alternate","ratio","hot","four_mix"):
        for length in (3,4,8):
            case=f"{family}_{length}"
            if (case,"MapShared") not in existing:yield case,"Adaptive",0
    for case in CFG["holdouts"]:
        for arm in ("Adaptive","Parent"):yield case,arm,0
    for case in CFG["ablation_cases"]:
        for arm in ("NoLink","NoSpread","NoLinkSpread","NoPotential","RecipePool"):
            equivalent={"NoLink":"MapSpread","NoLinkSpread":"MapPotential"}.get(arm)
            if (case,equivalent) not in existing:yield case,arm,0


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("stage",choices=["energy","timing"])
    args=parser.parse_args()
    if args.stage=="energy":
        with ThreadPoolExecutor(3) as pool:list(pool.map(run,studies()))
    else:
        for rep in range(1,CFG["timing_reps"]+1):
            for ix,case in enumerate(CFG["timing_cases"]):
                arms=CFG["timing_arms"]+CFG["timing_extra"].get(case,[])
                offset=(rep-1+ix)*3 % len(arms)
                for arm in arms[offset:]+arms[:offset]:run((case,arm,rep))
            heat=CFG["timing_thermal"]
            for arm in heat["arms"][::1 if rep%2 else -1]:run((heat["case"],arm,rep,heat["limit_C"]))
