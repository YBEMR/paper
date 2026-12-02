"""Candidate module-level power, serialized resources, and passive thermal networks."""

import json
from pathlib import Path

import numpy as np
from scipy.linalg import expm

CONFIG = json.loads(Path(__file__).with_name("parameters.json").read_text(encoding="utf-8"))
PLATFORM = CONFIG["platform"]
POWER = CONFIG["power"]
THERMAL = CONFIG["thermal"]
TASKS = CONFIG["tasks"]
NOMINAL = CONFIG["nominal"]
GPU = np.array(POWER["gpu_grid_mhz"])
DLA = np.array(POWER["dla_anchors"])[:, 0]
WINDOW = PLATFORM["window_s"]
LIMIT = PLATFORM["limit_c"]
REFERENCE = PLATFORM["reference_c"]
TOL = 1e-10


def bounds(device, frequency):
    table = np.array(POWER[f"{device}_anchors"])
    assert table[0, 0] <= frequency <= table[-1, 0]
    return np.array([np.interp(frequency, table[:, 0], table[:, i]) for i in (1, 2)])


def latency(device, frequency, options, task_names=("A", "B"), tpc=None):
    """Milliseconds. Mode-based shapes are proxies, conditional on selected exponents."""
    index, highest = (0, GPU[-1]) if device == "gpu" else (1, DLA[-1])
    fast = np.array([TASKS[name]["maxn_ms"][index] for name in task_names])
    slow = np.array([TASKS[name]["mode15_ms"][index] for name in task_names])
    low_mode = CONFIG["mode_15w"]
    if device == "gpu":
        # Conditional calibration at reference exponents (1,1). Change one exponent
        # without refitting, because mode data cannot isolate frequency and TPC.
        tpc = PLATFORM["gpu_tpc"] if tpc is None else tpc
        anchor = highest / low_mode["gpu_mhz"] * PLATFORM["gpu_tpc"] / low_mode["tpc"]
        scale = (highest / frequency)**options["gpu_exponent"]
        scale *= (PLATFORM["gpu_tpc"] / tpc)**options["tpc_exponent"]
    else:
        # Re-anchor each DLA shape to both mode observations.
        exponent = options["dla_exponent"]
        anchor = (highest / low_mode["dla_mhz"])**exponent
        scale = (highest / frequency)**exponent
    sensitive = (slow / fast - 1) / (anchor - 1)
    return fast * (1 + sensitive * (scale - 1))


def thermal_network(nodes, options):
    """Return positive diagonal capacities and a symmetric grounded conductance matrix."""
    capacity = np.array(THERMAL[f"cap_j_per_k_{nodes}"], dtype=float)
    capacity *= options["capacity_scale"]
    conductance = np.zeros((nodes, nodes))

    def link(first, second, resistance):
        value = 1 / resistance
        conductance[first, first] += value
        conductance[second, second] += value
        conductance[first, second] -= value
        conductance[second, first] -= value

    for node in range(3):
        link(node, 3, options["r_jp_lump"])
    resistance = options["r_pa"]
    if nodes == 5:
        fraction = THERMAL["plate_sink_r_fraction"]
        link(3, 4, resistance * fraction)
        resistance *= 1 - fraction
    conductance[-1, -1] += 1 / resistance
    return capacity, conductance


def heat_sources(avg_w, options, nodes):
    """Split module increments into local and common heat without changing total W."""
    heat = np.zeros((*avg_w.shape[:-1], nodes))
    heat[..., :4] = POWER["background_w"] * np.array(options["background_fractions"])
    local = options["local_fraction"]
    heat[..., :3] += local * avg_w
    heat[..., 3] += (1 - local) * avg_w.sum(axis=-1)
    assert np.allclose(heat.sum(axis=-1), POWER["background_w"] + avg_w.sum(axis=-1))
    return heat


