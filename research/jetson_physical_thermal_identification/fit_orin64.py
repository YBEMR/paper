"""Reproduce the cross-SKU Orin64 forward temperature screening.

Fit 0–599 s and evaluate 600–899 s of one mixed-load record. The fitted
positive RC coefficients are effective for these rail inputs and this run.
"""
import hashlib
import json
from pathlib import Path

import numpy as np
from scipy.linalg import eigh
from scipy.optimize import least_squares
from scipy.signal import lfilter

from rc_network import linear_model


HERE = Path(__file__).resolve().parent
BLOB = "b35c894a987a29e1de0f555f0a02dcf35b350b47"
RAILS = [
    "power_vdd_cpu_cv_mw",
    "power_vdd_gpu_soc_mw",
    "power_vin_sys_5v0_mw",
    "power_vddq_vdd2_1v8ao_mw",
]
TOPOLOGIES = {
    "single_board": {"nodes": ["SoC"], "links": [["SoC", "ambient"]]},
    "coupled_rails": {
        "nodes": ["CPU", "GPU"],
        "links": [["CPU", "GPU"], ["CPU", "ambient"], ["GPU", "ambient"]],
    },
}


def load_trace():
    raw = (HERE / "data/opennav_orin64_system_metrics.json").read_bytes()
    blob = hashlib.sha1(f"blob {len(raw)}\0".encode() + raw).hexdigest()
    if blob != BLOB:
        raise ValueError(f"Unexpected source Git blob {blob}")
    report = json.loads(raw)
    samples = report["samples"]
    seconds = np.array([s["timestamp"] - report["start_time"] for s in samples])
    assert len(seconds) == report["actual_samples"] and np.all(np.diff(seconds) > 0)
    observations = np.array([[s.get(k, np.nan) for k in ("cpu_temp", "gpu_temp")]
                             for s in samples])
    rails = np.array([[s[k] for k in RAILS] for s in samples]) / 1000
    board = np.array([[s["board_power_w"]] for s in samples])
    gpu_busy = np.array([s["gpu_util"] > 0 for s in samples])
    gpu_observed = np.isfinite(observations[:, 1])
    grid = np.arange(report["duration_sec"])
    last_sample = np.searchsorted(seconds, grid, side="right") - 1
    assert seconds[0] == 0 and seconds[-1] == grid[-1]
    temperatures = np.full((len(grid), 2), np.nan)
    temperatures[seconds] = observations
    return temperatures, board[last_sample], rails[last_sample, :2], {
        "raw_sha256": hashlib.sha256(raw).hexdigest(),
        "source_git_blob": blob,
        "raw_samples": len(seconds),
        "missing_timestamp_seconds": np.setdiff1d(grid, seconds).tolist(),
        "missing_sensor_rows_at_source_timestamps":
            dict(zip(("CPU", "GPU"), (~np.isfinite(observations)).sum(axis=0).tolist())),
        "GPU_temperature_available_by_utilization": {
            "positive_utilization": [int((gpu_busy & gpu_observed).sum()), int(gpu_busy.sum())],
            "zero_utilization": [int((~gpu_busy & gpu_observed).sum()), int((~gpu_busy).sum())],
        },
        "rail_sum_disagreement_from_board_power_max_W":
            float(np.max(np.abs(rails.sum(axis=1) - board[:, 0]))),
        "two_input_rail_fit_interval_correlation":
            float(np.corrcoef(rails[seconds < 600, :2].T)[0, 1]),
        "two_input_rail_fit_interval_std_W": rails[seconds < 600, :2].std(axis=0).tolist(),
        "ram_total_MiB": float(samples[0]["ram_total_mb"]),
        "observed_range_W": [float(np.min(board)), float(np.max(board))],
    }


def unpack(z, topology):
    n = len(topology["nodes"])
    g_end = n + len(topology["links"])
    return np.exp(z[:n]), np.exp(z[n:g_end]), z[g_end:]


