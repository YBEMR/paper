"""Reproduce the Orin reference-platform diagnostics without running thesis algorithms."""

import argparse
import csv
import json
from pathlib import Path

import numpy as np
from scipy.linalg import expm

from model import (
    CONFIG, DLA, GPU, LIMIT, NOMINAL, PLATFORM, POWER, REFERENCE, TASKS, THERMAL,
    TOL, WINDOW, advance, bounds, candidates, heat_sources, latency, phase,
    run_checks, steady, thermal_network,
)

MAPPINGS = ("all_gpu", "all_dla", "mixed")
A_RATE = CONFIG["loads"]["A_per_s"]
B_RATES = CONFIG["loads"]["B_per_s"]
AMBIENTS = PLATFORM["ambient_c"]
NODES = (4, 5)
HERE = Path(__file__).resolve().parent


def write_data(output, name, rows):
    keys = list(dict.fromkeys(key for row in rows for key in row))
    with (output / (name + ".csv")).open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=keys, lineterminator="\n")
        writer.writeheader()
        for row in rows:
            writer.writerow({key: format(value, '.10g') if isinstance(value, (float, np.floating))
                             else value for key, value in row.items()})


def selection(data, mask, score):
    idx = np.flatnonzero(mask)
    return int(idx[np.argmin(score[idx])]) if idx.size else None


def details(data, i):
    if i is None:
        return {}
    return dict(gpu_mhz=data["gpu"][i], dla_mhz=data["dla"][i],
                a_on_dla=data["a"][i], b_on_dla=data["b"][i],
                mapping=MAPPINGS[data["mapping"][i]],
                pre_util=data["occupied"][i, 0], post_util=data["occupied"][i, 1],
                gpu_util=data["occupied"][i, 2], dla_util=data["occupied"][i, 3],
                avg_70_w=data["phase_w"][i], both_high_70_w=data["nominal_peak"][i],
                cap_screen_w=data["cap_peak"][i])


def inputs_and_single_job(output):
    rows, curve = [], []
    for device, grid in (("gpu", GPU), ("dla", DLA)):
        for frequency in grid:
            low, high = bounds(device, frequency)
            curve.append(dict(device=device, mhz=frequency, low_w=low, high_w=high,
                              idle_assumed_w=NOMINAL["idle_fraction"] * low,
                              activity_slope_w=high - NOMINAL["idle_fraction"] * low,
                              low_util_implied=(low * (1 - NOMINAL["idle_fraction"]))
                              / (high - NOMINAL["idle_fraction"] * low)))
            for name, main in zip(TASKS, latency(device, frequency, NOMINAL, tuple(TASKS))):
                task = TASKS[name]
                stage = 1 if name == "B" else 0
                end_to_end = main + sum(NOMINAL[key][stage] for key in ("pre_ms", "post_ms", "handoff_ms"))
                index = 0 if device == "gpu" else 1
                rows.append(dict(task=name, device=device, mhz=frequency, gmac=task["gmac"],
                                 compute_ms=main, end_to_end_ms=end_to_end,
                                 serial_main_per_s=1000 / (main + NOMINAL["handoff_ms"][stage]),
                                 activity_increment_mj=(high - NOMINAL["idle_fraction"] * low) * main,
                                 activity_with_handoff_mj=(high - NOMINAL["idle_fraction"] * low)
                                 * (main + NOMINAL["handoff_ms"][stage]),
                                 published_maxn_mj=1000 * task["gmac"] / task["maxn_gmac_per_j"][index],
                                 published_15w_mj=1000 * task["gmac"] / task["mode15_gmac_per_j"][index]))
    write_data(output, "single_job", rows)
    write_data(output, "power_curves", curve)