def steady(heat, ambient, conductance, alpha):
    """Exact equilibrium in degrees C for the chosen affine power law."""
    if alpha == 0:
        return ambient + heat @ np.linalg.inv(conductance)
    matrix = conductance - alpha * heat[..., :, None] * np.eye(conductance.shape[0])
    rhs = heat * (1 + alpha * (ambient - REFERENCE))
    return ambient + np.linalg.solve(matrix, rhs[..., None])[..., 0]


def phase(heat, ambient, capacity, conductance, alpha):
    matrix = (-conductance + np.diag(alpha * heat)) / capacity[:, None]
    equilibrium = steady(heat, ambient, conductance, alpha)
    return matrix, equilibrium


def advance(matrix, equilibrium, initial, time_s):
    return equilibrium + (initial - equilibrium) @ expm(matrix * time_s).T


def service(options, gpu, dla, a_dla, b_dla, a_total, b_total, task_names=("A", "B")):
    """Return total busy seconds for CPU pre/post, GPU, and DLA."""
    on_dla = np.column_stack((a_dla, b_dla))
    total = np.array([a_total, b_total])
    on_gpu = total - on_dla
    handoff = np.array(options["handoff_ms"])
    gpu_compute = latency("gpu", gpu, options, task_names)
    gpu_ms = gpu_compute + handoff
    dla_ms = latency("dla", dla, options, task_names) + handoff
    fallback_ms = options["fallback_fraction"] * gpu_compute
    gpu_busy = on_gpu @ gpu_ms + on_dla @ fallback_ms
    dla_busy = on_dla @ dla_ms
    mixed = (gpu_busy > 0) & (dla_busy > 0)
    multiplier = 1 + options["mixed_slowdown"] * mixed
    accelerator = np.column_stack((gpu_busy, dla_busy)) * multiplier[:, None] / 1000
    cpu = np.array([total @ options["pre_ms"], total @ options["post_ms"]]) / 1000
    return np.column_stack((np.broadcast_to(cpu, (on_dla.shape[0], 2)), accelerator))


def candidates(b_rate, options, task_names=("A", "B")):
    """Enumerate integer quotas and the fixed candidate frequency pairs."""
    a_total = CONFIG["loads"]["A_per_s"] * WINDOW
    b_total = b_rate * WINDOW
    assert int(a_total) == a_total and int(b_total) == b_total
    a_dla, b_dla = (grid.ravel() for grid in np.meshgrid(
        np.arange(int(a_total) + 1), np.arange(int(b_total) + 1), indexing="ij"
    ))
    mapping = np.where(a_dla + b_dla == 0, 0,
                       np.where(a_dla + b_dla == a_total + b_total, 1, 2))
    blocks = []
    for gpu in GPU:
        for dla in DLA:
            busy = service(options, gpu, dla, a_dla, b_dla, a_total, b_total, task_names)
            utilization = busy / WINDOW
            enabled = (busy[:, 2:] > 0) | options["keep_enabled"]
            switch_count = options["switches_per_window"] * enabled
            dwell = switch_count * options["switch_ms"] / 1000
            occupied = utilization.copy()
            occupied[:, 2:] += dwell / WINDOW
            capacity_ok = np.all(occupied <= 1 + TOL, axis=1)
            endpoints = np.array([bounds("gpu", gpu), bounds("dla", dla)])
            low, high = endpoints.T
            enabled_base = options["idle_fraction"] * low
            switch_w = switch_count * options["switch_j"] / WINDOW
            average = enabled * enabled_base
            average += np.minimum(1, utilization[:, 2:]) * (high - enabled_base) + switch_w
            cpu_w = POWER["cpu_high_w"] * np.minimum(1, utilization[:, :2].mean(axis=1))
            avg_w = np.column_stack((cpu_w, average))
            # If two domains switch in a window, reserve both pulse rates at once.
            pulse_rate = np.divide(switch_w * WINDOW, dwell, out=np.zeros_like(dwell), where=dwell > 0)
            nominal_peak = POWER["background_w"] + POWER["cpu_high_w"] + (enabled * high).sum(axis=1)
            peak_70 = nominal_peak + pulse_rate.sum(axis=1)
            cap_peak = (peak_70 * (1 + options["temp_coeff_per_k"] * (LIMIT - REFERENCE))
                        + PLATFORM["budget_reserve_w"])
            blocks.append(dict(a=a_dla, b=b_dla, mapping=mapping,
                               gpu=np.full(a_dla.shape, gpu), dla=np.full(a_dla.shape, dla),
                               occupied=occupied, capacity=capacity_ok, avg=avg_w,
                               phase_w=POWER["background_w"] + avg_w.sum(axis=1),
                               nominal_peak=nominal_peak, cap_peak=cap_peak,
                               budget=cap_peak <= PLATFORM["budget_w"] + TOL))
    return {key: np.concatenate([block[key] for block in blocks]) for key in blocks[0]}


