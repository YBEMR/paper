"""Execute registered conditions, isolating Numba's frozen electrical arrays."""
import argparse
import gc
import json
import subprocess
import sys
from pathlib import Path
HERE=Path(__file__).resolve().parent
def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--ids",nargs="+")
    parser.add_argument("--worker",action="store_true")
    args=parser.parse_args()
    design=json.loads((HERE/"design.json").read_text())
    cases=[c for c in design["cases"] if args.ids is None or c["id"] in args.ids]
    if args.ids and len(cases)!=len(set(args.ids)):raise ValueError("Unknown case ID")
    groups=sorted({c["plant"].split("-")[-1] for c in cases})
    if not args.worker:
        for name in groups:
            ids=[c["id"] for c in cases if c["plant"].endswith("-"+name)]
            subprocess.run([sys.executable,"-X","utf8","-u",__file__,"--worker","--ids",*ids],check=True)
        return
    if len(groups)!=1:raise ValueError("One electrical profile per worker")
    from formal import solve_case,store_case,ROOT
    for case in cases:
        r=solve_case(case,design["methods"])
        if case["suite"]=="regression":
            old=json.loads((ROOT.parent/"integrated_evaluation"/"results"/(case["parent_id"]+".json")).read_text())
            for arm in ["Zhou-based","Li-based","CAuWS-based","Niknafs-based","Reference-rank","Proposed","Proposed-no-joint"]:
                a=old["arms"]["Reference" if arm=="Reference-rank" else arm]
                win=r["methods"][arm]["winner"]
                assert bool(win)==a["safe"]
                if win:assert win==a["id"] and abs(r["certificates"][win]["J"]-a["J"])<1e-7,(case["id"],arm)
        store_case(case["id"],r)
        print(case["id"],"history",r["history"]["safe"],"safe arms",sum(bool(z["winner"]) for z in r["methods"].values()),flush=True)
        del r
        gc.collect()
if __name__=="__main__":main()