def capacity_rows(data, b_rate, task_name):
    rows = []
    feasible = data["capacity"] & data["budget"]
    for m, mapping in enumerate(MAPPINGS):
        subset = data["mapping"] == m
        busiest = data["occupied"].max(axis=1)
        for pair in ("grid", "max_max"):
            mask = subset.copy()
            if pair == "max_max":
                mask &= (data["gpu"] == GPU[-1]) & (data["dla"] == DLA[-1])
            common = dict(task_at_60=task_name, b_rate=b_rate, mapping_group=mapping, frequency_group=pair,
                          enumerated=int(mask.sum()), capacity_pairs_quotas=int((mask & data["capacity"]).sum()),
                          cap_pairs_quotas=int((mask & feasible).sum()))
            for objective, local, score in (
                ("min_bottleneck", mask, busiest),
                ("min_w_given_capacity", mask & data["capacity"], data["phase_w"]),
                ("min_w_given_capacity_budget", mask & feasible, data["phase_w"]),
            ):
                i = selection(data, local, score)
                rows.append(dict(**common, objective=objective, feasible=i is not None, **details(data, i)))
    return rows


def fixed_pairs(data, b_rate):
    rows = []
    for gpu in GPU:
        for dla in DLA:
            pair = (data["gpu"] == gpu) & (data["dla"] == dla)
            cap = pair & data["capacity"]
            allowed = cap & data["budget"]
            nearest = selection(data, pair, data["occupied"].max(axis=1))
            best = selection(data, allowed, data["phase_w"])
            row = dict(b_rate=b_rate, pair_gpu_mhz=gpu, pair_dla_mhz=dla,
                       quotas=int(pair.sum()), capacity_quotas=int(cap.sum()), budget_quotas=int(allowed.sum()),
                       min_bottleneck_util=data["occupied"][nearest].max())
            for m, mapping in enumerate(MAPPINGS):
                row[mapping + "_cap_quotas"] = int((allowed & (data["mapping"] == m)).sum())
            rows.append(dict(**row, **details(data, best)))
    return rows


def same_quota_pairs(data, b_rate):
    best = selection(data, data['capacity'] & data['budget'], data['phase_w'])
    mask = (data['a'] == data['a'][best]) & (data['b'] == data['b'][best])
    return [dict(b_rate=b_rate, capacity=bool(data['capacity'][i]), budget=bool(data['budget'][i]),
                 **details(data, i)) for i in np.flatnonzero(mask)]


def thermal_data(data, options, nodes, ambient):
    idx = np.flatnonzero(data["capacity"] & data["budget"])
    heat = heat_sources(data["avg"][idx], options, nodes)
    capacity, conductance = thermal_network(nodes, options)
    alpha = options["temp_coeff_per_k"]
    assert np.all(heat >= 0) and (1 + alpha * (ambient - REFERENCE)) > 0
    if idx.size:
        # A positive-definite common upper envelope guarantees stability for every candidate.
        assert np.linalg.eigvalsh(conductance - np.diag(alpha * heat.max(axis=0)))[0] > 0
        assert np.all(capacity > 0)
        assert np.allclose(heat.sum(axis=1), data["phase_w"][idx])
    temperatures = steady(heat, ambient, conductance, alpha)
    watts = (heat * (1 + alpha * (temperatures - REFERENCE))).sum(axis=1)
    return idx, heat, temperatures, watts


