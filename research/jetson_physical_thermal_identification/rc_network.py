"""Passive thermal network and reproducible evidence checks.

Only the published single-lump CAuWS study has numeric dynamic parameters.
Unit checks on L2/L3/L6 deliberately use non-device fixtures.
"""
import json
from pathlib import Path

import numpy as np
from scipy.linalg import eigh, expm


HERE = Path(__file__).resolve().parent


def linear_model(topology, capacities, conductances):
    """Return K, A, B and b such that dx/dt=A@x+B@q+b*Tamb."""
    nodes = topology["nodes"]
    capacity = np.asarray(capacities, dtype=float)
    conductance = np.asarray(conductances, dtype=float)
    if capacity.shape != (len(nodes),) or conductance.shape != (len(topology["links"]),):
        raise ValueError("Expected one capacity per node and one conductance per link.")
    if not (np.all(np.isfinite(capacity) & (capacity > 0))
            and np.all(np.isfinite(conductance) & (conductance > 0))):
        raise ValueError("Capacities and conductances must be positive and finite.")

    k = np.zeros((len(nodes), len(nodes)))
    ambient = np.zeros(len(nodes))
    for (left, right), g in zip(topology["links"], conductance):
        i = nodes.index(left)
        k[i, i] += g
        if right == "ambient":
            ambient[i] += g
        else:
            j = nodes.index(right)
            k[j, j] += g
            k[i, j] -= g
            k[j, i] -= g
    if np.min(eigh(k, eigvals_only=True)) <= 0:
        raise ValueError("Every connected component needs an ambient path.")

    b_heat = np.diag(1 / capacity)
    return k, -b_heat @ k, b_heat, b_heat @ ambient


def step(model, initial, heat_w, ambient_c, duration_s):
    """Propagate exact zero-order-held heat and ambient over one interval."""
    if not np.isfinite(duration_s) or duration_s < 0:
        raise ValueError("The interval must be finite and nonnegative.")
    _, a, b_heat, b_ambient = model
    eq = np.linalg.solve(-a, b_heat @ heat_w + b_ambient * ambient_c)
    return eq + expm(a * duration_s) @ (initial - eq)


def check_energy_balance(system, capacities, initial, heat_w, ambient_c, duration):
    """Compare exact stored energy and input minus ambient heat flow."""
    k, a, b_heat, b_ambient = system
    equilibrium = np.linalg.solve(-a, b_heat @ heat_w + b_ambient * ambient_c)
    final = step(system, initial, heat_w, ambient_c, duration)
    integral_t = equilibrium * duration + np.linalg.solve(a, final - initial)
    energy_into_environment = k.sum(axis=1) @ (integral_t - ambient_c * duration)
    error = abs(capacities @ (final - initial) - (heat_w.sum() * duration
                                                  - energy_into_environment))
    assert error <= 1e-8
    return float(error)


def xavier_steady_witnesses(balanced, concentrated):
    """Show opposite GPU/DLA ordering with the same two TTP constraints.

    Reference load assumptions are illustrative: equal fifths and CPU-only.
    The TTP is fixed. This is the top heat path, without the board path.
    """
    nodes = ["CPU", "GPU", "DLA", "PVA", "DRAM", "spreader"]
    topology = {"nodes": nodes, "links": [[name, "spreader"] for name in nodes[:-1]]
                + [["spreader", "ambient"]]}
    shared = (5 * balanced - concentrated) / 4
    local_cpu = concentrated - shared
    assert shared > 0 and local_cpu > 0
    loads = np.array([np.r_[np.full(5, 0.2), 0.], np.eye(6)[0]])
    witnesses = []
    for gpu_scale, dla_scale in ((0.9, 0.4), (0.4, 0.9)):
        r = np.r_[local_cpu * np.array([1, gpu_scale, dla_scale, 0.55, 0.7]), shared]
        capacities = np.ones(6)
        network = linear_model(topology, capacities, 1 / r)
        dc = np.linalg.inv(network[0])
        gains = (loads @ dc)[:, :5].max(axis=1)
        np.testing.assert_allclose(gains, [balanced, concentrated], atol=1e-12)
        witnesses.append({
            "R_links_K_W": r.tolist(),
            "local_GPU_minus_DLA_diagonal_K_W": float(dc[1, 1] - dc[2, 2]),
            "balanced_and_concentrated_hotspot_K_W": gains.tolist(),
            "energy_balance_error_J": check_energy_balance(
                network, capacities, np.full(6, 25.), loads[1], 25., 0.25),
        })
    return {"illustrative_only": True, "fixed_boundary": "TTP", "topology": topology,
            "witnesses": witnesses}