def run_checks():
    assert PLATFORM["cpu_cores"] == 2 and PLATFORM["dla_cores"] == 1
    for name, grid in (("gpu", GPU), ("dla", DLA)):
        spec = np.array(POWER[f"{name}_anchors"])
        computed = np.array([bounds(name, f) for f in grid])
        assert np.all(np.diff(spec[:, 0]) > 0) and np.all(np.diff(computed, axis=0) > 0)
        assert np.all(computed[:, 0] >= 0) and np.all(computed[:, 1] >= computed[:, 0])
        for f, low, high in spec:
            assert np.allclose(bounds(name, f), [low, high])
        medium_frequency, medium_w = POWER[f"{name}_medium_point"]
        low, high = bounds(name, medium_frequency)
        assert low < medium_w < high
        for key in TASKS:
            assert latency(name, grid[0], NOMINAL, (key,))[0] > 0
            actual = latency(name, grid[-1], NOMINAL, (key,))[0]
            assert np.isclose(actual, TASKS[key]["maxn_ms"][0 if name == "gpu" else 1])
            actual_15 = latency(name, CONFIG["mode_15w"][f"{name}_mhz"], NOMINAL, (key,), 3)[0]
            assert np.isclose(actual_15, TASKS[key]["mode15_ms"][0 if name == "gpu" else 1])
    g, d, measured = POWER["joint_point"]
    estimate = POWER["background_w"] + POWER["cpu_high_w"] + bounds("gpu", g)[1] + bounds("dla", d)[1]
    assert abs(estimate - measured) <= PLATFORM["budget_reserve_w"] + TOL
    heat = np.array([4, 18, 3, 11])
    c4, g4 = thermal_network(4, NOMINAL)
    c5, g5 = thermal_network(5, NOMINAL)
    for c, conductance, vector in ((c4, g4, heat), (c5, g5, np.r_[heat, 0])):
        assert np.all(c > 0) and np.linalg.eigvalsh(conductance)[0] > 0
        for alpha in (0, max(CONFIG["one_factor"]["temp_coeff_per_k"])):
            matrix, equilibrium = phase(vector, 45, c, conductance, alpha)
            assert np.max(np.linalg.eigvals(matrix).real) < 0
            assert np.allclose(advance(matrix, equilibrium, equilibrium, 120), equilibrium)
            actual_power = vector * (1 + alpha * (equilibrium - REFERENCE))
            assert np.allclose(conductance @ (equilibrium - 45), actual_power)
            assert np.isclose(conductance.sum(axis=0) @ (equilibrium - 45), actual_power.sum())
            assert np.allclose(advance(matrix, equilibrium, np.full(len(c), 45), 3600), equilibrium)
    assert np.allclose(steady(heat, 45, g4, 0), steady(np.r_[heat, 0], 45, g5, 0)[:4])
    return {"joint_official_w": measured, "joint_sum_w": estimate,
            "joint_delta_w": estimate - measured, "joint_delta_pct": 100 * (estimate / measured - 1)}
