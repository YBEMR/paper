"""Reproduce the thermal reference calculations and regenerate tabulated results."""
import argparse
import gzip
from hashlib import sha256
import io

import numpy as np

from construct import build_models
from thermal import Network, HERE, read_json, write_csv, write_json


def map_heat(network, heat):
    cpu, gpu, cv, soc = heat
    if network.nodes[0] == "CPU1":
        if soc:
            raise ValueError("Use a common three-device input without a separate SoC watt for P1.")
        return np.array([cpu/2, cpu/2, gpu, cv])
    if network.nodes[0] == "aggregate":
        return np.array([sum(heat)])
    return np.r_[heat, np.zeros(len(network.nodes)-4)]


def state_probe(m, state):
    # For the CPU joint source, this is its power-conjugate receiver.
    return np.r_[state[:2].mean(), state[2:]] if m.nodes[0] == "CPU1" else state[:4]


def scenarios(m, durations, powers, samples=31):
    traces, reset_traces, times = [], [], []
    x = np.zeros(len(m.nodes))
    elapsed = 0.
    for t, p in zip(durations, powers):
        offsets = np.linspace(0, t, samples)
        actual = m.trajectory(x, p, offsets)
        reset = m.trajectory(np.zeros(len(m.nodes)), p, offsets)
        times.extend(elapsed+offsets)
        traces.extend(actual)
        reset_traces.extend(reset)
        elapsed += t
        x = actual[-1]
    return np.array(times), np.array(traces), np.array(reset_traces)


def study_lumped(reg, m):
    e = reg["experiments"]
    one = reg["cauws"]
    tau = one["C_J_K"] / one["g_W_K"]
    resistance = 1/one["g_W_K"]
    heat_t = e["lumped_cool_after_s"]
    cool_t = e["lumped_cool_duration_s"]
    rows, analytic_error = [], 0.
    for ta in e["ambient_C"]:
        for p in e["lumped_heat_W"]:
            expected = ta + resistance*p*(-np.expm1(-heat_t/tau))
            t_heat = ta + m.trajectory(np.zeros(1), [p], heat_t)[0, 0]
            t_cool = ta + m.trajectory([t_heat-ta], [0.], cool_t)[0, 0]
            analytic_error = max(analytic_error, abs(t_heat-expected),
                                 abs(t_cool-ta-(expected-ta)*np.exp(-cool_t/tau)))
            target = ta + resistance*p
            def crossing(limit):
                return -tau*np.log1p(-(limit-ta)/(resistance*p)) if target > limit else None
            rows.append((ta, p, target, t_heat, t_cool, t_heat > 85, target > 85,
                         crossing(85), crossing(86)))
    write_csv("lumped_response.csv", ["ambient_C", "heat_W", "equilibrium_C", "heating_end_C",
                                      "cooling_end_C", "beyond_85_at_heating_end", "beyond_85_at_steady",
                                      "time_to_85_s", "time_to_86_s"], rows)
    p = e["periodic"]
    levels = [p["low_W"], p["high_W"]]*p["cycles"]
    dt = p["segment_s"]
    decay = np.exp(-dt/tau)
    lower = resistance*(p["low_W"] + decay*p["high_W"])/(1+decay)
    upper = resistance*(p["high_W"] + decay*p["low_W"])/(1+decay)
    _, actual, _ = scenarios(m, [dt]*len(levels), [[v] for v in levels], samples=2)
    analytic_error = max(analytic_error, abs(m.trajectory([upper], [p["low_W"]], dt)[0, 0]-lower),
                         abs(m.trajectory([lower], [p["high_W"]], dt)[0, 0]-upper))
    return {"R_K_W":resistance, "tau_s":tau, "t95_s":tau*np.log(20.),
            "analytic_max_abs_error_C":analytic_error,
            "periodic_lower_C_at_35":35+lower, "periodic_upper_C_at_35":35+upper,
            "periodic_last_cycle_C_at_35":[35+actual[-3,0],35+actual[-1,0]]}


