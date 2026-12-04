"""Validate coverage, certify artifact joins, and tabulate matched differences."""
from collections import Counter,defaultdict
from itertools import product
import json
from pathlib import Path

from io_heat import OUT,PARENT,R,digest,read,save,write
from electrical import CLOCKS

def rows(name):
    return read(OUT/name)

def check():
    hashes=json.loads((OUT/"frozen_hashes.json").read_text(encoding="utf8"))
    assert all(digest(PARENT/k)==v for k,v in hashes.items())
    domain=rows("enumeration.csv")
    assert all(int(r["analytic_admitted"])+int(r["analytic_rejected"])==int(r["quota_grid"]) for r in domain)
    recipes=rows("new_candidates.csv.gz")
    original_candidates={r["id"]:r for r in recipes}
    measured=rows("timing.csv.gz")
    accepted={r["id"] for r in measured if r["valid"]=="True"}
    assert len(recipes)==len(original_candidates)==len(measured)
    for r in recipes:
        phases=json.loads(r["phases"])
        actions=json.loads(r["actions"])
        assert len(phases)==len(actions) and sum(t for _,t in phases)==int(r["s"])
        assert all(g in CLOCKS[0] and d in CLOCKS[1] and (r["permission"]=="joint" or d==614.4)
            and 0<=qa<=ab[0] and 0<=qb<=ab[1] for (g,d,qa,qb),(ab,_) in zip(actions,phases))
    tiny=Counter((r["pair"],r["permission"]) for r in recipes if r["flow"]=="small")
    for k,n in tiny.items():
        assert n==sum(int(r["analytic_admitted"]) for r in domain if (r["pair"],r["permission"],r["A"],r["B"])==
                      (*k,"2","3"))
    certs=rows("certificates.csv.gz")
    assert all(r["id"] in accepted for r in certs)
    unique={(r["id"],r["setting"],r["ambient_C"],r["entry"]):r for r in certs}
    assert len(unique)==len(certs)
    background_checks=0
    for r in certs:
        assert float(r["min_gpu_or_module_W"])>=-1e-8
        assert float(r["hot_lo_C"])<=float(r["hot_hi_C"]) and float(r["pcb_lo_C"])<=float(r["pcb_C"])
        assert abs(sum(float(r[k]) for k in ("background_J","cpu_J","gpu_J","dla_J","gpu_feedback_J"))-
                   float(r["energy_J"]))<1e-8
        if r["family"]=="background":
            k=(r["id"],"dla_local",r["ambient_C"],r["entry"])
            if k in unique:
                control=unique[k]
                assert abs(float(r["energy_J"])-float(control["energy_J"]))<1e-8
                assert r["slack_ms"]==control["slack_ms"]
                background_checks+=1
    independent=rows("independent_certificates.csv")
    assert len(independent)>=4 and max(float(r["peak_delta_C"]) for r in independent)<1e-7
    ranked=rows("rankings.csv.gz")
    groups={}
    dims=("pair","flow","s","permission","ambient_C","entry","limit_C")
    for r in ranked:
        key=tuple(r[k] for k in dims)+(r["setting"],r["pool"])
        assert key not in groups
        groups[key]=r
        if r["classification"]=="alternative_safe":
            assert r["safe_id"]!=r["energy_id"] and float(r["safe_cost_pct"])>=0
        assert int(r["safe_n"])<=int(r["candidates"])
    for c in rows("safe_energy_curves.csv.gz"):
        assert float(c["budget_from_C"])<float(c["upper_window_C"])
        assert c["safe_id"] in accepted

    issues=[]
    for k,r in groups.items():
        if r["pool"]!="common":
            continue
        for target in ("legacy","common_plus_special"):
            other=groups.get(k[:-1]+(target,))
            if other:
                issues.append({x:r[x] for x in (*dims,"setting")}|
                    dict(compared_pool=target,common_n=r["candidates"],other_n=other["candidates"],
                    common_state=r["classification"],other_state=other["classification"],
                    common_mapping=r["min_action"],other_mapping=other["min_action"],mapping_changed=r["min_action"]!=other["min_action"],
                    common_min_J=r["min_J"],other_min_J=other["min_J"],
                    common_window_C=r["window_C"],other_window_C=other["window_C"]))
    save("pool_comparison.csv.gz",issues)

    feedback=[]
    joined=[]
    for k,r in groups.items():
        if r["pool"]!="common" or r["limit_C"]!="80":
            continue
        s=r["setting"]
        if s in ("symmetric","dla8_t0.55"):
            for f in ("uniform","freq"):
                ex=groups.get(k[:-2]+(s+"_"+f,"common"))
                if ex:
                    feedback.append({x:r[x] for x in dims}|dict(base=s,feedback=f,
                          old_min_action=r["min_action"],new_min_action=ex["min_action"],
                          old_classification=r["classification"],new_classification=ex["classification"],
                          old_window_C=r["window_C"],new_window_C=ex["window_C"],
                          delta_J=float(ex["min_J"])-float(r["min_J"]),
                          min_peak_delta_C=float(ex["min_hot_C"])-float(r["min_hot_C"])))
        if s in ("dla5_t0.55","dla8_t0.55"):
            names=("bg","gamma","temp","all","bg_control")
            data={tag:unique.get((r["energy_id"],s+"_"+tag,r["ambient_C"],r["entry"])) for tag in names}
            root=unique[r["energy_id"],s,r["ambient_C"],r["entry"]]
            if all(data.values()):
                x=float(root["hot_hi_C"])
                delta={tag:float(v["hot_hi_C"])-x for tag,v in data.items()}
                joined.append({k:r[k] for k in dims}|dict(base=s,base_candidate=r["energy_id"],
                             base_peak_C=x,**{k+"_delta_C":v for k,v in delta.items()},
                             joint_minus_single_sum_C=delta["all"]-sum(delta[t] for t in ("bg","gamma","temp"))))
    save("feedback_pairs.csv",feedback)
    save("joint_interactions.csv",joined)

    selection=json.loads((OUT/"algorithm_selection.json").read_text(encoding="utf8"))
    trial=rows("algorithm_runs.csv")
    dp=rows("algorithm_dp.csv.gz")
    eq=rows("dp_equivalence.csv")
    assert all(digest(OUT/k)==v for k,v in selection["hashes"].items())
    assert len(trial)==selection["trials_registered"]<=54
    assert all(r["first_s"]=="" or float(r["first_s"])<=R["algorithm"]["budget_s"] for r in trial)
    assert all(float(r["budget_s"])==60 for r in trial)
    assert len(eq)==6 and all(float(r["error_J"])<1e-10 for r in eq)
    paired=defaultdict(dict)
    for r in dp:
        if r["counted_within_budget"]=="True" and r["arm"] in ("full","ordinary_dp"):
            paired[r["case"],r["repeat"],r["mapping"]][r["arm"]]=r
    compare=[]
    for (case,rep,mapping),group in paired.items():
        if len(group)<2:
            continue
        h=group["full"]
        o=group["ordinary_dp"]
        compare.append(dict(case=case,repeat=rep,mapping=mapping,
              ordinary_status=o["dp_status"],thermal_status=h["dp_status"],
              ordinary_J=o["dp_J"],thermal_J=h["dp_J"],
              paths_differ=h["paths"]!=o["paths"],
              verified_J_difference=float(o["dp_J"])-float(h["dp_J"]) if h["dp_J"] and o["dp_J"] else None))
    save("same_mapping_dp.csv",compare)
    files=[OUT/f"offline_continuous_shard{i}.json" for i in range(6)]
    assert all(json.loads(x.read_text(encoding="utf8"))["status"]=="success" for x in files)
    figs=list((OUT/"figures").glob("*"))
    assert Counter(p.suffix for p in figs)=={".png":14,".svg":14}
    write("verification.json",dict(domain_rows=len(domain),
           counted_quota_combinations=sum(int(r["quota_grid"]) for r in domain),
           admitted_quota_combinations=sum(int(r["analytic_admitted"]) for r in domain),
           candidate_recipes=len(recipes),accepted_recipe_timings=len(accepted),exhaustive_tiny_recipes=sum(tiny.values()),
           certs=len(certs),rankings=len(ranked),background_same_energy_checks=background_checks,
           duplicate_solver_checks=len(independent),max_energy_residual_J=max(abs(float(r["balance_J"])) for r in certs),
           max_certificate_width_C=max(float(r["hot_hi_C"])-float(r["hot_lo_C"]) for r in certs),
           algorithm_runs=len(trial),algorithm_cases=len(selection["cases"]),same_mapping_pairs=len(compare),
           max_overrun_s=max(float(r["budget_overrun_s"]) for r in trial),figure_files=len(figs)))
    print("Validation OK:",len(certs),"thermal certificates,",len(trial),"trials",flush=True)

if __name__=="__main__":
    check()
