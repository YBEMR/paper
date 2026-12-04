"""Build the registered five-source RC family and replay frozen P1 inputs."""
import csv
import gzip
import hashlib
from itertools import product

import numpy as np
from scipy.linalg import eigh
from scipy.optimize import brentq

from thermal import HERE, Network, read_json, write_csv, write_json

REG = read_json("XAVIER_STUDY.json")
F = REG["family"]
NODES = F["nodes"]
SOURCE_MAP = np.eye(len(NODES))[:, :5]
R_CA = 1 / F["B"]["aggregate_G_W_K"]
TAU_B = F["B"]["aggregate_C_J_K"] * R_CA
PAIRS = ((0, 1), (1, 2), (2, 1))


def build(variant, boundary, local_tau):
    resistances = F["local_R_K_W"][variant]
    external = F["A"]["external_R_K_W"] if boundary == "A" else R_CA - .35
    target = F["A"]["slow_target_s"] if boundary == "A" else TAU_B
    links = [(node, "spread", 1 / r, "E: chosen local branch")
             for node, r in zip(F["junctions"], resistances)]
    fraction = F["ttp_to_sink_fraction"]
    links += [
        ("spread", "TTP", 1 / F["spread_ttp_R_K_W"], "E: conditional TDG closure"),
        ("TTP", "sink", 1 / (fraction * external), "E: external series allocation"),
        ("sink", "ambient", 1 / ((1 - fraction) * external), "E: external series allocation"),
    ]
    caps = [local_tau / r for r in resistances] + [F["spread_C_J_K"], F["TTP_C_J_K"]]
    provisional = Network(NODES, caps + [1.], links)

    def slow(sink_cap):
        # Largest reciprocal pole of C dx/dt = -Kx.
        values = eigh(np.diag(caps + [sink_cap]), provisional.k, eigvals_only=True)
        return values[-1]

    if slow(0) >= target:
        raise ValueError("TTP and local masses alone exceed the registered dominant time scale")
    sink = brentq(lambda c: slow(c) - target, 0., target / external * 3.)
    net = Network(NODES, caps + [sink], links)
    return net, external, target


def p1():
    frozen = read_json("p1_frozen.json")
    k = np.asarray(frozen["G_W_K"])
    names = frozen["nodes"]
    links = [(names[i], names[j], -k[i, j], "P1") for i in range(4)
             for j in range(i + 1, 4) if k[i, j] < 0]
    links += [(n, "ambient", g, "P1") for n, g in zip(names, k.sum(axis=1))]
    net = Network(names, frozen["C_J_K"], links)
    project = np.array([[.5, 0, 0], [.5, 0, 0], [0, 1, 0], [0, 0, 1]])
    return net, project


def board_check(variant):
    # Separate CFD-style split reference with insulated top exterior and
    # five-source balanced load. The shared equivalent branch closes its DC
    # response at a fixed PCB reference temperature, not an added family edge.
    local = F["local_R_K_W"][variant]
    branch = F["theta_jb_K_W"] - max(local) / 5
    thermal = Network(F["junctions"] + ["spread"], [1.] * 6, [
        *[(node, "spread", 1 / r, "E") for node, r in zip(F["junctions"], local)],
        ("spread", "ambient", 1 / branch, "E: fixed PCB test reference"),
    ])
    observed = max((thermal.dc @ np.r_[F["balanced"], 0.])[:5])
    return {"equivalent_spread_to_fixed_PCB_R_K_W": branch,
            "observed_hotspot_to_board_K_W": float(observed),
            "residual_K_W": float(observed - F["theta_jb_K_W"]),
            "native_PCB_fraction_in_top_family": 0}


def validation(net, external, target):
    bal = net.dc @ (SOURCE_MAP @ F["balanced"])
    cpu = net.dc @ (SOURCE_MAP @ F["concentrated"])
    r_bal, r_cpu = max(bal[:5]) - bal[6], max(cpu[:5]) - cpu[6]
    x = np.linspace(0., 3., 8)
    q = SOURCE_MAP @ np.array([.4, .5, .1, .2, .3])
    end, residual, _ = net.step_and_balance(x, q, 3.25)
    root_check = net.independent_step(x, q, 3.25)
    diff = np.max(abs(end - root_check))
    audit = {
        "balanced_hotspot_to_TTP_K_W": float(r_bal),
        "CPU_only_hotspot_to_TTP_K_W": float(r_cpu),
        "TDG_balanced_residual_K_W": float(r_bal - .35),
        "TDG_concentrated_residual_K_W": float(r_cpu - .65),
        "TTP_30W_50C": float(50. + 30 * bal[6]),
        "hotspot_30W_50C": float(50. + 30 * max(bal[:5])),
        "TTP_to_ambient_R_K_W": external,
        "dominant_s": float(1 / net.lam.min()),
        "dominant_residual_s": float(1 / net.lam.min() - target),
        "assumed_passive": bool(np.all(net.lam > 0) and np.all(net.dc >= 0)
                               and np.allclose(net.k, net.k.T)),
        "heat_balance_error_J": float(abs(residual)),
        "independent_expm_error_C": float(diff),
    }
    assert audit["assumed_passive"] and diff < 1e-8 and abs(residual) < 1e-8
    np.testing.assert_allclose([r_bal, r_cpu, 1 / net.lam.min()],
                               [.35, .65, target], atol=1e-8, rtol=0)
    return audit


