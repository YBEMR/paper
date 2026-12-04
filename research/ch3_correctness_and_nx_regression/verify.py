"""Check paired trials and replay each distinct delivered schedule without re-solving."""
from collections import defaultdict
from functools import lru_cache
from hashlib import sha256
from statistics import median
from types import FunctionType
import json
import math

import numpy as np
import frequency
from nx_trial import OUT, HERE, OLD, RULE, campaign, planner_for, pack, read, write
from adapter import CorrectedPlanner, provenance
from diagnose import prepared

def fixed_paths(planner, recipe, paths):
    jobs = [(f,r) for f,r in zip(planner.el.clocks,paths) if r]
    calls = iter(jobs)
    def load_path(ready, latest, epochs, dt, *rest):
        clocks, solution = next(calls)
        indexes = np.array([clocks.index(f) for f in solution], dtype=np.int64)
        assert len(indexes) == len(ready) and indexes.max() < dt.shape[1]
        return 0., indexes, None, 0
    f = frequency.refine
    replay = FunctionType(f.__code__, f.__globals__ | {"native":load_path}, f.__name__, f.__defaults__)
    length = round((len(planner.counts)+.3)/frequency.TICK)+1
    schedule, rebuilt, _, _ = replay(planner.el, planner.replay.net, planner.counts, recipe,
                                     np.zeros(length), planner.v.feedback, False)
    assert schedule is not None and rebuilt == paths and next(calls,None) is None
    return schedule

def main():
    evidence = json.loads((OUT/"protocol_evidence.json").read_text(encoding="utf8"))
    assert evidence["adapter"]["source_sha256"] == provenance()["source_sha256"]
    assert evidence["registration_sha256"] == sha256((HERE/"REGISTRATION.json").read_bytes()).hexdigest()
    confirmation = read(OUT/"confirmation_runs.csv")
    margin_runs = read(OUT/"margin_runs.csv")
    archive = read(OUT/"C2_archived_runs.csv")
    assert len(confirmation) == 63 and len(margin_runs) == evidence["planned_sensitivity_trials"]
    assert len(archive) == 3
    cases = {c["case"]:c for c in evidence["cases"]}
    margins = {(r["case"],float(r["limit_C"])):r for r in read(OUT/"margin_candidates.csv")}
    assert len(margins) == 35
    paired = defaultdict(dict)
    certs = []
    @lru_cache(maxsize=18)
    def planner(case,limit):
        if case == "C2":
            _, c, orig, _, _ = prepared()
            return CorrectedPlanner(orig.study,c)
        return planner_for(cases[case] | {"limit_C":limit})
    @lru_cache(maxsize=160)
    def certify(case,limit,actions,paths):
        p = planner(case,limit)
        seq = tuple(tuple(x) for x in json.loads(actions))
        assert len(seq) == len(p.counts)
        assert all(0<=a[2]<=n[0] and 0<=a[3]<=n[1] for a,n in zip(seq,p.counts))
        permitted = p.el.clocks
        assert all(a[0] in permitted[0] and a[1] in permitted[1] for a in seq)
        path = json.loads(paths) if paths else None
        schedule = fixed_paths(p,seq,path) if path else None
        return p.certificate(seq,schedule)[0]
    for r in confirmation+margin_runs+archive:
        case, limit, rep = r["case"],float(r["limit_C"]),int(r["repeat"])
        safe = r["safe"]=="True"
        assert r["arm"] not in paired[case,limit,rep]
        paired[case,limit,rep][r["arm"]]=r
        budget, runtime = float(r["budget_s"]),float(r["total_s"])
        assert budget==60
        assert math.isclose(float(r["budget_overrun_s"]),max(0.,runtime-budget),abs_tol=1e-12)
        if not safe:
            assert not r["energy_J"] and not r["first_s"]
            continue
        assert 0 <= float(r["first_s"]) <= min(runtime,budget)
        assert float(r["peak_C"])<=limit and float(r["slack_ms"])>=-1e-6
        if r.get("history_hot_hi_C"):
            assert float(r["history_hot_hi_C"])<=limit
        result=certify(case,limit,r["actions"],r.get("certified_OPP_paths") or "")
        assert result["status"]=="safe"
        error=abs(result["energy_J"]-float(r["energy_J"]))
        assert error<1e-8
        assert abs(result["hot_hi_C"]-float(r["peak_C"]))<1e-8
        assert abs(result["slack_ms"]-float(r["slack_ms"]))<1e-8
        certs.append({k:r[k] for k in ("case","limit_C","repeat","arm","menu","source")} |
            result | {"history_hot_hi_C":r["history_hot_hi_C"],"independent_energy_error_J":error})
    comparisons = []
    for (case,limit,rep), arms in sorted(paired.items()):
        assert set(arms)==set(campaign.ARMS)
        assert len({r["initial_C"] for r in arms.values()})==1
        assert len({r["history_hot_hi_C"] for r in arms.values()})==1
        f,n,o=(arms[k] for k in campaign.ARMS)
        energy=lambda r:float(r["energy_J"]) if r["energy_J"] else None
        a,b,c=map(energy,(f,n,o))
        comparisons.append(dict(case=case,limit_C=limit,repeat=rep,menu=f["menu"],
            permission=f["permission"],full_J=a,no_search_J=b,ordinary_dp_J=c,
            full_vs_no_search_saved_pct=100*(b-a)/b if a is not None and b is not None else None,
            full_vs_ordinary_saved_pct=100*(c-a)/c if a is not None and c is not None else None,
            full_minus_80C_J=None))
    base={(r["case"],r["repeat"]):r["full_J"] for r in comparisons if r["limit_C"]==80}
    for r in comparisons:
        baseline=base[r["case"],r["repeat"]]
        if baseline is not None and r["full_J"] is not None:
            r["full_minus_80C_J"]=r["full_J"]-baseline
    write("paired_effects.csv",comparisons)
    write("selected_continuous_certificates.csv.gz",certs)
    pool_rows=[]
    for key, r in margins.items():
        if r["planned"]!="True":continue
        best = [x["full_J"] for x in comparisons if (x["case"],x["limit_C"])==key and x["full_J"] is not None]
        ref = float(r["safe_energy_J"])
        pool_rows.append(dict(case=key[0],limit_C=key[1],pool_min_J=ref,pool_reference=r["safe_id"],
           best_full_J=min(best,default=None),median_full_J=median(best) if best else None,
           pool_better_in_all_trials=not best or ref+1e-6<min(best)))
    write("candidate_access.csv",pool_rows)
    validation=dict(confirmation_trials=len(confirmation), margin_trials=len(margin_runs),
             archive_trials=len(archive), selected_replay_certificates=len(certs),
             distinct_replays=certify.cache_info().misses,
             certified_confirmation=sum(r["safe"]=="True" for r in confirmation),
             certified_margin=sum(r["safe"]=="True" for r in margin_runs),
             confirmation_overruns=sum(float(r["budget_overrun_s"])>0 for r in confirmation),
             margin_overruns=sum(float(r["budget_overrun_s"])>0 for r in margin_runs),
             phase_baseline=RULE["boundary"])
    write("validation.json",validation)
    print(validation,flush=True)

if __name__=="__main__":
    main()
