"""Mean-power history study, with continuous interval bounds for each quota."""

from functools import lru_cache
from itertools import product

import numpy as np

from thermal import (AMBIENTS, EXTERNAL, LOADS, MODEL_SPECS, PROTOCOL, TOL, Dynamics,
                     action, mvp, network, stage_node_fields, valid_indices)

HORIZONS = PROTOCOL["horizon_s"]


def interval_status(initial, delta, positive, kernel, start, end, resolution):
    """Return 1/0/-1 for continuously safe, proven above limit, or unresolved."""
    lower_kernel, upper_kernel = kernel(start), kernel(end)
    left = (initial + delta @ lower_kernel)[:, :3]
    right = (initial + delta @ upper_kernel)[:, :3]
    upper = left + positive @ np.maximum(0, upper_kernel[:, :3] - lower_kernel[:, :3])
    status = np.full(delta.shape[0], -1, dtype=np.int8)
    status[(upper.max(axis=1) <= mvp.LIMIT - TOL)] = 1
    status[np.maximum(left, right).max(axis=1) > mvp.LIMIT + TOL] = 0
    pending = np.flatnonzero(status == -1)
    if len(pending) and end - start > resolution:
        mid = (start + end) / 2
        first = interval_status(initial, delta[pending], positive[pending], kernel, start, mid, resolution)
        second = interval_status(initial, delta[pending], positive[pending], kernel, mid, end, resolution)
        status[pending] = np.where((first == 0) | (second == 0), 0,
                                   np.where((first == 1) & (second == 1), 1, -1))
    return status


def canonical_frequency_and_quota_codes(data, idx, rate):
    gpu, dla = data["gpu"][idx], data["dla"][idx]
    a, b = data["a"][idx], data["b"][idx]
    on_dla = a + b
    freq = np.column_stack((np.where(on_dla == rate + mvp.CONFIG["loads"]["A_per_s"], 0, gpu),
                            np.where(on_dla == 0, 0, dla)))
    quota = np.column_stack((a, b))
    return np.unique(freq, axis=0, return_inverse=True)[1], np.unique(quota, axis=0, return_inverse=True)[1]


def start_profiles(net, ambient, all_data):
    cold_heat = np.zeros(len(net.c))
    yield "cold", cold_heat, {}
    for tag, rate in zip(("light", "medium"), LOADS[:2]):
        data = all_data[rate]
        idx = valid_indices(data)
        heat = net.power(data["avg"][idx])
        temp = mvp.steady(heat, ambient, net.g, 0)
        peaks = temp[:, :3].max(axis=1)
        safe = np.flatnonzero(peaks <= mvp.LIMIT + TOL)
        energy = np.argmin(data["phase_w"][idx])
        yield tag + "_energy", heat[energy], action(data, idx[energy])
        if safe.size:
            cool = safe[np.lexsort((data["phase_w"][idx[safe]], peaks[safe]))[0]]
            load_balance = data["occupied"][idx[safe], 2:].max(axis=1)
            balance = safe[np.lexsort((data["phase_w"][idx[safe]], load_balance))[0]]
            yield tag + "_coolest", heat[cool], action(data, idx[cool])
            yield tag + "_balanced", heat[balance], action(data, idx[balance])