def run_audit(parameters):
    """Check implementation and compute quantities supported by references."""
    reference = parameters["references"]
    xa = reference["xavier_tdg_example"]
    package = reference["xavier_package"]
    r_sink = ((xa["target_junction_C"] - xa["ambient_C"]) / xa["module_heat_W"]
              - package["balanced_theta_j_tp_K_W"])
    ttp = xa["ambient_C"] + r_sink * xa["module_heat_W"]
    assert np.isclose(r_sink, 0.85) and np.isclose(ttp, 75.5)
    assert ttp <= xa["ttp_limit_C"]

    lump = reference["cauws_single_lump"]
    capacity, g = lump["capacity_J_K"], lump["ambient_conductance_W_K"]
    tau = capacity / g

    # Unit-gain examples illustrate sampling, with hypothetical time constants.
    fast_tau = np.array([0.05, 0.125])
    times = np.array([0.25, 1.0])
    fraction = -np.expm1(-times[:, None] / fast_tau)
    fraction_difference = np.abs(fraction[:, 0] - fraction[:, 1])

    lump_topology = {"nodes": ["lump"], "links": [["lump", "ambient"]]}
    lump_network = linear_model(lump_topology, [capacity], [g])
    lump_balance = check_energy_balance(lump_network, np.array([capacity]),
                                        np.array([25.]), np.array([1.]), 25., 1.)
    fixtures = {}
    for label, topology in parameters["models"].items():
        n = len(topology["nodes"])
        capacities = np.arange(1., n + 1)
        conductances = np.ones(len(topology["links"]))
        system = linear_model(topology, capacities, conductances)
        scaled = linear_model(topology, 2 * capacities, conductances)
        k, a, _, _ = system
        assert np.allclose(k, k.T) and np.array_equal(k, scaled[0])
        assert np.all(a - np.diag(np.diag(a)) >= 0)
        c_sqrt = np.sqrt(capacities)
        symmetric = k / c_sqrt[:, None] / c_sqrt[None, :]
        assert np.min(eigh(symmetric, eigvals_only=True)) > 0

        init = np.full(n, 25.)
        power = np.eye(n)[0]
        warm = step(system, init, power, 25., 1.)
        mixed = step(system, warm, np.eye(n)[1], 25., 1.)
        cooled = step(system, mixed, np.zeros(n), 25., 200.)
        np.testing.assert_allclose(cooled, init, atol=1e-8)
        assert np.all(warm >= init) and np.all(mixed >= init)
        fast = step(system, init, power, 25., 0.25)
        slow = step(scaled, init, power, 25., 0.25)
        assert not np.allclose(fast, slow)
        assert np.all(np.linalg.inv(k) > 0)
        fixtures[label] = {"nodes": n, "conductances": len(conductances),
                           "stable": True, "heating_shifting_cooling_checks": True,
                           "energy_balance_error_J": check_energy_balance(
                               system, capacities, warm, np.eye(n)[1], 25., 1.),
                           "same_dc_when_all_heat_capacities_doubled": True}

    return {
        "scope": "Analytical calculations and implementation checks only",
        "official_balanced_example": {
            "theta_pa_max_K_W": round(r_sink, 8),
            "ttp_C": round(ttp, 8),
            "ttp_limit_margin_C": round(xa["ttp_limit_C"] - ttp, 8),
        },
        "CAuWS_from_published_aggregate_fit": {
            "R_K_W": 1 / g,
            "tau_s": tau,
            "elapsed_to_95_percent_s": -tau * np.log(0.05),
            "unit_heat_step_fraction_0p25s": -np.expm1(-0.25 / tau),
            "energy_balance_error_J": lump_balance,
        },
        "hypothetical_unit_gain_fast_modes": {
            "tau_s": fast_tau.tolist(),
            "time_s": times.tolist(),
            "response_fraction_at_time": fraction.tolist(),
            "absolute_response_fraction_difference": fraction_difference.tolist(),
        },
        "software_fixtures": fixtures,
        "xavier_top_path_steady_feasibility_witnesses": xavier_steady_witnesses(
            package["balanced_theta_j_tp_K_W"], package["concentrated_theta_j_tp_K_W"]),
    }


if __name__ == "__main__":
    params = json.loads((HERE / "parameters.json").read_text(encoding="utf-8-sig"))
    results = run_audit(params)
    (HERE / "numerical_checks.json").write_text(
        json.dumps(results, indent=2, allow_nan=False) + "\n", encoding="utf-8", newline="\n"
    )
