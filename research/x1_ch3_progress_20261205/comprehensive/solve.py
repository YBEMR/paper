"""Solve a two- or four-class JSON case with the published unified X1 entry."""
import argparse
import json
import os
import sys
from pathlib import Path

HERE=Path(__file__).resolve().parent


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case",type=Path)
    parser.add_argument("--out",type=Path,required=True)
    args=parser.parse_args()
    c=json.loads(args.case.read_text(encoding="utf8"))
    ambient=c.pop("ambient_C",35)
    limit=c.pop("limit_C",80)
    counts=c["counts"]
    if len(counts)<2 or len({len(row) for row in counts})!=1 or any(type(n)!=int or n<=0 for row in counts for n in row):
        parser.error("Expected consecutive scenes with equal class dimensions and positive integer rates")
    if ambient==35:
        c["limit_C"]=limit
        project=Path(os.environ.get("X1_MULTI_PROJECT",HERE.parent))
        sys.path.insert(0,str(project/"final_algorithm"))
        from algorithm import records,delivery
        try:
            result=delivery(next(records([c])))
        except RuntimeError as exc:
            if "infeasible" not in str(exc).lower():
                raise
            from capacity import witness
            from platform_x1 import px
            proof=witness(c,px.dur)
            if proof is None:
                raise
            result=dict(case=c,status="proven_infeasible",diagnosis=proof,plan=None)
    elif len(counts)==2 and len(counts[0])==2 and c["plant"].endswith("-E0"):
        from experiment import run
        result=run(c,"Proposed",ambient=ambient,limit=limit,include_plan=True,recover_hot=True)
        if "status" not in result:
            result["status"]="safe" if result["winner"] else ("invalid_history" if not result["history"]["safe"] else "no_safe_schedule_found")
    else:
        parser.error("Temperature sweeps are validated on two-scene, two-class E0 cases")
    from platform_x1 import cm
    args.out.write_text(json.dumps(result,default=cm.serial,allow_nan=False),encoding="utf8")


if __name__=="__main__":
    main()
