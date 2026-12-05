"""Recheck bounds and schedules against the archived witnesses."""
import csv
from itertools import product

import numpy as np
from scipy.optimize import linprog

from core import (BASE, DEMAND_A, HERE, NODES, Q, REG, RESOURCE, R, TOTAL,
                  Cycle, counts, describe, frozen, peak, periodic, plan, read, upper, write)


def dual_proofs(physics):
    reports=[]
    for mix,(m,p) in product(REG["A_shares_pct"], [("compute",None),*physics.items()]):
        mat = RESOURCE
        rhs = np.ones(4)
        if p is not None:
            basis = np.linalg.solve(p.net.k,np.eye(8))[NODES]
            assert basis.min()>=-1e-12
            mat = np.vstack((mat,basis@Q))
            rhs=np.r_[rhs,R.LIMIT[NODES]-R.TEMP-basis@BASE]
        share = DEMAND_A - mix/100*TOTAL
        mat = np.vstack((mat,share,-share))
        rhs = np.r_[rhs,.5,.5]
        result=linprog(-TOTAL,A_ub=mat,b_ub=rhs,method="highs")
        assert result.success
        dual=np.maximum(0,-result.ineqlin.marginals)
        deficit=max(0,(TOTAL-mat.T@dual).max())
        dual[0]+=(deficit+1e-11)/min(mat[0])
        value=rhs@dual
        assert (mat.T@dual >= TOTAL).all()
        np.testing.assert_allclose(value,upper(mix/100,p),rtol=0,atol=1e-6)
        reports.append({"model":m,"A_pct":mix,"A":mat.tolist(),"b":rhs.tolist(),
                        "primal_rates":result.x.tolist(),"dual":dual.tolist(),
                        "dual_bound_rps":value,"minimum_dual_slack":min(mat.T@dual-TOTAL)})
    write("upper_bound_proofs.json",reports)


def validate(physics, source_histories):
    candidate_rows=read("candidates.json.gz")
    histories=read("finite_histories.json.gz")
    scenarios=read("scenario_paths.json.gz")
    picks=read("capacity.json")
    with (HERE/"grid.csv").open(newline="",encoding="utf-8") as inp:
        grid=list(csv.DictReader(inp))
    with (HERE/"scenarios.csv").open(newline="",encoding="utf-8") as inp:
        policies=list(csv.DictReader(inp))
    unique = {(r["A_pct"],r["rate"],r["deadline_ms"],r["model"],r["f"],r["A_DLA"],r["B_DLA"])
              for r in candidate_rows}
    assert len(unique)==len(candidate_rows)
    assert len(grid)==len({tuple(r[k] for k in ("A_pct","rate","deadline_ms","model","f"))
                           for r in grid})
    assert sum(int(r["reps"]) for r in grid)==len(candidate_rows)
    for cap in picks:
        def same(r):
            return (r["model"],r["A_pct"],r["deadline_ms"])==(cap["model"],cap["A_pct"],cap["deadline_ms"])
        seen=[r for r in candidate_rows if same(r) and r["period_status"]=="safe"]
        sample=max(seen,key=lambda r:r["rate"])
        assert sample["rate"]==cap["steady_witness_rps"]
        f=sample["f"]
        p,_=plan(counts(sample["rate"],cap["A_pct"]),(f,sample["A_DLA"],sample["B_DLA"]),f)
        assert p.digest==sample["plan_sha256"]
        model = physics[cap["model"]]
        fixed,cert=periodic(Cycle(model,p))
        h0=source_histories[cap["model"]]["H0"]
        first,delay=plan(counts(sample["rate"],cap["A_pct"]),(f,sample["A_DLA"],sample["B_DLA"]),h0["clock"])
        assert first is not None and delay<=cap["deadline_ms"]+1e-9
        entry=describe(Cycle(model,first),np.asarray(h0["temperature_C"])-R.TEMP)
        assert entry["status"]=="safe"
        assert np.all(np.asarray(entry["end_C"])-R.TEMP <= fixed-1e-8)
        assert cert["status"]=="safe"
        np.testing.assert_allclose(peak(cert),sample["peak_high_C"],atol=1e-8,rtol=0)
        assert cap["steady_witness_rps"]<=cap["thermal_upper_rps"]+1e-8
        for h,value in cap["finite_witness_rps"].items():
            assert value==max(r["rate"] for r in histories
                              if same(r) and r["history"]==h and r["finite_status"]=="safe")
    seen_policy = 0
    for policy in policies:
        key = ("model","order","history","high_rps")
        rows=[r for r in scenarios if all(str(r[k])==policy[k] for k in key)]
        assert len(rows)==int(policy["menu_paths"])
        assert sum(r["status"]=="safe" for r in rows)==int(policy["finite_safe"])
        assert sum(r["status"]=="safe" and r["continuation"]=="safe" for r in rows)==int(policy["long_safe"])
        if not policy["path"]:
            continue
        r=next(r for r in rows if "-".join(map(str,r["path"]))==policy["path"])
        assert abs(r["full_J"]-float(policy["full_J"]))<1e-8
        if policy["method"]=="global_thermal":
            assert r["status"]=="safe" and r["full_J"]==min(x["full_J"] for x in rows if x["status"]=="safe")
        elif policy["method"]=="global_ordinary":
            assert r["full_J"]==min(x["full_J"] for x in rows)
        elif policy["method"]=="global_thermal_long":
            assert r["status"]==r["continuation"]=="safe"
            assert r["full_J"]==min(x["full_J"] for x in rows if x["status"]==x["continuation"]=="safe")
        seen_policy+=1
        for a,b in zip(r["scenes"],r["scenes"][1:]):
            assert a["end_C"]==b["start_C"] and a["action"][0]==b["clock_in"]
    write("verification.json",{"grid_rows":len(grid),"periodic_certificates":len(candidate_rows),
          "finite_certificates":len(histories),"scenario_paths":len(scenarios),"scenario_policy_rows":len(policies),
          "scenario_policy_witnesses":seen_policy,"replayed_capacity_witnesses":len(picks),
          "validated_upper_bound_duals":21})


if __name__=="__main__":
    p,h,_=frozen()
    dual_proofs(p)
    validate(p,h)
