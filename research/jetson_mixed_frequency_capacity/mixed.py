"""Paired finite-menu comparison with a hard, shared compute accounting."""
from collections import defaultdict
import csv
import time
import os

import numpy as np

from base import (CAPS, C, HERE, R, REG, build, cert, expand, frozen, ongoing,
                  period, read, route_counts, table, write)
from dp import run_closed, run_original
from proposals import mapping, route_library, supers

METHODS=("Mixed-Ref","Mixed-Energy","Mixed-Thermal")
BUDGET=60.
CAP_LABELS={2:"2",4:"4",8:"8",None:"unrestricted"}


def rebuild(rate,row,initial=None):
    plan=build(rate,row["quota"],[expand(code) for code in row["routes"]],initial)
    if initial is None:
        assert plan is not None and plan.digest==row["digest"]
    return plan


def score_library(name,physics,rate,seconds,seed,rows,proposal_cpu):
    p=physics[name]
    t0=time.thread_time()
    selected=[]
    finished=True
    for r in rows:
        if time.thread_time()-t0+proposal_cpu>=51.:
            finished=False
            break
        plan=rebuild(rate,r)
        item=period(p,plan)
        mean=ongoing(p,plan)
        slack=plan.slack*R.TICK*1000
        selected.append(r | {"full_J":item.full_J,"mean_lower_C":mean,"slack_ms":slack,
                              "feedback_J":item.full_J-r["reference_J"],
                              "counts":route_counts(plan).tolist()})
    used=time.thread_time()-t0+proposal_cpu
    threshold=used>=BUDGET
    proofs={}
    checked=defaultdict(int)
    elapsed=defaultdict(float)

    def exact(r,method):
        if r["digest"] not in proofs:
            started=time.thread_time()
            item=period(p,rebuild(rate,r))
            result=cert(item)
            assert abs(result["full_J"]-r["full_J"])<1e-7
            assert result["peak_lo_C"]+1e-7>=r["mean_lower_C"]
            proofs[r["digest"]]=result | {"steady_C":(item.steady+R.TEMP).tolist(),
                                         "rho":item.rho}
            timings[r["digest"]]=time.thread_time()-started
        elapsed[method]+=timings[r["digest"]]
        checked[method]+=1
        return proofs[r["digest"]]

    timings={}
    compare, samples = [], {}
    for cap in CAPS:
        limit=cap if cap is not None else np.inf
        eligible=[r for r in selected if max(r["switch_by_second"])<=limit]
        warm_sorted=sorted(eligible,key=lambda x:(x["full_J"],x["digest"]))
        chosen={}
        for method,key in zip(METHODS[:2],["reference_J","full_J"]):
            choice=min(eligible,key=lambda x:(x[key],x["digest"]),default=None)
            proof=exact(choice,method) if choice else None
            chosen[method]=(choice,proof,False,0,0,None)
        rejected=unresolved=0
        proof=None
        first_safe=None
        safe_mixed=None
        first_safe_cpu=None
        for candidate in warm_sorted:
            if used+elapsed["Mixed-Thermal"]>=BUDGET:
                threshold=True
                break
            if candidate["mean_lower_C"]>80+1e-8:
                rejected+=1
                continue
            result=exact(candidate,"Mixed-Thermal")
            if result["status"]=="safe":
                if first_safe is None:
                    first_safe=candidate
                    first_safe_cpu=used+elapsed["Mixed-Thermal"]
                if candidate["switches"]:
                    safe_mixed=candidate
                    break
            else:
                unresolved+=result["status"]=="unresolved"
        if first_safe:
            proof=proofs[first_safe["digest"]]
        chosen["Mixed-Thermal"]=(first_safe,proof,threshold or unresolved>0,
                                 rejected,unresolved,first_safe_cpu)
        ident={"model":name,"rate":rate,"seconds":seconds,"seed":seed,"cap_per_s":CAP_LABELS[cap]}
        for method,(candidate,proof,incomplete,skipped,unknown,first) in chosen.items():
            optimum = ("certified_incumbent" if candidate and (not finished or incomplete)
                       else "exact_retained_menu" if candidate
                       else "no_safe_retained_candidate" if finished and not incomplete
                       else "search_unresolved")
            if not candidate and method!="Mixed-Thermal" and finished:
                optimum="no_timing_legal_retained_candidate"
            data=ident | {"method":method,"candidates":len(eligible),"optimality":optimum,
                         "status":proof["status"] if proof else None,
                         "grouping_mixed":bool(candidate and candidate["switches"]),
                         "mixed_safe_exists":None if method!="Mixed-Thermal" else bool(safe_mixed),
                         "budget_limit_s":BUDGET,"proposal_and_period_cpu_s":used,
                         "attributed_cert_cpu_s":elapsed[method],"cert_calls_cumulative":checked[method],
                         "first_safe_cpu_s":first,"mean_rejections":skipped,"unresolved":unknown}
            if candidate:
                data |= {k:candidate[k] for k in ("digest","reference_J","full_J","switches","feedback_J",
                                                 "slack_ms","counts","mean_lower_C","switch_by_second")}
                data |= {k:proof[k] for k in ("peak_lo_C","peak_hi_C")}
                samples[candidate["digest"]]=(candidate,proof)
            if safe_mixed:
                samples[safe_mixed["digest"]]=(safe_mixed,proofs[safe_mixed["digest"]])
                if method=="Mixed-Thermal":
                    data["separate_mixed_safe_sha"]=safe_mixed["digest"]
            compare.append(data)
    evidence={"model":name,"rate":rate,"seconds":seconds,"seed":seed,"finished":finished,
              "evaluated":selected,"certified":proofs}
    witnesses=[a|b|{"model":name,"rate":rate,"seconds":seconds,"seed":seed} for a,b in samples.values()]
    return compare,witnesses,evidence