def horizon_grid(net, ambient, all_data, capacity_case):
    heavy = all_data[LOADS[-1]]
    idx = valid_indices(heavy)
    freq, quota = canonical_frequency_and_quota_codes(heavy, idx, LOADS[-1])
    watts = heavy["phase_w"][idx]
    heat = net.power(heavy["avg"][idx])
    dynamics = Dynamics.from_network(net)

    @lru_cache(maxsize=None)
    def kernel(seconds):
        return dynamics.kernel(seconds)[0]

    rows, masks = [], {}
    for profile, source, prior in start_profiles(net, ambient, all_data):
        initial = mvp.steady(source[None, :], ambient, net.g, 0)[0]
        delta = heat - source
        positive = np.maximum(0, delta)
        current = np.full(len(idx), int(initial[:3].max() <= mvp.LIMIT + TOL), dtype=np.int8)
        start = 0
        for end in HORIZONS:
            candidate = np.flatnonzero(current != 0)
            states = interval_status(initial, delta[candidate], positive[candidate], kernel, start, end,
                                     PROTOCOL["mean_thermal_interval_resolution_s"])
            current[candidate] = np.where(states == 0, 0,
                                          np.where((current[candidate] == 1) & (states == 1), 1, -1))
            start = end
            accepted = current == 1
            masks[profile, end] = accepted
            rows.append(dict(model=net.label, ambient_c=ambient, rpa_k_per_w=net.rpa,
                             capacity_case=capacity_case, history=profile, heavy_s=end, n_domain=len(idx),
                             n_safe=int(accepted.sum()), n_unresolved=int((current == -1).sum()),
                             n_unsafe=int((current == 0).sum()), n_clock_pairs=len(np.unique(freq[accepted])),
                             n_quotas=len(np.unique(quota[accepted])), initial_hotspot_c=max(initial[:3]),
                             **stage_node_fields(initial, net, "initial_"),
                             **{"prior_" + key: value for key, value in prior.items()}))
            if accepted.any():
                safe = np.flatnonzero(accepted)
                best = safe[np.argmin(watts[safe])]
                terminal = initial + delta[best] @ kernel(end)
                rows[-1].update(action(heavy, idx[best]) | dict(energy_j_per_window=watts[best],
                                                               end_hotspot_c=max(terminal[:3]))
                                | stage_node_fields(terminal, net, "end_"))
    for row in rows:
        end, profile = row["heavy_s"], row["history"]
        membership = masks[profile, end]
        cold = masks["cold", end]
        row.update(accepted_only_after_history=int((membership & ~cold).sum()),
                   accepted_only_from_cold=int((cold & ~membership).sum()))
        if profile.endswith(("_balanced", "_coolest")):
            prior_energy = masks[profile.split("_")[0] + "_energy", end]
            row.update(gained_vs_prior_energy=int((membership & ~prior_energy).sum()),
                       lost_vs_prior_energy=int((prior_energy & ~membership).sum()),
                       gained_clock_pairs_vs_prior_energy=len(np.setdiff1d(freq[membership], freq[prior_energy])),
                       lost_clock_pairs_vs_prior_energy=len(np.setdiff1d(freq[prior_energy], freq[membership])),
                       gained_quotas_vs_prior_energy=len(np.setdiff1d(quota[membership], quota[prior_energy])),
                       lost_quotas_vs_prior_energy=len(np.setdiff1d(quota[prior_energy], quota[membership])))
    return rows


def sequence(net, ambient, all_data):
    dyn = Dynamics.from_network(net)
    initial = np.full(len(net.c), ambient, dtype=float)
    start = 0
    rows = []
    for stage, (rate, duration) in enumerate(zip(PROTOCOL["sequence_b_per_s"],
                                                PROTOCOL["sequence_duration_s"]), start=1):
        data = all_data[rate]
        valid = valid_indices(data)
        selected = valid[np.argmin(data["phase_w"][valid])]
        heat = net.power(data["avg"][selected])
        equilibrium = mvp.steady(heat[None, :], ambient, net.g, 0)[0]
        for seconds in range(duration + 1):
            state = dyn.advance(initial, heat, seconds, ambient)
            rows.append(dict(model=net.label, ambient_c=ambient, rpa_k_per_w=net.rpa, stage=stage,
                             b_rate=rate, t_s=start + seconds, hotspot_c=max(state[:3]),
                             steady_hotspot_c=max(equilibrium[:3]), **action(data, selected),
                             **stage_node_fields(state, net)))
        next_initial = dyn.advance(initial, heat, duration, ambient)
        assert np.allclose(next_initial, [rows[-1][node+"_c"] for node in net.names], atol=TOL)
        initial = next_initial
        start += duration
    return rows


def run_history(all_data):
    rows, traces = [], []
    for label, ambient, resistance in product(MODEL_SPECS, AMBIENTS, EXTERNAL):
        net = network(label, resistance)
        rows.extend(horizon_grid(net, ambient, all_data, "nominal"))
        traces.extend(sequence(net, ambient, all_data))
    for label, (ambient, resistance), (case, (fraction, scale)) in product(
        ("tdg_equal", "tdg_shared", "tdg_bypass"), PROTOCOL["representative_ambient_rpa"],
        PROTOCOL["capacity_sensitivity"].items()
    ):
        net = network(label, resistance, fraction, scale)
        rows.extend(horizon_grid(net, ambient, all_data, case))
    return rows, traces