def summarize(data, options, name, b_rate, nodes, ambient):
    idx, _, temp, watts = thermal_data(data, options, nodes, ambient)
    all_cap = data["capacity"]
    power_i = selection(data, all_cap & data["budget"], data["phase_w"])
    result = dict(scenario=name, b_rate=b_rate, nodes=nodes, ambient_c=ambient,
                  cpu_pre_util=data["occupied"][0, 0], cpu_post_util=data["occupied"][0, 1],
                  n_capacity=int(all_cap.sum()), n_capacity_and_budget=idx.size)
    for m, mapping in enumerate(MAPPINGS):
        result[f"n_{mapping}"] = int((data["mapping"][idx] == m).sum())
    if not idx.size:
        return result
    peak = temp[:, :3].max(axis=1)
    qualifies = peak <= LIMIT + TOL
    result.update(n_steady_thermal=int(qualifies.sum()), min_steady_peak_c=float(peak.min()))
    safe = np.flatnonzero(qualifies)
    if safe.size:
        local = safe[np.argmin(watts[safe])]
        result.update({f"steady_{key}": value for key, value in details(data, idx[local]).items()})
        result.update(steady_peak_c=peak[local], steady_actual_w=watts[local])
    local = np.flatnonzero(idx == power_i)[0]
    result.update({f"power_{key}": value for key, value in details(data, power_i).items()})
    result.update(power_steady_peak_c=peak[local], power_steady_actual_w=watts[local])
    for m, mapping in enumerate(MAPPINGS):
        result[f"min_w_{mapping}"] = float(data["phase_w"][idx[data["mapping"][idx] == m]].min()) \
            if result[f"n_{mapping}"] else None
    max_pair = (data["gpu"][idx] == GPU[-1]) & (data["dla"][idx] == DLA[-1])
    result["min_w_max_pair"] = float(data["phase_w"][idx[max_pair]].min()) if max_pair.any() else None
    return result


def scenarios():
    yield "nominal", NOMINAL
    for key, values in CONFIG["one_factor"].items():
        for index, value in enumerate(values, start=1):
            changes = {key: value}
            if key == "switch_ms":
                changes["switches_per_window"] = 1
            if key == "switch_j":
                changes.update(switches_per_window=1, switch_ms=5)
            yield f"{key}_{index}", NOMINAL | changes
    yield "switch_energy_reference", NOMINAL | dict(switches_per_window=1, switch_ms=5)
    yield "joint_cooling", NOMINAL | dict(r_jp_lump=0.77, r_pa=0.85, local_fraction=1)
    yield "joint_cooling_leakage", NOMINAL | dict(r_jp_lump=0.77, r_pa=0.85, local_fraction=1,
                                                    temp_coeff_per_k=0.003)
    yield "joint_runtime", NOMINAL | dict(fallback_fraction=0.15, mixed_slowdown=0.15,
                                            handoff_ms=[0.2, 1.10])


def exact_trace(heat, options, ambient, nodes, initial, times):
    capacity, conductance = thermal_network(nodes, options)
    alpha = options["temp_coeff_per_k"]
    matrix, equilibrium = phase(heat, ambient, capacity, conductance, alpha)
    values, vectors = np.linalg.eigh(
        (-conductance + np.diag(alpha * heat)) / np.sqrt(capacity[:, None] * capacity[None, :])
    )
    assert values[-1] < 0
    modal = ((initial - equilibrium) * np.sqrt(capacity)) @ vectors
    temperatures = equilibrium + ((np.exp(np.outer(times, values)) * modal) @ vectors.T) / np.sqrt(capacity)
    assert np.allclose(temperatures[-1], advance(matrix, equilibrium, initial, times[-1]))
    return temperatures, equilibrium, -1 / values[-1]


def interval_peak_bound(matrix, equilibrium, initial, duration):
    """Fixed-power certificate on the exact continuous interpolation of a held average."""
    # For grounded conductive dynamics, exp(A*t) is nonnegative and has row sums <= 1.
    # Thus the derivative cannot grow in the infinity norm after each sampled left endpoint.
    assert np.all(matrix.sum(axis=1) <= TOL)
    samples = np.unique(np.r_[0, np.arange(0.05, min(20, duration), 0.05),
                              np.arange(20, duration, 0.25), duration])
    # Use the small set of regular step matrices repeatedly.
    flows = {h: expm(matrix * h) for h in np.unique(np.round(np.diff(samples), 10))}
    current = initial.copy()
    upper = float(current[:3].max())
    measured = upper
    for step in np.round(np.diff(samples), 10):
        new = equilibrium + flows[step] @ (current - equilibrium)
        endpoints = max(current[:3].max(), new[:3].max())
        rate_bound = np.max(np.abs(matrix @ (current - equilibrium)))
        upper = max(upper, endpoints + step * rate_bound / 2)
        measured = max(measured, new[:3].max())
        current = new
    return measured, upper


