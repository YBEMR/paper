"""Independent ledger, bound and comparison verification."""
from collections import Counter
import csv
import os

import numpy as np
from numba import njit

from base import C, HERE, NODES, R, cert, frozen, period, per_second_switches, read, table, write
from mixed import rebuild
from verify import reference_dp_gate


def lines(name):
    with (HERE/name).open(encoding="utf-8",newline="") as src:
        return list(csv.DictReader(src))


@njit
def enumerated_counts(a,b,n):
    """Independently fit the last integer path count using every constraint row."""
    coeff=a[:,4]-a[:,3]
    for da in range(n+1):
        for db in range(n+1):
            const=a[:,0]*(n-da)+a[:,2]*da+a[:,3]*(n-db)+a[:,5]*db
            # First rule out DLA capacity independently of either GPU count.
            if const[3]>b[3]+1e-9:
                continue
            for ha in range(n-da+1):
                lo,hi=0,n-db
                for i in range(len(b)):
                    remaining=b[i]-const[i]-(a[i,1]-a[i,0])*ha
                    if coeff[i]>1e-12:
                        hi=min(hi,int(np.floor((remaining+1e-9)/coeff[i])))
                    elif coeff[i]<-1e-12:
                        lo=max(lo,int(np.ceil((remaining+1e-9)/coeff[i])))
                    elif remaining < -1e-9:
                        hi=-1
                    if lo>hi:
                        break
                if lo<=hi:
                    return True
    return False

def checks(physics,prefix=""):
    fixed=lines("fixed_exact.csv")
    bounds=read("integer_relaxation.json")
    records=lines(prefix+"mixed_results.csv")
    pool=read(prefix+"scored_pool.json.gz")
    budget=read(prefix+"budget.json")
    maxima=Counter()
    for r in fixed:
        status=r["status"]
        if status=="excluded_by_prior_upper":
            assert float(r["rate"])>float(r["original_upper_rps"])
        else:
            assert int(r["timing_pass"])==sum(int(r[x]) for x in
                                            ("event_walks","pruned_mean","pruned_energy"))
        if status=="feasible":
            maxima[r["model"]]=max(maxima[r["model"]],int(r["rate"]))
    assert all(maxima[m]==468 for m in physics if m.endswith("_B"))
    count_checks=[]
    for row in bounds:
        if row["status"]!="integer_optimal":
            continue
        a,b=np.array(row["A"]),np.array(row["b"])
        n=np.array(row["int_counts"])
        assert np.all(a@n<=b+1e-7)
        if row["rate"] is None:
            dual=np.array(row["lp_nonnegative_dual"])
            assert np.all(dual>=0) and np.all(a.T@dual>=1-1e-10)
            assert abs(b@dual/row["seconds"]-row["relaxed_service_upper_rps"])<1e-7
            if row["seconds"]==1:
                first=int(n.sum())+2
                if first<=b@dual+1e-8:
                    tested=[]
                    for next_rate in range(first,int(np.floor(b@dual+1e-8))+1,2):
                        assert not enumerated_counts(a,b,next_rate//2)
                        tested.append(next_rate)
                    count_checks.append({"model":row["model"],"mode":row["mode"],
                                         "integer_exclusions":tested})
        if row["mode"]=="mixed":
            assert sum(n[[0,3]])>=1 and sum(n[[1,4]])>=1
    by_key={(r["model"],r["rate"],r["seconds"],r["seed"]):r for r in pool}
    independently_replayed=set()
    effort=[]
    for r in records:
        group=by_key[r["model"],int(r["rate"]),int(r["seconds"]),int(r["seed"])]
        cap=np.inf if r["cap_per_s"]=="unrestricted" else int(r["cap_per_s"])
        candidates=[x for x in group["evaluated"] if max(x["switch_by_second"])<=cap]
        assert len(candidates)==int(r["candidates"])
        if not r.get("digest"):
            assert not any(group["certified"].get(x["digest"],{}).get("status")=="safe"
                           for x in candidates) or r["method"]!="Mixed-Thermal"
            continue
        key=r["digest"]
        choice=next(x for x in candidates if x["digest"]==key)
        method=r["method"]
        field="reference_J" if method=="Mixed-Ref" else "full_J"
        if method!="Mixed-Thermal":
            assert choice==min(candidates,key=lambda x:(x[field],x["digest"]))
        else:
            passed=group["certified"]
            earlier=[x for x in candidates if (x["full_J"],x["digest"])<(choice["full_J"],key)]
            pending=0
            for x in earlier:
                if x["mean_lower_C"]<=80+1e-8:
                    status=passed.get(x["digest"],{}).get("status")
                    if status in (None,"unresolved"):
                        pending+=1
                    elif status!="hot":
                        raise ValueError("Missed lower-energy safe candidate")
            if r["optimality"]=="exact_retained_menu":
                assert pending==0
            if (r["seconds"],r["seed"])==("1","0"):
                effort.append({"model":r["model"],"rate":r["rate"],"cap_per_s":r["cap_per_s"],
                               "until_safe_pure_energy_order":len(earlier)+1,
                               "until_safe_mean_screen":sum(x["mean_lower_C"]<=80+1e-8 for x in earlier)+1,
                               "mean_excluded_before_safe":sum(x["mean_lower_C"]>80+1e-8 for x in earlier)})
        if (r["model"],key) in independently_replayed:
            continue
        p=physics[r["model"]]
        plan=rebuild(int(r["rate"]),choice)
        certified=period(p,plan)
        assert abs(float(r["full_J"])-certified.full_J)<1e-7
        assert per_second_switches(plan)==choice["switch_by_second"]
        event_t,watts,modes=plan.events
        states=p.walk(plan.events,certified.steady,True)[-1]
        for i in (0,len(modes)//2,len(modes)-1):
            nxt=p.independent(modes[i],states[i],watts[i],event_t[i+1]-event_t[i])
            np.testing.assert_allclose(nxt,states[i+1],atol=1e-8,rtol=0)
        assert cert(certified)["status"]==r["status"]
        independently_replayed.add((r["model"],key))
    # Both interrupted single-thread diagnostic processes ran inside this
    # measured wall window, with independent CPU upper bounds per process.
    reserve=2*read("execution_qc.json")["interrupted_empirical_upper_wall_s"]
    formal=float(budget["attributed_single_core_s"])
    assert formal+reserve<=7200
    assert max(float(r["proposal_and_period_cpu_s"])+float(r["attributed_cert_cpu_s"])
               for r in records)<=60.+.1
    report={"fixed_cells":len(fixed),"fixed_capacity_witness_rps":maxima,
            "analytic_cells":len(bounds),"independent_integer_checks":count_checks,"policy_rows":len(records),
            "independently_replayed_model_and_plans":len(independently_replayed),
            "closed_gpu_dp_gates":reference_dp_gate(),
            "formal_attributed_single_core_s":formal,"interrupted_validation_upper_s":reserve,
            "strict_combined_accounting_upper_s":formal+reserve}
    table("search_efficiency.csv",effort or [{"status":"no_safe_witness_for_probe"}])
    write("verification.json",report)
    print("verified",len(records),len(independently_replayed),flush=True)


if __name__=="__main__":
    p,_,_=frozen()
    checks(p,os.environ.get("XAVIER_MIXED_PREFIX",""))