def compare(reg, models):
    responses, modes, carry = [], [], []
    times = reg["experiments"]["common_unit_sample_s"]
    seq = reg["experiments"]["inheritance"]
    scene_samples = 31
    for name, m in models.items():
        modes.extend([[name, i, 1/lam] for i, lam in enumerate(m.lam)])
        if name != "CAuWS_lumped":
            exponent = times + [float("inf")]
            for j, src in enumerate(("CPU", "GPU", "CV")):
                p = map_heat(m, np.eye(4)[j])
                clocked = m.trajectory(np.zeros(len(m.nodes)), p, times)
                for time, vec in zip(exponent, [*clocked, m.dc @ p]):
                    responses.append((name, src, time, *state_probe(m, vec)))
        conditions = [("common_low", .2, [1/3,1/3,1/3,0]),
                      ("common_high", 1., [1/3,1/3,1/3,0])]
        if name != "P1":
            conditions.append(("distributed_high", 1., seq["distributed_fraction"]))
        for tag, scale, fraction in conditions:
            powers = [map_heat(m, scale*v*np.array(fraction)) for v in seq["power_W"]]
            clock, real, reset = scenarios(m, seq["duration_s"], powers,samples=scene_samples)
            n = 4 if name != "CAuWS_lumped" else 1
            real_hot, reset_hot = real[:, :n].max(axis=1), reset[:, :n].max(axis=1)
            for idx, (a, b) in enumerate(zip(real_hot, reset_hot)):
                carry.append([tag, name, idx//scene_samples+1, clock[idx], round(a,8), round(b,8), round(a-b,8)])
    write_csv("unit_responses.csv", ["model", "source", "time_s", "cpu_C_W", "gpu_C_W",
                                    "cv_C_W", "soc_C_W"], [list(r)+[None]*(7-len(r)) for r in responses])
    write_csv("time_constants.csv", ["model", "mode_slowest_first", "tau_s"], modes)
    write_csv("inheritance.csv.gz", ["condition", "model", "scene", "time_s", "continuous_rise_C", "reset_rise_C",
                                  "paired_delta_C"], carry)


def check_models(reg, models, rules):
    tdg, cau = reg["official"], reg["cauws"]
    maximum = {"matrix_exponential_error_C": 0., "energy_residual_J": 0.}
    rows, standard = [], []
    power = tdg["design_Q_W"]
    ta = tdg["design_Ta_C"]
    for name, m in models.items():
        assert np.allclose(m.k, m.k.T) and np.min(m.lam)>0
        assert np.allclose(m.k.sum(axis=1), m.g)
        assert min(m.dc.ravel()) > 0
        for seconds in (.0001, .25, 1, 10, 700):
            start = np.linspace(1., 5., len(m.nodes))
            heat = np.arange(len(m.nodes), dtype=float)
            end, residual, _ = m.step_and_balance(start, heat, seconds)
            independent = m.independent_step(start, heat, seconds)
            maximum["matrix_exponential_error_C"] = max(maximum["matrix_exponential_error_C"],
                                                        float(max(abs(end-independent))))
            maximum["energy_residual_J"] = max(maximum["energy_residual_J"], float(abs(residual)))
        if name in ("P1","CAuWS_lumped"):
            continue
        for tag, profile in reg["common"]["reference_profiles"].items():
            heat = map_heat(m, profile)
            ris = m.dc @ heat
            q_top = (ris[4] - ris[-1]) * m.links[-2][2]
            theta = max(ris[:4])-ris[4]
            target = tdg["theta_jp_cpu_K_W"] if tag.startswith("CPU") else tdg["theta_jp_distributed_K_W"]
            rows.append([name, tag, theta, target, theta-target, q_top,
                         theta/q_top, theta/q_top-target, power * ris[4] + ta, power * max(ris[:4]) + ta])
            if "_cauws" in name and tag == "balanced":
                g_err = ris[:4].mean()-1/cau["g_W_K"]
                tau_err = 1/min(m.lam)-cau["C_J_K"]/cau["g_W_K"]
                assert abs(g_err) < reg["precheck"]["max_absolute_constraint_residual_K_W"]
                assert abs(tau_err) < 1e-8
                standard.append([name, g_err, tau_err])
            if "_vented" not in name and tag in ("balanced", "CPU_only"):
                assert abs(theta-target) < reg["precheck"]["max_absolute_constraint_residual_K_W"]
            if "_cauws" not in name and name.endswith(("_design","_pcb")) and tag == "balanced":
                assert abs(power*ris[4]+ta-75.5) < 1e-8
                assert abs(power*max(ris[:4])+ta-tdg["design_Tj_goal_C"]) < 1e-8
    assert maximum["matrix_exponential_error_C"] < reg["precheck"]["max_Ta_modal_error_C"]
    assert maximum["energy_residual_J"] < reg["precheck"]["max_energy_residual_J"]
    write_csv("tdg_residuals.csv", ["model", "heat_profile", "theta_per_module_W_K_W",
              "tdg_anchor_K_W", "residual_per_module_W_K_W", "top_W_per_input_W",
              "theta_per_top_W_K_W", "residual_per_top_W_K_W", "if_30W_TTP_C", "if_30W_peak_j_C"], rows)
    write_csv("boundary_checks.csv", ["model", "board_fixture_R_K_W", "single_board_branch_R_K_W",
              "ttp_DC_K_W", "mean_junction_DC_K_W", "peak_junction_DC_K_W", "slowest_tau_s",
              "top_heat_share", "board_heat_share", "total_C_J_K", "sink_C_fitted_J_K",
              "CAuWS_reduced_tau_lower_s", "CAuWS_PCB_tau_lower_s", "CAuWS_full_PCB_feasible"], rules)
    return {**maximum, "models_checked": len(models), "cauws_gain_tau_residuals": standard}


def replay(models):
    source = read_json("p1_ledger_sources.json")
    base_p1 = models["P1"]
    report = {}
    for case, provenance in source.items():
        p1 = Network(base_p1.nodes, provenance["archived_capacity_J_K"], base_p1.links)
        raw = gzip.decompress((HERE / f"p1_ledger_{case}.csv.gz").read_bytes())
        assert sha256(raw).hexdigest() == provenance["event_sha256_uncompressed"]
        a = np.loadtxt(io.BytesIO(raw), delimiter=",", skiprows=1)
        assert len(a) == provenance["event_count"]
        assert a[0,0] == 0 and np.array_equal(a[:-1,1],a[1:,0]) and (a[:,1]>a[:,0]).all()
        dt = np.diff(a[:,:2]).ravel()*provenance["tick_s"]
        idle = np.array(provenance["idle_W_35"])
        base_beta = np.array(provenance["idle_beta_W_K"])
        ta = provenance["ambient_C"]
        report[case] = {"events":len(a), "input_reference_J":float(dt @ a[:,2:6].sum(axis=1)),
                        "excluded_external_J":float(dt.sum()*provenance["external_W"]),
                        "duration_s":float(dt.sum()), "ambient_C":ta,
                        "endpoint_peaks_C":{}}
        probes = [(n,models[n],False) for n in ("central_design","central_pcb","central_cauws")]
        probes.insert(0,("P1_archive_fixed_input",p1,False))
        probes.append(("P1_native_feedback",p1,True))
        for name,m,native in probes:
            direct = (lambda v: v) if m is p1 else (
                lambda v: map_heat(m,[v[0]+v[1],v[2],v[3],0.]))
            initial_w = direct(idle+base_beta*(ta-35) if native else idle)
            s = m.form(initial_w, base_beta if native else None)[0]
            peak = s.copy()
            maximum_residual = 0.
            deposited_J = 0.
            for row, t in zip(a,dt):
                beta = row[6:10] if native else None
                power = direct(row[2:6] + beta*(ta-35) if native else row[2:6])
                s, residual, energy = m.step_and_balance(s,power,t,beta)
                deposited_J += energy
                peak = np.maximum(peak,s)
                maximum_residual = max(maximum_residual, abs(residual))
            if native:
                native_energy = deposited_J+report[case]["excluded_external_J"]
                np.testing.assert_allclose(native_energy,provenance["frozen_native_energy_J"],atol=1e-6,rtol=0.)
                low, high = provenance["frozen_native_peak_bounds_C"]
                assert low - 1e-5 <= ta+max(peak) <= high + 1e-5
            else:
                np.testing.assert_allclose(deposited_J,report[case]["input_reference_J"],atol=1e-9,rtol=0.)
            report[case]["endpoint_peaks_C"][name] = {
                "deposited_heat_J":deposited_J,
                "junction_max_C":ta+max(peak[:4]), "initial_junction_max_C":ta+max(m.form(initial_w, base_beta if native else None)[0][:4]),
                "nodewise_peak_C":dict(zip(m.nodes, ta+peak)), "final_C":dict(zip(m.nodes,ta+s)),
                "max_energy_balance_residual_J":maximum_residual}
    write_json("p1_replay.json", report)


def match_transient(reg, models):
    times = reg["experiments"]["common_unit_sample_s"]
    lump = models["CAuWS_lumped"].trajectory([0.],[1.],times)[:,0]
    output = []
    for name,m in models.items():
        if "_cauws" in name:
            q = map_heat(m,reg["common"]["reference_profiles"]["balanced"])
            mean = m.trajectory(np.zeros(len(m.nodes)),q,times)[:,:4].mean(axis=1)
            output.extend(zip([name]*len(times),times,mean,lump,mean-lump))
    write_csv("cauws_step_match.csv",["model","time_s","multinode_mean_C_W","lumped_C_W","signed_difference_C_W"],output)


def summarize_scales(reg, models):
    times = reg["experiments"]["common_unit_sample_s"]
    rows = []
    for name, m in models.items():
        if name == "CAuWS_lumped":
            continue
        gpu = map_heat(m, [0,1,0,0])
        cv = map_heat(m, [0,0,1,0])
        e = np.zeros(len(m.nodes))
        g_from_zero = m.trajectory(e, gpu, times)
        cv_from_zero = m.trajectory(e, cv, times)
        # At a fixed 1 W total compare a transfer after GPU equilibration with leaving GPU on.
        initial = m.dc @ gpu
        swap = m.trajectory(initial, cv, times)
        for t, a, b, sw in zip([*times, float("inf")],
                               [*g_from_zero, m.dc @ gpu], [*cv_from_zero, m.dc @ cv], [*swap, m.dc @ cv]):
            idx_gpu, idx_cv = (2,3) if name == "P1" else (1,2)
            rows.append([name,t,a[idx_gpu],a[idx_cv],b[idx_cv],b[idx_gpu],
                         initial[idx_gpu]-sw[idx_gpu],sw[idx_cv]-initial[idx_cv],
                         max(initial[:4])-max(sw[:4])])
    write_csv("switch_responses.csv", ["model","time_s","GPU_self","GPU_to_CV","CV_self",
                                      "CV_to_GPU","GPU_relief","CV_increase","peak_relief"], rows)


def main():
    reg = read_json("registration.json")
    models, rules, params = build_models(reg)
    write_json("models.json",{key: m.payload() for key,m in models.items()})
    physical_sources = [
        ("TDG", "theta_jp_distributed", .35, "K/W", "TDG Table 3-1"),
        ("TDG", "theta_jp_CPU_only", .65, "K/W", "TDG Table 3-1 concentrated workload example"),
        ("TDG", "theta_jb_CFD_reference", 5.5, "K/W", "TDG Table 3-1 two-resistor CFD note"),
        ("TDG", "TTP_max", 80., "degree C", "TDG Table 2-1"),
        ("TDG", "theta_pa_design_example", .85, "K/W", "TDG 30W worked example; total external path"),
        ("Geometry","Xavier_die_area",350.,"mm^2","NVIDIA GTC S9165 slide 4"),
        ("Geometry","TTP_primary_contact_area",5475.,"mm^2","TDG Fig. 3-2"),
        ("Material","silicon_density",2328.,"kg/m^3","CERN silicon properties"),
        ("Material","silicon_specific_heat",700.,"J/(kg K)","Ioffe room-temperature properties"),
        ("Material","aluminum_specific_heat",900.,"J/(kg K)","representative aluminum estimate, alloy unspecified"),
        ("Material","aluminum_density",2700.,"kg/m^3","representative aluminum estimate, alloy unspecified"),
    ]
    write_csv("parameter_evidence.csv",["model","parameter","value","unit","source_class"],physical_sources+params)
    numerical = check_models(reg, models, rules)
    numerical["lumped"] = study_lumped(reg, models["CAuWS_lumped"])
    assert numerical["lumped"]["analytic_max_abs_error_C"] < 1e-10
    compare(reg, models)
    summarize_scales(reg, models)
    match_transient(reg, models)
    replay(models)
    write_json("numerical_validation.json", numerical)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args()
    main()