def propagate(z, topology, power, reference, initial_observation):
    # Increments around a fitted equilibrium absorb stationary ambient/background
    # terms. This is equivalent to a linear RC with fixed bias input.
    c, g, levels = unpack(z, topology)
    if len(c) == 1:
        initial = np.array([initial_observation.mean()])
        equilibrium = levels[:1]
        offsets = np.array([levels[1], -levels[1]])
    else:
        initial, equilibrium = initial_observation, levels
        offsets = np.zeros(2)
    k, _, _, _ = linear_model(topology, c, g)
    root_c = np.sqrt(c)
    rates, vectors = eigh(k / root_c[:, None] / root_c[None, :])
    decay = np.exp(-rates)
    modal_input = ((power[:-1] - reference) / root_c) @ vectors
    increment = modal_input * (-np.expm1(-rates) / rates)
    z0 = ((initial - equilibrium) * root_c) @ vectors
    trajectory = np.empty((len(power), len(c)))
    trajectory[0] = z0
    for i, pole in enumerate(decay):
        trajectory[1:, i], _ = lfilter([1.], [1., -pole], increment[:, i],
                                      zi=[pole * z0[i]])
    return (trajectory @ vectors.T) / root_c + equilibrium + offsets


def fit(topology, power, observed, reference):
    n = len(topology["nodes"])
    m = len(topology["links"])
    levels = np.nanmean(observed, axis=0)
    if n == 1:
        levels = np.array([levels.mean(), (levels[0] - levels[1]) / 2])
    lower = np.r_[np.log([0.03] * n + [0.001] * m), [0, -30 if n == 1 else 0]]
    upper = np.r_[np.log([5000] * n + [30] * m), [120, 30 if n == 1 else 120]]
    valid = np.isfinite(observed)
    valid[0] = False

    def residual(z):
        return (propagate(z, topology, power, reference, observed[0]) - observed)[valid]

    solutions = []
    for capacity, conductance in ((0.3, 1), (5, 1), (50, 2), (400, 4)):
        start = np.r_[np.log([capacity] * n + [conductance] * m), levels]
        solutions.append(least_squares(residual, start, bounds=(lower, upper),
                                       x_scale="jac", max_nfev=400))
    solution = min(solutions, key=lambda candidate: candidate.cost)
    if not solution.success:
        raise RuntimeError(solution.message)
    c, g, equilibrium = unpack(solution.x, topology)
    k, a, _, _ = linear_model(topology, c, g)
    check = check_physics(k, c)
    dc = np.linalg.inv(k)
    return solution.x, {
        "C_effective_J_K": c.tolist(),
        "G_effective_W_K_in_topology_link_order": g.tolist(),
        "topology": topology,
        "DC_K_W_per_assumed_heat_input": dc.tolist(),
        "time_constants_s": sorted((-1 / np.linalg.eigvals(a)).tolist()),
        "power_reference_W": reference.tolist(),
        "fit_equilibrium_and_sensor_offset_C": equilibrium.tolist(),
        "jacobian_singular_values": np.linalg.svd(solution.jac, compute_uv=False).tolist(),
        "parameters_on_search_bound_zero_based": np.flatnonzero(solution.active_mask).tolist(),
        "thermal_checks": check,
    }


def check_physics(k, c):
    """Check incremental energy balance for a signed load perturbation."""
    root_c = np.sqrt(c)
    rates, vec = eigh(k / root_c[:, None] / root_c[None, :])
    dc = np.linalg.inv(k)
    assert np.all(c > 0) and np.all(rates > 0) and np.all(dc >= 0)
    assert np.allclose(k, k.T)
    assert np.all(k - np.diag(np.diag(k)) <= 0)
    assert np.all(k.sum(axis=1) >= -1e-12)
    z0 = np.arange(len(c), dtype=float) + 0.25
    q = np.linspace(2., -1., len(c))
    duration = 3.
    eq = dc @ q
    modes = (root_c * (z0 - eq)) @ vec
    transition = np.exp(-rates * duration)
    final = eq + ((modes * transition) @ vec.T) / root_c
    integral = eq * duration + ((modes * -np.expm1(-rates * duration) / rates) @ vec.T) / root_c
    err = abs(c @ (final - z0) - (q.sum() * duration - (k.sum(axis=1) @ integral)))
    assert err <= 1e-9
    return {"passive": True, "stable": True, "energy_balance_error_J": float(err)}


