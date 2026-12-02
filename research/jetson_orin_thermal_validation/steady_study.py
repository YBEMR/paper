"""Enumerate the complete preregistered steady-state grid."""

from itertools import product
import numpy as np

from thermal import (AMBIENTS, EXTERNAL, LOADS, MODEL_SPECS, PROTOCOL, TOL, action,
                     budget, check_steady, inherited_inputs, mvp, network, stage_node_fields,
                     valid_indices)


def pareto(watts, peaks):
    order = np.lexsort((peaks, watts))
    previous_best = np.r_[np.inf, np.minimum.accumulate(peaks[order])[:-1]]
    return order[peaks[order] < previous_best - TOL]


def optimal_index(score, secondary):
    """Choose a deterministic optimum under a lexicographic tie-break."""
    return np.lexsort((secondary, score))[0]


def run_steady(all_data):
    rows, fronts, clouds, cpu_rows = [], [], [], []
    grid = product(MODEL_SPECS, EXTERNAL, PROTOCOL["temperature_power_coeff_per_k"],
                   PROTOCOL["whole_module_power_multiplier"], LOADS)
    for label, resistance, alpha, multiplier, rate in grid:
        net = network(label, resistance)
        data = all_data[rate]
        idx = valid_indices(data, alpha, multiplier)
        heat = net.power(data["avg"][idx], multiplier)
        assert np.allclose(heat.sum(axis=1), multiplier * data["phase_w"][idx])
        for ambient in AMBIENTS:
            base = dict(model=label, ambient_c=ambient, rpa_k_per_w=resistance, b_rate=rate,
                        alpha_per_k=alpha, power_multiplier=multiplier)
            if not idx.size:
                rows.append(base | dict(status="no_capacity_or_budget", n_domain=0))
                continue
            temp = mvp.steady(heat, ambient, net.g, alpha)
            watts, residual = check_steady(net, heat, temp, ambient, alpha)
            peaks = temp[:, :3].max(axis=1)
            above = peaks > mvp.LIMIT + TOL
            safe = np.flatnonzero(~above)
            low = optimal_index(watts, peaks)
            cool = optimal_index(peaks, watts)
            feasible = safe[optimal_index(watts[safe], peaks[safe])] if safe.size else None
            status = ("inactive" if not above[low] else "active_feasible" if safe.size else "infeasible")
            real = dict(n_capacity=int(data["capacity"].sum()), n_domain=len(idx), n_safe=len(safe),
                        status=status, residual_w=residual)
            if feasible is not None:
                low_action, safe_action = (action(data, idx[i]) for i in (low, feasible))
                real.update(energy_delta_j=watts[feasible] - watts[low],
                            quota_changed=any(safe_action[key] != low_action[key] for key in ("a_dla", "b_dla")),
                            frequency_changed=any(safe_action[key] != low_action[key]
                                                  for key in ("gpu_mhz", "dla_mhz")))
            for key, point in (("energy", low), ("coolest", cool), ("safe", feasible)):
                if point is None:
                    continue
                record = action(data, idx[point]) | stage_node_fields(temp[point], net)
                record.update(energy_j=watts[point], hotspot_c=peaks[point], margin_c=mvp.LIMIT - peaks[point],
                              cap_screen_w=budget(data["nominal_peak"][idx[point]], alpha, multiplier))
                real.update({f"{key}_{name}": value for name, value in record.items()})
            rows.append(base | real)
            frontier = pareto(watts, peaks)
            fronts.extend(base | action(data, idx[i]) | dict(energy_j=watts[i], hotspot_c=peaks[i],
                                                                   safe=not above[i]) for i in frontier)
            if ambient == 45 and rate == 100 and alpha == 0 and multiplier == 1:
                # Plot a deterministic subset, while the frontier is from the full domain.
                draw = np.unique(np.r_[np.linspace(0, idx.size - 1, min(600, idx.size), dtype=int),
                                       frontier, low, cool])
                clouds.extend(base | dict(energy_j=watts[i], hotspot_c=peaks[i]) for i in draw)
    for case, pre_ms in PROTOCOL["cpu_pre_sensitivity_ms"].items():
        for rate, data in inherited_inputs({"pre_ms": pre_ms}).items():
            idx = valid_indices(data)
            record = dict(case=case, b_rate=rate, cpu_pre_util=data["occupied"][0, 0],
                          n_capacity=int(data["capacity"].sum()), n_domain=len(idx))
            if idx.size:
                i = idx[np.argmin(data["phase_w"][idx])]
                record.update(action(data, i) | dict(energy_j=data["phase_w"][i]))
            cpu_rows.append(record)
    assert len(rows) == len(MODEL_SPECS) * len(EXTERNAL) * len(AMBIENTS) * len(LOADS) * 9
    return rows, fronts, clouds, cpu_rows
