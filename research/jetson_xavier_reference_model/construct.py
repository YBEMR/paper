"""Generate the pre-registered thermal network family and reference residuals."""
import itertools

import numpy as np
from scipy.linalg import eigh
from scipy.optimize import brentq

from thermal import Network, read_json


def fixed_boundary_matrix(nodes, links, ground):
    """Remove the isothermal reference; all omitted exterior ports are adiabatic."""
    active = [node for node in nodes if node != ground]
    grounded = [(a, "ambient" if b == ground else b, g, e)
                for a, b, g, e in links if a != ground]
    return Network(active, np.ones(len(active)), grounded)


def build_models(reg):
    tdg, cauws, geo, common = (reg[key] for key in ("official", "cauws", "geometry", "common"))
    die = common["junction_nodes"]
    balanced = np.array(common["reference_profiles"]["balanced"])
    normal = tdg["theta_jp_distributed_K_W"]
    concentrated = tdg["theta_jp_cpu_K_W"]
    vertical_g = 1 / (len(die) * normal)
    cpu_g = ((1 - 1/len(die)) / (concentrated - normal) - vertical_g) / len(die)
    theta_pa = (tdg["design_Tj_goal_C"] - tdg["design_Ta_C"]) / tdg["design_Q_W"] - normal
    sink_link_share = common["external_fixed_R_fraction"]
    target_tau = cauws["C_J_K"] / cauws["g_W_K"]
    target_dc = 1 / cauws["g_W_K"]
    models, checks, parameter_rows = {}, [], []
    for label, options in reg["choices"].items():
        package = [(name, "TTP", vertical_g, "conditioned on TDG 0.35 and chosen equal split")
                   for name in die]
        package += [("CPU", node, cpu_g, "conditioned on TDG 0.65 and symmetric CPU links")
                    for node in die[1:]]
        package += [(a, b, g, "exploratory lateral coupling")
                    for (a, b), g in zip(common["lateral_order"], options["lateral_W_K"])]
        silicon = geo["die_area_m2"] * options["die_mm"] * 1e-3 * geo["si_density_kg_m3"] * geo["si_cp_J_kg_K"]
        ttp = geo["ttp_active_area_m2"] * options["ttp_equivalent_mm"] * 1e-3 * geo["al_density_kg_m3"] * geo["al_cp_J_kg_K"]
        c_package = list(silicon * np.asarray(geo["die_fractions"])) + [ttp]

        # In the top-adiabatic board-reference diagnostic only the common port
        # passes heat to PCB. A unit resistor on that port adds exactly 1 K/W.
        unit_board = ("SoC", "PCB", 1., "temporary unit board link for reconstruction")
        board_nodes = [*die, "TTP", "PCB"]
        temp = fixed_boundary_matrix(board_nodes, [*package, unit_board], "PCB")
        unit_drop = max((temp.dc @ np.r_[balanced, 0.])[:4])
        path_r = tdg["theta_jb_reference_K_W"] - (unit_drop - 1)
        board = ("SoC", "PCB", 1 / path_r, "conditioned on TDG two-resistor reference fixture")
        side = fixed_boundary_matrix(board_nodes, [*package, board], "PCB")
        board_ref = max((side.dc @ np.r_[balanced, 0.])[:4])
        assert abs(board_ref - tdg["theta_jb_reference_K_W"]) < reg["precheck"]["max_absolute_constraint_residual_K_W"]

        def case(with_pcb, r_outer, sink_c, pcb_g=None):
            extra_nodes = ["PCB"] if with_pcb else []
            extra_cap = [options["pcb_C_J_K"]] if with_pcb else []
            links = [*package]
            if with_pcb:
                links.append(board)
            if pcb_g is not None:
                links.append(("PCB", "ambient", pcb_g, "exploratory PCB ventilation"))
            env_evidence = ("conditioned on CAuWS R and declared contact split"
                            if r_outer != theta_pa else "TDG example Rpa split by declared fraction")
            links += [
                ("TTP", "sink", 1/(r_outer*sink_link_share), env_evidence),
                ("sink", "ambient", 1/(r_outer*(1-sink_link_share)), env_evidence),
            ]
            return Network([*die, "TTP", *extra_nodes, "sink"], c_package + extra_cap + [sink_c], links)

        models[label + "_design"] = case(False, theta_pa, options["design_sink_C_J_K"])
        models[label + "_pcb"] = case(True, theta_pa, options["design_sink_C_J_K"])
        models[label + "_vented"] = case(True, theta_pa, options["design_sink_C_J_K"],
                                        common["exploratory_board_sink_G_W_K"])
        r_cauws = target_dc - normal
        def tune(with_pcb):
            trial = case(with_pcb, r_cauws, 1.)
            # Schur-complement the sink at C_sink -> 0; a positive sink C only
            # slows the largest time constant by the generalized Rayleigh quotient.
            k0 = trial.k[:-1,:-1] - np.outer(trial.k[:-1,-1], trial.k[-1,:-1])/trial.k[-1,-1]
            limit = 1/min(eigh(k0/np.outer(trial.root[:-1],trial.root[:-1]), eigvals_only=True))
            if limit >= target_tau:
                return None, limit
            def mismatch(c):
                return 1/min(case(with_pcb,r_cauws,c).lam) - target_tau
            fitted = brentq(mismatch, 1e-7, 300, xtol=1e-11)
            return case(with_pcb,r_cauws,fitted), limit

        models[label + "_cauws"], min_tau = tune(False)
        pcb_fit, min_pcb_tau = tune(True)
        suffixes = ["design", "pcb", "vented", "cauws"]
        if pcb_fit is not None:
            models[label + "_cauws_pcb"] = pcb_fit
            suffixes.append("cauws_pcb")

        for suffix in suffixes:
            name = label + "_" + suffix
            m = models[name]
            unit = np.r_[balanced, np.zeros(len(m.nodes)-4)]
            d = m.dc @ unit
            q_ttp = (d[4]-d[-1]) * m.links[-2][2]
            q_board = sum(m.g[:-1] * d[:-1])
            checks.append((name, board_ref, path_r, d[4], d[:4].mean(), max(d[:4]), 1/min(m.lam),
                           q_ttp, q_board, sum(m.c), m.c[-1] if suffix.startswith("cauws") else None,
                           min_tau,min_pcb_tau,pcb_fit is not None))
            for i, (node, value) in enumerate(zip(m.nodes, m.c)):
                if i < 4:
                    category = "material geometry estimate: assumed die fraction and thickness"
                elif node == "TTP":
                    category = "material geometry estimate: assumed effective aluminum thickness"
                elif suffix.startswith("cauws") and node == "sink":
                    category = "derived surrogate: matches CAuWS slowest pole for these partitions"
                else:
                    category = "exploratory effective capacity"
                parameter_rows.append((name, "C_" + node, value, "J/K", category))
            for a, b, g, reason in m.links:
                parameter_rows.extend([
                    (name, f"G_{a}_{b}", g, "W/K", reason),
                    (name, f"R_{a}_{b}", 1/g, "K/W", "reciprocal of named G"),
                ])

    p1 = read_json("p1_frozen.json")
    k = np.array(p1["G_W_K"])
    names = p1["nodes"]
    links = [(names[i], names[j], -k[i, j], "P1 frozen matrix off-diagonal")
             for i, j in itertools.combinations(range(len(names)), 2)]
    links += [(name, "ambient", v, "P1 frozen matrix row sum") for name, v in zip(names, k.sum(axis=1))]
    models["P1"] = Network(names, p1["C_J_K"], links)
    np.testing.assert_allclose(models["P1"].k, k, atol=1e-15, rtol=0)
    models["CAuWS_lumped"] = Network(["aggregate"], [cauws["C_J_K"]],
                                    [("aggregate", "ambient", cauws["g_W_K"], "CAuWS published fit")])
    parameter_rows += [("P1", f"C_{n}", c, "J/K", "P1 frozen model")
                       for n, c in zip(names, p1["C_J_K"])]
    for key in ("P1", "CAuWS_lumped"):
        for a, b, g, evidence in models[key].links:
            parameter_rows.extend([(key, f"G_{a}_{b}", g, "W/K", evidence),
                                   (key, f"R_{a}_{b}", 1/g, "K/W", "reciprocal of named G")])
    parameter_rows.append(("CAuWS_lumped", "C_aggregate", cauws["C_J_K"], "J/K", "CAuWS published fit"))
    return models, checks, parameter_rows