def metrics(y, estimate):
    output = {}
    for i, name in enumerate(("CPU", "GPU")):
        valid = np.isfinite(y[:, i])
        actual, predicted = y[valid, i], estimate[valid, i]
        difference = predicted - actual
        output[name] = {
            "n": int(valid.sum()),
            "MAE_C": float(np.abs(difference).mean()),
            "RMSE_C": float(np.sqrt(np.mean(difference**2))),
            "observed_peak_C": float(actual.max()),
            "predicted_peak_C": float(predicted.max()),
            "observed_minus_predicted_peak_C": float(actual.max() - predicted.max()),
            "worst_pointwise_underprediction_C": float(np.max(-difference)),
            "mean_error_last_60_grid_s_C": float(np.nanmean(estimate[-60:, i] - y[-60:, i])),
        }
    return output


def run():
    temp, board, rails, data_info = load_trace()
    fit_stop, holdout_start = 600, 600
    first_fit = int(np.flatnonzero(np.isfinite(temp[:fit_stop]).all(axis=1))[0])
    first_test = holdout_start + int(np.flatnonzero(
        np.isfinite(temp[holdout_start:]).all(axis=1))[0])
    train = slice(first_fit, fit_stop)
    test = slice(first_test, len(temp))
    results = {
        "scope": "64GB comparator only, one run with a chronological holdout",
        "data": data_info,
        "first_training_second": first_fit,
        "last_training_second": fit_stop - 1,
        "first_test_initial_temperature_second": first_test,
        "first_scored_test_second": first_test + 1,
        "last_scored_test_second": len(temp) - 1,
        "late_holdout_first_second": 750,
        "models": {},
    }
    persistence = np.broadcast_to(temp[first_test], temp[test].shape)
    results["models"]["persistence"] = {"holdout": metrics(temp[test][1:], persistence[1:])}
    for label, power in (("single_board", board), ("coupled_rails", rails)):
        topology = TOPOLOGIES[label]
        reference = power[train].mean(axis=0)
        z, entry = fit(topology, power[train], temp[train], reference)
        fit_prediction = propagate(z, topology, power[train], reference, temp[first_fit])
        holdout_prediction = propagate(z, topology, power[test], reference, temp[first_test])
        entry["fit"] = metrics(temp[train][1:], fit_prediction[1:])
        entry["holdout"] = metrics(temp[test][1:], holdout_prediction[1:])
        late = results["late_holdout_first_second"] - first_test
        entry["holdout_early_MAE_C"] = {name: item["MAE_C"] for name, item in
            metrics(temp[test][1:late], holdout_prediction[1:late]).items()}
        entry["holdout_late_MAE_C"] = {name: item["MAE_C"] for name, item in
            metrics(temp[test][late:], holdout_prediction[late:]).items()}

        # The board exporter does not expose sensor integration windows.
        # Refit with the alternative one-sample alignment on each split;
        # keep it separate instead of selecting alignment on the holdout.
        train_next = np.vstack([power[first_fit + 1:fit_stop], power[fit_stop - 1]])
        test_next = np.vstack([power[first_test + 1:], power[-1]])
        ref_alt = train_next.mean(axis=0)
        z_alt, alt = fit(topology, train_next, temp[train], ref_alt)
        prediction_alt = propagate(z_alt, topology, test_next, ref_alt, temp[first_test])
        entry["alternate_alignment"] = {
            "time_constants_s": alt["time_constants_s"],
            "holdout": metrics(temp[test][1:], prediction_alt[1:]),
        }
        results["models"][label] = entry
    return results


if __name__ == "__main__":
    (HERE / "orin64_cross_sku_results.json").write_text(
        json.dumps(run(), indent=2, allow_nan=False) + "\n", encoding="utf-8", newline="\n")
