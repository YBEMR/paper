"""Cross-check the diagnostic record and decide admission for formal search."""

from collections import Counter
from statistics import median

import model as M
from mechanisms import read_pool
from robustness import read_diagnostic
from campaign import significance


def main():
    data=M.csv_in(M.HERE/"diagnostics.csv")
    pool=read_pool()
    checks=M.load(M.HERE/"independent_checks.json")
    prior=M.csv_in(M.PRIOR/"formal_runs.csv")
    bounds=read_diagnostic("dual_bounds.json.gz")
    robust=M.load(M.HERE/"robustness_summary.json")["cases"]
    dp=read_diagnostic("frequency_dp.json.gz")
    cross=read_diagnostic("cross_phase.json.gz")
    assert len(data)==len(pool)==len(bounds)==105
    by={c["case"]:c for c in data}
    assert len(checks)==sum(r["status"]=="safe_witness" for r in data)
    assert all(float(r["safe_U_J"])>=float(r["complete_bound_J"])-1e-8 for r in data if r["safe_U_J"])
    assert all(v["complete"]["lower_J"]>=v["reference"]["lower_J"]-1e-8 for v in bounds)
    assert len(prior)==72 and all(r["case"].startswith(("E1-","E0-matched-")) for r in prior)
    a=[r for r in robust if r["mechanism"]=="A"]
    dp_positive=[r for r in dp if r.get("exact_safe") and r.get("reference_DP") and
                 r["reference_DP"]["status"]=="safe" and r["reference_DP"]["complete_J"]-
                 r["exact_safe"]["complete_J"]>significance(r["exact_safe"]["complete_J"])]
    cross_positive=[r for r in cross if r.get("gain_J") is not None and r["gain_J"]>significance(r["joint"]["complete_J"])]
    robust_t=[r for r in robust if r["mechanism"] in ("A","B","DP","cross") and
              r["nominal_gain_J"] is not None and r["dla_stress_gain_J"] is not None and
              r["background_stress_gain_J"] is not None and
              min(r["dla_stress_gain_J"],r["background_stress_gain_J"])>
              significance(float(by[r["case"]]["safe_U_J"]) if r["case"] in by else 1.)]
    counts=Counter(r["status"] for r in data)
    registered=Counter((r["mode"],r["profile"]) for r in data)
    heldout=M.load(M.PRIOR/"tx2_summary.json")
    source_audit,_=M.read_sources()
    shapes=M.csv_in(M.HERE/"profile_parameters.csv")
    ratio=[]
    for mode,name in registered:
        rows=[r for r in shapes if r["mode"]==mode and r["profile"]==name and r["route"]=="gpu_anchor"]
        err=max(abs(float(r["source_gpu_to_dla"])-float(r["model_anchor_activity_gpu_to_dla"])) for r in rows)
        ratio.append({"mode":mode,"profile":name,"pairs":len(rows),
                      "direction_changes":sum((float(r["source_gpu_to_dla"])<1)!=(float(r["model_anchor_activity_gpu_to_dla"])<1) for r in rows),
                      "max_abs_gpu_dla_ratio_error":err,
                      "max_abs_without_rounding_compensation":max(abs(float(r["source_gpu_to_dla"])-
                                    float(r["if_rounded_without_energy_reconstruction_gpu_to_dla"])) for r in rows)})
    crossings=M.csv_in(M.HERE/"energy_crossings.csv")
    count_cross=Counter((r["mode"],r["profile"],r["boundary"],r["dla_beta_sensitivity"],
                         "gpu_frequency" if r["b"]=="gpu_anchor" else "gpu_dla")
                        for r in crossings if r["cross_in_35_to_80"]=="1")
    envelopes=[]
    for mode,name in registered:
        eligible=[r for r in data if r["mode"]==mode and r["profile"]==name and r["safe_U_J"]]
        bounds_= [float(r["max_remaining_fraction"]) for r in eligible]
        feedback=[float(r["feedback_fraction_of_U"]) for r in eligible]
        envelopes.append({"mode":mode,"profile":name,"safe":len(eligible),
                          "headroom_max_fraction":max(bounds_),"headroom_median_fraction":median(bounds_),
                          "max_feedback_fraction":max(feedback)})
    result={"source_positions":len(source_audit),"source_reported":sum(bool(r["latency_ms"]) for r in source_audit),
            "prior_formal_runs":len(prior),"prior_nonzero_temperature_runs":0,
            "tx2_holdout_cases":heldout["holdout_conditions"],
            "tx2_holdout_supported":sum(heldout["holdout_supported_by_ambient"].values()),
            "ratio_check":ratio,"condition_status":dict(counts),
            "temperature_crossings":[{"key":k,"count":n} for k,n in count_cross.items()],
            "decision_witnesses":{key:sum(r[key]=="True" for r in data) for key in ("A","B","C")},
            "safe_witness_spot_checks":len(checks),"max_independent_residual":max(x["independent_error"] for x in checks),
            "bound_envelopes":envelopes,"A_distinct_pairs":len(a),
            "A_dla_sign_reversals":sum(r["dla_stress_gain_J"]<0 for r in a),
            "dp_improvements":len(dp_positive),"cross_improvements":len(cross_positive),
            "admissible_thermal_pairs":robust_t,
            "formal_gate":"stop" if not robust_t else "requires compatible original method comparison",
            "formal_runs":0,"stop_basis":["No A, B, DP or cross-phase thermal benefit survives the unknown DLA response and common background probes",
                                          "Generic C witnesses include a zero-feedback control and do not establish a thermal-specific shortfall",
                                          "GPU frequency DP and coordination among equal-information phase paths have zero incremental benefit in the prescribed domains"]
                         if not robust_t else []}
    M.write_json("DECISION.json",result)
    print(result["formal_gate"],result["condition_status"],result["decision_witnesses"])


if __name__=="__main__":
    main()

