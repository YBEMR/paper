"""Cross-check archive joins, coverage, classification, and calibration closure."""
from collections import Counter, defaultdict
import json
import math

from archive import BASE, OUT, R, digest, rows, save, write

def load(name):
    return rows(OUT/name)

def yes(value):
    return value=="True"

def summarize(rank,changes):
    keys=("pool","profile","model","ambient_C","limit_C")
    groups=defaultdict(list)
    for r in rank:
        groups[tuple(r[k] for k in keys)].append(r)
    summary=[]
    for key,group in sorted(groups.items()):
        states=Counter(r["classification"] for r in group)
        summary.append(dict(zip(keys,key),scenarios=len(group),
                      minimum_safe=states["minimum_safe"],alternative_safe=states["alternative_safe"],
                      pool_no_safe=states["pool_no_safe"],indeterminate=states["indeterminate"],
                      positive_window=sum(float(r["interval_width_C"])>0 for r in group),
                      max_window_C=max(float(r["interval_width_C"]) for r in group)))
    save("thermal_overview.csv",summary)
    groups=defaultdict(list)
    keys=("pool","profile","model","ambient_C","limit_C")
    for r in changes:
        groups[tuple(r[k] for k in keys)].append(r)
    summary=[]
    for key,group in sorted(groups.items()):
        states=Counter((r["old_state"],r["new_state"]) for r in group)
        for (previous,current),count in sorted(states.items()):
            summary.append(dict(zip(keys,key),old_state=previous,new_state=current,scenarios=count))
    save("thermal_transitions.csv",summary)

def main():
    ref=json.loads((OUT/"frozen_inputs.json").read_text(encoding="utf8"))
    assert all(digest(BASE.parent/path)==expected for path,expected in ref.items())
    closure=load("reading_closure.csv")
    assert len(closure)==18*(len(R["profiles"])-1)
    assert max(abs(float(x["residual_vs_display_W"])) for x in closure)<=.05
    assert max(abs(float(x["residual_vs_latent_W"])) for x in closure)<1e-12
    timing=load("timing_recertification.csv")
    audit=load("timing_projection.csv")
    inputs={r["candidate"]:r for r in timing}
    assert len(inputs)==len(timing)
    for r in audit:
        timing_row=inputs[r["candidate"]]
        assert (r["pair"],r["flow"],r["duration_s"])==tuple(
            timing_row[k] for k in ("pair","flow","duration_s"))
        assert r["projected"]==timing_row["actions"]
        orig=json.loads(r["original"])
        fix=json.loads(r["projected"])
        assert all(a[1:]==b[1:] and a[0]<=b[0] and b[0] in R["clock_domain"]["gpu_MHz"]
                   for a,b in zip(orig,fix))
        assert yes(r["exact_clocks_observed"])==(orig==fix)
    accepted=[x for x in timing if x["timing"]=="pass"]
    counts=Counter((x["pair"],x["flow"],x["duration_s"]) for x in accepted)
    exact_counts=Counter((x["pair"],x["flow"],x["duration_s"]) for x in accepted if yes(x["eligible_exact"]))
    assert set(counts)==set(exact_counts)
    power_rows=load("event_energy.csv.gz")
    power={(r["candidate"],r["profile"]):r for r in power_rows}
    assert len(power_rows)==len(accepted)*len(R["profiles"])==len(power)
    for r in power.values():
        assert abs(float(r["energy_J"])-sum(float(r[f"{c}_J"]) for c in ("cpu","gpu","dla","background")))<1e-8
        assert float(r["energy_J"])<=float(r["peak_W"])*float(r["analysis_s"])+1e-8
        assert not any(float(r[f"{d}_J"])<0 for d in ("cpu","gpu","dla","background"))
    certs=load("thermal_certificates.csv.gz")
    assert len(certs)==len(power)*len(R["model_ids"])*len(R["ambient_C"])*3
    by_ambient=defaultdict(dict)
    for r in certs:
        assert r["energy_J"]==power[r["candidate"],r["profile"]]["energy_J"]
        assert float(r["hotspot_lo_C"])<=float(r["hotspot_hi_C"])
        assert float(r["pcb_lo_C"])<=float(r["pcb_hi_C"])
        key=tuple(r[k] for k in ("candidate","profile","model","entry"))
        assert r["ambient_C"] not in by_ambient[key]
        by_ambient[key][r["ambient_C"]]=r
    for cross in by_ambient.values():
        assert all(abs(float(cross["50"][k])-float(cross["35"][k])-15)<1e-10
                   for k in ("hotspot_lo_C","hotspot_hi_C","pcb_hi_C"))
    rank=load("thermal_rankings.csv.gz")
    changes=load("paired_changes.csv.gz")
    assert len(rank)==len(counts)*2*len(R["profiles"])*len(R["model_ids"])*len(R["ambient_C"])*3*len(R["limits_C"])
    assert len(changes)*len(R["profiles"])==len(rank)*(len(R["profiles"])-1)
    for r in rank:
        ncands=(exact_counts if r["pool"]=="exact" else counts)[r["pair"],r["flow"],r["duration_s"]]
        assert int(r["candidates"])==ncands
        if r["classification"]=="alternative_safe":
            assert r["safe_id"]!=r["min_id"] and float(r["hot_gap_C"])>0
            assert float(r["safe_J"])>=float(r["min_J"])
        if r["interval_start_C"]:
            assert math.isclose(float(r["interval_end_exclusive_C"])-float(r["interval_start_C"]),
                             float(r["interval_width_C"]),abs_tol=1e-12)
    witness=load("independent_replay_checks.csv")
    assert len(witness)==2*len(R["model_ids"])
    summarize(rank,changes)
    result=dict(original_recipes=len(audit),original_exact_recipes=sum(yes(x["exact_clocks_observed"]) for x in audit),
           unique_projected_recipes=len(timing),timing_admissible=len(accepted),
           exact_timing_admissible=sum(exact_counts.values()),contexts=len(counts),
           exact_singletons=sum(n==1 for n in exact_counts.values()),
           projected_singletons=sum(n==1 for n in counts.values()),
           model_count=len(R["model_ids"]),power_profiles=len(R["profiles"]),
           clipped_scheduler_tie_intervals=sum(int(x["clipped_scheduler_tie_intervals"])
               for x in power_rows if x["profile"]=="jpe_central"),
           power_ledgers=len(power),thermal_certificates=len(certs),rankings=len(rank),
           pairwise_comparisons=len(changes),checked_independently=len(witness),
           max_independent_hotspot_error_C=max(abs(float(x["peak_delta_C"])) for x in witness),
           max_energy_conservation_residual_J=max(abs(float(x["balance_J"])) for x in certs))
    write("validation.json",result)
    print(result,flush=True)

if __name__=="__main__":
    main()
