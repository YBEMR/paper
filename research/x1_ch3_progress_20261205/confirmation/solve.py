"""Run the confirmed parameter profile through the published MixedPrefix solver."""
import argparse
from contextlib import ExitStack
import json
import subprocess
import sys
from pathlib import Path

from study_params import HERE,configure,study


def solve(case):
    """Solve in a fresh worker so electrical profiles cannot contaminate each other."""
    command=[sys.executable,"-X","utf8",__file__,"--worker"]
    proc=subprocess.run(command,input=json.dumps(case),capture_output=True,encoding="utf8",check=True)
    return json.loads(proc.stdout)


def solve_one(case):
    from synthesis.worker import algorithm
    settings=json.loads((HERE/"final_config.json").read_bytes())["configuration"]
    with ExitStack() as stack:
        configure(settings,stack,None)
        return algorithm.solve_one(case,map_rule="MixedPrefix")


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    inputs=parser.add_mutually_exclusive_group(required=True)
    inputs.add_argument("--case")
    inputs.add_argument("--config",type=Path)
    inputs.add_argument("--worker",action="store_true",help=argparse.SUPPRESS)
    parser.add_argument("--out",type=Path)
    args=parser.parse_args()
    if args.worker:
        case=json.load(sys.stdin)
    elif args.config:
        case=json.loads(args.config.read_bytes())
    else:
        try:
            case=study.condition(args.case)
        except (ValueError,KeyError):
            parser.error("Unknown case ID or temperature limit")
    result=solve_one(case)
    from synthesis.worker import x
    encoded=json.dumps(result,default=x.cm.serial,allow_nan=False)
    if args.out:
        args.out.write_bytes(encoded.encode())
    else:
        print(encoded)


if __name__=="__main__":
    main()
