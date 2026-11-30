"""Restore a retained improvement and regenerate its trajectory without invoking a solver."""
import argparse
import json
import os
from pathlib import Path
import sys
import tarfile
import numpy as np

from analyze import OUT, REG
from formal_data import read, digest


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("case",choices=REG)
    p.add_argument("arm")
    p.add_argument("repeat",type=int,choices=(1,2,3))
    p.add_argument("destination",type=Path)
    p.add_argument("--step",type=int,default=-1)
    args=p.parse_args()
    case=REG[args.case]
    rows=[r for r in read("steps") if (r["case"],r["arm"],int(r["rep"]))==(args.case,args.arm,args.repeat)]
    row=rows[args.step]
    key=row["plan"]
    cn="certificates/"+row["certificate_sha256"]+".json"
    with tarfile.open(OUT/"evidence"/(args.case+".tar.gz"),"r:gz") as arc:
        plan=arc.extractfile(f"plans/{key}.json").read()
        cert=arc.extractfile(cn).read()
        assert digest(plan.strip())==key and digest(cert)==row["certificate_sha256"]
        names=arc.getnames()
        trace=f"traces/{key}.npz"
        raw=arc.extractfile(trace).read() if trace in names else None
    dest=args.destination
    dest.mkdir(parents=True,exist_ok=False)
    (dest/"plan.json").write_bytes(plan)
    (dest/"certificate.json").write_bytes(cert)
    if raw:
        (dest/"trace.npz").write_bytes(raw)
    else:
        p1=Path(os.environ["FAST_SCRATCH"])/"nt/research/m1_transient_thermal_quota_20261126/frozen/p1"
        sys.path.insert(0,str(p1))
        import heat
        import model
        cfg=json.loads(plan)
        case_name=cfg["case"]
        model.CFG["instances"][case_name]=[list(case["word"]),1,35,1]
        problem=model.Problem(case_name)
        physical=heat.evaluate(problem,(cfg["rows"],{tuple(v) for v in cfg["low"]}),cert=True,trace=True)
        expected=json.loads(cert)["metrics"]
        assert physical["status"]==expected["status"] and abs(physical["E_J"]-expected["E_J"])<1e-8
        np.savez_compressed(dest/"trace.npz",events=np.asarray(physical["events"]))
    print(dest)


if __name__=="__main__":
    main()