def horizon_choices(data, options, name, b_rate, nodes, ambient, cold, warm):
    assert options["temp_coeff_per_k"] == 0
    idx, _, equilibria, watts = thermal_data(data, options, nodes, ambient)
    capacity, conductance = thermal_network(nodes, options)
    matrix = -conductance / capacity[:, None]
    ordered = np.argsort(watts, kind="stable")
    rows = []
    for start, initial in (("after_light", cold), ("already_warm", warm)):
        if initial is None:
            continue
        for duration in THERMAL["diagnostic_heavy_s"]:
            exp_matrix = expm(matrix * duration)
            endpoints = equilibria + (initial - equilibria) @ exp_matrix.T
            possible = ordered[endpoints[ordered, :3].max(axis=1) <= LIMIT + TOL]
            row = dict(scenario=name, b_rate=b_rate, ambient_c=ambient, nodes=nodes, start=start,
                       duration_s=duration, initial_peak_c=initial[:3].max(), feasible=False,
                       endpoint_feasible_candidates=len(possible))
            for local in possible:
                sampled, upper = interval_peak_bound(matrix, equilibria[local], initial, duration)
                if upper <= LIMIT + TOL:
                    row.update(details(data, idx[local]))
                    row.update(feasible=True, sampled_c=sampled, upper_bound_c=upper,
                               target_steady_c=equilibria[local, :3].max())
                    break
            rows.append(row)
    return rows


def add_trace(rows, label, scenario_name, ambient, nodes, phase_id, start, duration, heat, initial, options):
    delta = THERMAL["trace_step_s"]
    times = np.r_[np.arange(0, duration, delta), duration]
    temperatures, equilibrium, tau = exact_trace(heat, options, ambient, nodes, initial, times)
    actual_power = (heat * (1 + options["temp_coeff_per_k"] * (temperatures - REFERENCE))).sum(axis=1)
    export_step = 30 if phase_id == "sustained" else 5
    export = (times % export_step == 0) | (times == duration)
    for time_s, values, observed_w in zip(start + times[export], temperatures[export], actual_power[export]):
        row = dict(scenario=scenario_name, policy=label, ambient_c=ambient, nodes=nodes, phase=phase_id,
                   time_s=time_s, cpu_c=values[0], gpu_c=values[1], dla_c=values[2],
                   plate_c=values[3], max_junction_c=values[:3].max(), actual_w=observed_w)
        if nodes == 5:
            row["sink_c"] = values[4]
        rows.append(row)
    summary = dict(scenario=scenario_name, policy=label, ambient_c=ambient, nodes=nodes,
                   phase=phase_id, duration_s=duration, peak_sample_c=temperatures[:, :3].max(),
                   end_peak_c=temperatures[-1, :3].max(), equilibrium_peak_c=equilibrium[:3].max(),
                   equilibrium_cpu_c=equilibrium[0], equilibrium_gpu_c=equilibrium[1],
                   equilibrium_dla_c=equilibrium[2], tau_s=tau, first_sample_above_limit_s=None)
    crossed = np.flatnonzero(temperatures[:, :3].max(axis=1) > LIMIT)
    if crossed.size:
        summary["first_sample_above_limit_s"] = int(times[crossed[0]])
    return temperatures[-1], summary


