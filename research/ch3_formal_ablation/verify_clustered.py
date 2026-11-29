"""Exhaustively check the two assignment functions on the registered request order."""
import argparse
import ast
import csv
import hashlib
import json
from pathlib import Path
import time

import numpy as np
from ablation_switches import clustered


HERE=Path(__file__).resolve().parent


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("mechanism",type=Path,help="frozen m1_transient_thermal_quota_20261126/mechanism.py")
    args=parser.parse_args()
    tick=time.perf_counter()
    cpu=time.process_time()
    source=args.mechanism.read_bytes()
    expected=json.loads((HERE/"config/interventions.json").read_bytes())["source"]["extension"]["file_sha256"]
    assert hashlib.sha256(source).hexdigest()==expected
    cls=next(n for n in ast.parse(source).body if isinstance(n,ast.ClassDef) and n.name=="Case")
    fn=next(n for n in cls.body if isinstance(n,ast.FunctionDef) and n.name=="extension")
    fn.decorator_list=[]
    scope=dict(np=np)
    exec(compile(ast.Module(body=[fn],type_ignores=[]),str(args.mechanism),"exec"),scope)
    native=scope["extension"]
    sequences={}
    with (HERE/"inputs/requests.csv").open(encoding="utf8",newline="") as f:
        for item in csv.DictReader(f):
            path=HERE.parents[1]/item["path"]
            assert hashlib.sha256(path.read_bytes()).hexdigest()==item["sha256"]
            with path.open(encoding="utf8",newline="") as stream:
                rows=list(csv.DictReader(stream))
            assert [int(r["request"]) for r in rows]==list(range(len(rows)))
            assert [int(r["release_tick"]) for r in rows]==sorted(int(r["release_tick"]) for r in rows)
            for window in range(len(item["scenes"])):
                kinds=tuple(r["kind"] for r in rows if int(r["release_tick"])//10000==window)
                assert kinds and all(k in ("A","B") for k in kinds)
                sequences.setdefault(kinds,[]).append(f"{item['case']}/{window+1}")
    checks=[]
    for seq,windows in sequences.items():
        types=np.asarray([k=="B" for k in seq],np.uint8)
        positions=[np.flatnonzero(types==i) for i in (0,1)]
        a,b=map(len,positions)
        tested=changed=0
        first=None
        for g in range(10):
            for n in range(3):
                for x in range(a+1):
                    for y in range(b+1):
                        ref=np.frombuffer(native(types,a,b,g,n,x,y),np.uint8)
                        alt=np.frombuffer(clustered(types,a,b,g,n,x,y),np.uint8)
                        for indices,quota in zip(positions,(x,y)):
                            assert np.count_nonzero(ref[indices]==10+n)==quota
                            assert np.count_nonzero(ref[indices]==g)==len(indices)-quota
                            assert np.all(alt[indices[:quota]]==10+n)
                            assert np.all(alt[indices[quota:]]==g)
                        tested+=1
                        if not np.array_equal(ref,alt):
                            changed+=1
                            if first is None:
                                first=dict(g=g,n=n,x=x,y=y,native_npu=np.flatnonzero(ref==10+n).tolist(),
                                           clustered_npu=np.flatnonzero(alt==10+n).tolist())
        checks.append(dict(windows=windows,A=a,B=b,tests=tested,position_changes=changed,example=first))
    report=dict(passed=True,mechanism_sha256=expected,physical_solver_calls=0,checks=checks,
                windows=sum(len(row["windows"]) for row in checks),cpu_s=time.process_time()-cpu,
                wall_s=time.perf_counter()-tick)
    assert report["windows"]==138
    (HERE/"config/clustered_assignment.json").write_text(json.dumps(report,indent=2)+"\n",encoding="utf8")
    print(report["windows"],sum(r["tests"] for r in checks),sum(r["position_changes"] for r in checks))


if __name__=="__main__":
    main()