def held_suite(cases):
    ambient = REG["physical"]["ambient_C"]
    times = [.05, .125, .25, 1., 4., *REG["physical"]["durations_s"]]
    rows, shifts, inherited = [], [], []
    for name, (net, loc, output) in cases.items():
        for i in range(3):
            y = net.trajectory(np.zeros(len(net.nodes)), loc[:, i], times)
            for t, row in zip(times, y):
                rows.append([name, i, t, *(output @ row), float(max(row[:len(net.nodes)-3])
                            if len(net.nodes) == 8 else max(row))])
        for i, j in PAIRS[1:]:
            x = net.dc @ loc[:, i]
            y = net.trajectory(x, loc[:, j], times)
            limit = net.dc @ loc[:, j]
            for t, row in zip(times + [None], [*y, limit]):
                shifts.append([name, i, j, t, *(output @ (row - x)),
                               max(row[:5]) - max(x[:5])])
        # Compare the same power and temperature-reset convention across networks.
        for powers in (REG["physical"]["inheritance_watts"], REG["physical"]["high_watts"]):
            for policy in ("carry", "reset"):
                state = np.zeros(len(net.nodes))
                dt = REG["physical"]["scene_s"]
                for j, watts in enumerate(powers):
                    if policy == "reset":
                        state[:] = 0
                    heat = loc @ np.full(3, watts / 3)
                    offsets = np.arange(0., dt + 1)
                    tr = net.trajectory(state, heat, offsets)
                    for t, x in zip(offsets, tr):
                        vals = output @ x + ambient
                        inherited.append([name, powers[0], policy, j + 1, j * dt + t,
                                          *vals, float(max(x[:5])+ambient), bool(np.max(vals)>100.)])
                    state = tr[-1]
    write_csv("five_unit.csv", ("model","source","second","CPU_K","GPU_K","DLA_or_NPU_K","hot_K"), rows)
    write_csv("five_transfer.csv", ("model","from","to","second","CPU_K","GPU_K","DLA_or_NPU_K","hot_delta_K"), shifts)
    write_csv("five_inheritance.csv.gz", ("model","first_W","policy","scene","second","CPU_C","GPU_C",
                                           "DLA_or_NPU_C","hot_C","above_P1_valid_range_100C"), inherited)


def ledger_suite(cases):
    sources = read_json("p1_ledger_sources.json")
    result = []
    for scene, source in sources.items():
        with gzip.open(HERE / f"p1_ledger_{scene}.csv.gz", "rb") as handle:
            raw = handle.read()
        assert hashlib.sha256(raw).hexdigest() == source["event_sha256_uncompressed"]
        records = list(csv.DictReader(raw.decode().splitlines()))
        assert source["event_count"] == len(records)
        for name, (net, loc, _) in cases.items():
            if name == "P1":
                net = Network(net.nodes, source["archived_capacity_J_K"], net.links)
                idle = np.array(source["idle_W_35"])
            else:
                a, b, c, d = source["idle_W_35"]
                idle = loc @ [a + b, c, d]
            x = net.dc @ idle
            peak = max(x[:5])
            energy = 0.
            balance = 0.
            for r in records:
                a, b, c, d = (float(r[f"p35_{n}_W"]) for n in ("CPU1","CPU2","GPU","NPU"))
                power = np.array([a, b, c, d]) if name == "P1" else loc @ [a + b, c, d]
                dt = (int(r["end_tick"]) - int(r["start_tick"])) * source["tick_s"]
                x, residual, value = net.step_and_balance(x, power, dt)
                energy += value
                balance = max(balance, abs(residual))
                peak = max(peak, max(x[:5]))
            result.append([scene, name, len(records), energy, peak+35, balance])
    write_csv("five_p1_ledgers.csv", ("ledger","model","segments","deposited_J","endpoint_peak_C","max_balance_J"), result)


def main():
    main_models, fast_models, checks, transient = {}, {}, {}, []
    cases = {}
    for variant, boundary in product(F["local_R_K_W"], ("A","B")):
        key = variant + "_" + boundary
        for c_id, tau in (("main", F["local_RC_primary_s"]), ("alternative", F["local_RC_alternative_s"])):
            net, external, target = build(variant, boundary, tau)
            payload = net.payload() | {
                "K_W_K": net.k.tolist(), "dc_K_W": net.dc.tolist(), "source_map": SOURCE_MAP.tolist(),
                "source_names": F["junctions"], "observer": {"junctions": list(range(5)), "TTP": 6, "sink": 7},
                "thermal_time_constants_s": sorted((1 / net.lam).tolist()), "local_branch_RC_s": tau,
                "limits": REG["limits"], "external_target_s": target,
            }
            if c_id == "main":
                main_models[key] = payload
                cases[key] = net, SOURCE_MAP[:, :3], np.eye(8)[:3]
            else:
                fast_models[key] = payload
                cases[key + "_alt125"] = net, SOURCE_MAP[:, :3], np.eye(8)[:3]
            checks[f"{key}:{c_id}"] = validation(net, external, target)
            if boundary == "B":
                times = np.array([.05,.125,.25,1,4,16,60,120,179.15,300,600,1200])
                step = net.trajectory(np.zeros(8), SOURCE_MAP @ F["balanced"], times)
                lump = R_CA * (-np.expm1(-times / TAU_B))
                for t, y, z in zip(times, step, lump):
                    transient.append([key,c_id,t,max(y[:5]),np.mean(y[:5]),z,max(y[:5])-z])
    prior, mapping = p1()
    cases["P1"] = prior, mapping, mapping.T
    write_json("five_family_models.json", {"registration": "XAVIER_STUDY.json", "main":main_models,
                                            "alternate_physical_only":fast_models})
    write_json("five_family_checks.json", {"network_checks":checks, "board_only":
               {v:board_check(v) for v in F["local_R_K_W"]}})
    write_csv("five_cauws_shape.csv", ("model","capacity","second","hotspot_K","five_mean_K",
                                       "CAuWS_K","hotspot_minus_CAuWS_K"), transient)
    held_suite(cases)
    ledger_suite(cases)


if __name__ == "__main__":
    main()