def traces_and_horizons(all_data, scenario_options):
    trace, summary, horizons = [], [], []
    for name in ("nominal", "r_jp_lump_2", "r_pa_2", "temp_coeff_per_k_1", "temp_coeff_per_k_2",
                 "capacity_scale_1", "capacity_scale_2", "joint_cooling", "joint_cooling_leakage"):
        options = scenario_options[name]
        light, medium, heavy = (all_data[name, b_rate] for b_rate in B_RATES)
        med_i = selection(medium, medium["capacity"] & medium["budget"], medium["phase_w"])
        low_i = selection(light, light["capacity"] & light["budget"], light["phase_w"])
        high_i = selection(heavy, heavy["capacity"] & heavy["budget"], heavy["phase_w"])
        low_w, high_w = light["avg"][low_i], heavy["avg"][high_i]
        for nodes in NODES:
            capacity, conductance = thermal_network(nodes, options)
            low, high = heat_sources(np.array([low_w, high_w]), options, nodes)
            alpha = options["temp_coeff_per_k"]
            mid = heat_sources(medium["avg"][med_i], options, nodes)
            for ambient in AMBIENTS:
                idx, heat, temperature, watts = thermal_data(heavy, options, nodes, ambient)
                admissible = np.flatnonzero(temperature[:, :3].max(axis=1) <= LIMIT + TOL)
                safe = admissible[np.argmin(watts[admissible])] if admissible.size else None
                mid_steady = steady(mid, ambient, conductance, alpha)
                warm = mid_steady if mid_steady[:3].max() <= LIMIT else None
                cold = steady(low, ambient, conductance, alpha)
                if alpha == 0 and ambient == AMBIENTS[-1]:
                    horizons.extend(horizon_choices(heavy, options, name, B_RATES[-1], nodes, ambient, cold, warm))
                policies = [("power_min", high, high_i)]
                if safe is not None and idx[safe] != high_i:
                    policies.append(("steady_constrained", heat[safe], idx[safe]))
                for label, heavy_heat, index in policies:
                    initial = np.full(nodes, ambient, dtype=float)
                    _, row = add_trace(trace, label, name, ambient, nodes, "sustained",
                                       0, THERMAL["sustained_s"], heavy_heat, initial, options)
                    summary.append(row | details(heavy, index))
                    elapsed = 0
                    for stage, duration, h in zip(
                        ("light_1", "heavy", "light_2"), THERMAL["phase_s"], (low, heavy_heat, low)
                    ):
                        initial, row = add_trace(trace, label, name, ambient, nodes, stage,
                                                 elapsed, duration, h, initial, options)
                        summary.append(row | (details(heavy, index) if stage == "heavy" else details(light, low_i)))
                        elapsed += duration
    return trace, summary, horizons