def practice():
    # Compile exact states without charging one method for shared tool setup.
    from base import frequency
    frequency.gate()
    j,w,_=mapping(470,(235,10))
    run_original(j,w,0,0)
    run_closed(j,w,0,2)


def campaign(physics,prefix="",resume=False):
    raw=read("integer_relaxation.json")
    upper = {m:C.upper(.5,p) for m,p in physics.items()}
    tighter={}
    for r in raw:
        if r["rate"] is None and r.get("integer_service_upper_rps") is not None:
            key=(r["model"],r["seconds"])
            tighter[key]=max(tighter.get(key,0),r["integer_service_upper_rps"])
    shares,details,choices,skips,pools=[],[],[],[],[]
    used=0.
    completed=set()
    if resume:
        def load_rows(name):
            path=HERE/(prefix+name)
            with path.open(encoding="utf-8",newline="") as src:
                return list(csv.DictReader(src))
        details=load_rows("mixed_results.csv")
        completed={int(r["rate"]) for r in details}
        skips=load_rows("excluded.csv")
        choices=read(prefix+"mixed_witnesses.json.gz")
        shares=read(prefix+"proposal_audit.json.gz")
        pools=read(prefix+"scored_pool.json.gz")
        used=read(prefix+"budget.json")["attributed_single_core_s"]
    for rate in REG["mixed_rates"]:
        if rate in completed:
            continue
        one,log=route_library(rate,physics,0)
        shares.append(log)
        fo=log["thread_cpu_s"]
        assert fo<51,fo
        repeats=[]
        for seconds in REG["periods_s"]:
            eligible=[]
            for m,p in physics.items():
                bound=tighter[m,seconds]
                if rate>min(bound,upper[m])+1e-8:
                    skips.append({"model":m,"rate":rate,"seconds":seconds,"previous_upper":upper[m],
                                  "strong_integer_upper":bound,"status":"excluded_by_upper"})
                else:
                    eligible.append(m)
            if not eligible:
                continue
            pool,slog=(one,log) if seconds==1 else supers(rate,one,seconds,0)
            if seconds>1:
                shares.append(slog)
            proposal=slog["thread_cpu_s"]+(fo if seconds>1 else 0)
            for m in eligible:
                a,b,catalog=score_library(m,physics,rate,seconds,0,pool,proposal)
                details.extend(a)
                choices.extend(b)
                pools.append(catalog)
                used+=sum(max(r["proposal_and_period_cpu_s"]+r["attributed_cert_cpu_s"]
                              for r in a if r["method"]==md) for md in METHODS)
                # Pair only new sustained-capacity witnesses in B or instances
                # where same-permission decisions disagree in certified status.
                evidence=defaultdict(dict)
                for row in a:
                    evidence[row["cap_per_s"]][row["method"]]=row["status"]
                effect=any({x for x in groups.values() if x is not None}=={"hot","safe"}
                           for groups in evidence.values())
                new_capacity=m.endswith("_B") and any(row["status"]=="safe" for row in a)
                if seconds==1 and (effect or new_capacity):
                    repeats.append(m)
                print("mixed",rate,seconds,m,len(pool),[(r["cap_per_s"],r["method"],r["status"])
                      for r in a if r["cap_per_s"]=="unrestricted"],flush=True)
        for seed in (1,2):
            if not repeats:
                break
            pool,log=route_library(rate,physics,seed)
            shares.append(log)
            for m in repeats:
                a,b,catalog=score_library(m,physics,rate,1,seed,pool,log["thread_cpu_s"])
                details.extend(a)
                choices.extend(b)
                pools.append(catalog)
                used+=sum(max(r["proposal_and_period_cpu_s"]+r["attributed_cert_cpu_s"]
                              for r in a if r["method"]==md) for md in METHODS)
                print("repeat",rate,m,seed,flush=True)
        assert used<=7200
        table(prefix+"mixed_results.csv",details)
        table(prefix+"excluded.csv",skips)
        write(prefix+"proposal_audit.json.gz",shares)
        write(prefix+"mixed_witnesses.json.gz",choices)
        write(prefix+"scored_pool.json.gz",pools)
        write(prefix+"budget.json",{"attributed_single_core_s":used,"cap_s":7200,
                                     "paired_method_limit_s":BUDGET,
                                     "method_budget_count":len(details)//len(CAPS)})


if __name__=="__main__":
    p,_,_=frozen()
    practice()
    campaign(p,os.environ.get("XAVIER_MIXED_PREFIX",""),os.environ.get("XAVIER_MIXED_RESUME")=="1")
