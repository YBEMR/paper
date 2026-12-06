"""Standalone entry point for the frozen Chapter 3 method."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
HERE=Path(__file__).resolve().parent

def solve(case):
    """Run Proposed in a fresh electrical-profile process and return its safe schedule."""
    proc=subprocess.run([sys.executable,"-X","utf8",__file__,"--worker"],
                        input=json.dumps(case),capture_output=True,encoding="utf8")
    if proc.returncode:raise RuntimeError(proc.stderr)
    return json.loads(proc.stdout)

def main():
    parser=argparse.ArgumentParser()
    group=parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--worker",action="store_true")
    group.add_argument("--case",help="Registered condition ID")
    group.add_argument("--config",type=Path,help="JSON condition with the design.json case format")
    parser.add_argument("--out",type=Path)
    args=parser.parse_args()
    if args.worker:
        from formal import solve_case,x
        r=solve_case(json.load(sys.stdin))
        winner=r["methods"].get("Proposed",{}).get("winner")
        res=dict(case=r["case"],jobs_hash=r["jobs_hash"],history=r["history"],safe=bool(winner),
                 winner=winner,certificate=r["certificates"].get(winner),plan=r["plans"].get(winner),
                 methods=r["methods"].get("Proposed"))
        print(json.dumps(res,default=x.cm.serial,allow_nan=False))
        return
    if args.config:
        case=json.loads(args.config.read_text(encoding="utf8"))
    else:
        cases=json.loads((HERE/"design.json").read_text())["cases"]
        case=next((c for c in cases if c["id"]==args.case),None)
        if case is None:parser.error("Unknown registered case")
    encoded=json.dumps(solve(case),ensure_ascii=False,allow_nan=False)
    if args.out:args.out.write_text(encoded,encoding="utf8")
    else:print(encoded)
if __name__=="__main__":main()