def event_check(data, index, b_rate):
    """FIFO witness under regular arrivals. A time-window boundary does not clear queues."""
    selected = details(data, index)
    rates = (A_RATE, b_rate)
    counts = (selected["a_on_dla"], selected["b_on_dla"])
    window_count = THERMAL["event_windows"]
    arrival = []
    for window in range(window_count):
        for j, (rate, count) in enumerate(zip(rates, counts)):
            for k in range(rate):
                # Integer quota spread throughout each period.
                uses_dla = ((k + 1) * count // rate) > (k * count // rate)
                arrival.append((window + (k + 0.25 + 0.25 * j) / rate, j, int(uses_dla)))
    tasks = []
    previous = 0
    main_ms = [latency(device, selected[device + "_mhz"], NOMINAL) for device in ("gpu", "dla")]
    for release, task, device in sorted(arrival):
        previous = max(previous, release) + NOMINAL["pre_ms"][task] / 1000
        tasks.append([release, task, device, previous])
    end_at = [0, 0]
    for item in tasks:
        _, task, device, ready = item
        end_at[device] = max(ready, end_at[device]) + (main_ms[device][task] + NOMINAL["handoff_ms"][task]) / 1000
        item.append(end_at[device])
    end = 0
    latency_ms, completion = [], []
    for release, task, _, _, done in sorted(tasks, key=lambda item: item[4]):
        end = max(end, done) + NOMINAL["post_ms"][task] / 1000
        completion.append(end)
        latency_ms.append(1000 * (end - release))
    pending = [int(np.count_nonzero(np.asarray(completion) > t))
               - (window_count - t) * sum(rates) for t in (1, 5, 10, window_count)]
    assert np.all(np.asarray(latency_ms) > 0) and len(completion) == window_count * sum(rates)
    return dict(b_rate=b_rate, jobs=len(completion), p50_ms=np.median(latency_ms),
                p95_ms=np.quantile(latency_ms, 0.95), max_ms=max(latency_ms), drained_at_s=end,
                pending_at_1s=pending[0], pending_at_5s=pending[1],
                pending_at_10s=pending[2], pending_at_20s=pending[3], **selected)


def cooling_reference():
    # Independent reference observations transcribed in SOURCES_zh.md.
    rows = []
    capacity, conductance = thermal_network(5, NOMINAL)
    for label, ambient, watts, measured, time_s in (
        ("enclosure_yolov8s", 40, 19.1, 75, None),
        ("enclosure_stress", 40, 36.5, 95.6, 9000),
    ):
        for mix in (0, 0.5, 1):
            # Illustrative hottest source share only. Power domains and fan differ.
            heat = np.array([0, mix * watts, 0, (1 - mix) * watts, 0])
            _, equilibrium, tau = exact_trace(heat, NOMINAL, ambient, 5, np.full(5, ambient), np.array([0, 120]))
            rows.append(dict(reference=label, ambient_c=ambient, reported_w=watts,
                             reported_temp_c=measured, reported_time_to_event_s=time_s,
                             hypothetical_hot_node_share=mix, modeled_steady_c=max(equilibrium[:3]),
                             modeled_tau_s=tau, reported_apparent_r_k_per_w=(measured - ambient) / watts))
    rows.append(dict(reference='opennav_agx_orin', reported_w=31.34, reported_temp_c=63.10,
                     reported_gpu_max_c=61.40, reported_log_duration_s=900))
    return rows


def main(output):
    output.mkdir(parents=True, exist_ok=True)
    checks = run_checks()
    inputs_and_single_job(output)
    capacities, pairs, held, sensitivities, events, trace_data = [], [], [], [], [], {}
    options_by_name = dict(scenarios())
    trace_names = {"nominal", "r_jp_lump_2", "r_pa_2", "temp_coeff_per_k_1", "temp_coeff_per_k_2",
                   "capacity_scale_1", "capacity_scale_2", "joint_cooling", "joint_cooling_leakage"}
    for name, options in options_by_name.items():
        for b_rate in B_RATES:
            data = candidates(b_rate, options)
            assert np.isfinite(data["avg"]).all() and np.all(data["avg"] >= 0)
            assert np.all(data["phase_w"][data["capacity"]] <= data["cap_peak"][data["capacity"]] + TOL)
            if name in trace_names:
                trace_data[name, b_rate] = data
            if name == "nominal":
                capacities.extend(capacity_rows(data, b_rate, "A"))
                capacities.extend(capacity_rows(candidates(b_rate, NOMINAL, ("M", "B")), b_rate, "M"))
                pairs.extend(fixed_pairs(data, b_rate))
                held.extend(same_quota_pairs(data, b_rate))
                feasible = data["capacity"] & data["budget"]
                for m in range(len(MAPPINGS)):
                    i = selection(data, feasible & (data["mapping"] == m), data["phase_w"])
                    if i is not None:
                        events.append(event_check(data, i, b_rate))
            for nodes in NODES:
                for ambient in AMBIENTS:
                    sensitivities.append(summarize(data, options, name, b_rate, nodes, ambient))
    trace, summary, horizons = traces_and_horizons(trace_data, options_by_name)
    write_data(output, "capacity", capacities)
    write_data(output, "frequency_pairs", pairs)
    write_data(output, "held_quota_pairs", held)
    write_data(output, "sensitivity", sensitivities)
    write_data(output, "fifo_witness", events)
    write_data(output, "thermal_trace", trace)
    write_data(output, "thermal_summary", summary)
    write_data(output, "thermal_horizon", horizons)
    write_data(output, "external_thermal_check", cooling_reference())
    checks.update(scenarios=len(options_by_name), sensitivity_rows=len(sensitivities),
                  quota_pair_rows=len(pairs), trace_rows=len(trace), event_witnesses=len(events))
    (output / "checks.json").write_text(json.dumps(checks, indent=2) + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=HERE / "results")
    main(parser.parse_args().out)
