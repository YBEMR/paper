"""Construct and screen passive six-node Orin thermal candidates."""

import argparse
import csv
import gzip
from io import StringIO
from dataclasses import dataclass, replace
from itertools import product
import json
from pathlib import Path
import sys

import numpy as np
from scipy.linalg import expm
from scipy.optimize import brentq

HERE = Path(__file__).resolve().parent
OUT = HERE / "results"
REG = json.loads((HERE / "REGISTRATION.json").read_text(encoding="utf8"))
NODES = REG["node_order"]
SERVICE = HERE.parent / "jetson_orin32_service_envelope"
sys.path.insert(0, str(SERVICE))
from envelope import CASES, CapacityModel, write_json
from evidence import Action, Physical, Replay, Thermal, period
from engine import clocks

UNIT = np.eye(6)
GPU, DLA = UNIT[1:3]
TIMES = REG["diagnostic_times_s"]
WARM_SECONDS = 400
BALANCED = np.array([13/48, 13/48, 13/48, 3/16, 0, 0])
CONCENTRATED = UNIT[0]
ANCHORS = REG["reference_r_k_w"]
LATERALS = ((0, 1), (0, 2), (1, 2))


def save(name, data):
    assert data
    OUT.mkdir(exist_ok=True)
    columns = list(dict.fromkeys(key for row in data for key in row))
    with StringIO(newline="") as stream:
        writer = csv.DictWriter(stream, columns, lineterminator="\n")
        writer.writeheader()
        writer.writerows(data)
        payload = stream.getvalue().encode("utf8")
    path = OUT / (name + ".csv")
    if name in ("responses", "event_replay"):
        path = path.with_suffix(".csv.gz")
        payload = gzip.compress(payload, compresslevel=9, mtime=0)
    path.write_bytes(payload)


@dataclass(frozen=True)
class Candidate:
    name: str
    g: np.ndarray
    c: np.ndarray
    bypass: float
    scope: str
    local_r: np.ndarray
    lateral_g: tuple = ()
    common_r: float = .16
    geometry: dict | None = None


def construct(g0, c, name, scope, local, lateral, common, bypass=0., geometry=None):
    g = g0.copy()
    for i, r in enumerate(local):
        edge = UNIT[i] - UNIT[3]
        g += np.outer(edge, edge) * (1/r - 1/.96)
    edge = UNIT[3] - UNIT[4]
    g += np.outer(edge, edge) * (1/common - 1/.16)
    for (a, b), flow in zip(LATERALS, lateral):
        edge = UNIT[a] - UNIT[b]
        g += np.outer(edge, edge) * flow
    return Candidate(name, g, c, bypass, scope, np.asarray(local), tuple(lateral), common, geometry)


def anchor_local(offsets, laterals):
    # Relative rises over the common internal node, with fixed power vectors.
    def response(extra, supply):
        sources = np.diag(1 / (extra + offsets))
        for (i, j), flow in zip(LATERALS, laterals):
            edge = UNIT[i, :3] - UNIT[j, :3]
            sources += flow * np.outer(edge, edge)
        return np.linalg.solve(sources, supply[:3])

    def difference(r):
        return max(response(r, CONCENTRATED)) - max(response(r, BALANCED))

    target = ANCHORS["concentrated_cpu"] - ANCHORS["balanced"]
    r = brentq(lambda x: difference(x) - target, -min(offsets) + 1e-6, 2.5)
    return r + offsets, ANCHORS["balanced"] - max(response(r, BALANCED))


def candidates(key):
    case = CASES[key]
    g = np.array(case["thermal_conductance_w_per_k"])
    c = np.array(case["capacity_j_per_k"])
    redistributed = np.array(REG["redistributed_c_j_k"])
    base = Candidate("frozen", g, c, 0., "frozen-equivalent", np.full(3, .96))
    moved = replace(base, name="capacity_redistributed", c=redistributed, scope="redistribution control")
    yield base
    yield moved
    # Keep the previously used non-symmetric star as a residual audit.
    yield construct(g, redistributed, "legacy_asymmetric", "stress only; fixed reference residual",
                    [.78, .96, .82], [], .16)
    prior = REG["geometry_anchors"][1]
    ordinary_lateral = prior["k_si_w_m_k"] * prior["thickness_mm"] * 1e-3 * .5
    rs, common = anchor_local(np.zeros(3), [ordinary_lateral]*3)
    yield construct(g, redistributed, "symmetric_lateral", "equal lateral paths", rs,
                    [ordinary_lateral]*3, common)
    for prior in REG["geometry_anchors"]:
        t = prior["thickness_mm"] * 1e-3
        k = prior["k_si_w_m_k"]
        vertical = t / (k * np.array(prior["area_mm2"])*1e-6)
        lateral = t*k*np.array(prior["w_over_l"])
        rs, common = anchor_local(vertical, lateral)
        yield construct(g, redistributed, prior["name"], "conditional area and diffusion geometry",
                        rs, lateral, common, geometry=prior | {"silicon_r_k_w": vertical.tolist()})
    yield replace(moved, name="capacity_background35", bypass=REG["background_fraction_to_ttp"],
                  scope="background allocation sensitivity")


def physical(key, candidate):
    p = Physical(CASES[key])
    p.net = replace(p.net, g=candidate.g, c=candidate.c, local_r=candidate.local_r)
    p.bypass = candidate.bypass
    p.thermal = Thermal(p.net, p.el, p.bypass)
    assert p.el.alpha == 0.
    return p


def validate(key, candidate):
    g, c = candidate.g, candidate.c
    rejection = g.sum(axis=1)
    matrix = g / np.sqrt(np.outer(c, c))
    decay, vec = np.linalg.eigh(matrix)
    assert np.all(c > 0) and abs(c.sum() - 75.) < 1e-12
    assert np.allclose(g, g.T, atol=1e-12)
    assert np.all((g - np.diag(g.diagonal())) <= 1e-12)
    assert min(g.diagonal()) > 0 and min(decay) > 0
    assert np.allclose(rejection[:-1], 0., atol=1e-12) and rejection[-1] > 0
    z = np.linalg.solve(g, UNIT)
    assert z.min() > 0
    assert np.allclose(rejection @ z, np.ones(6), atol=1e-11)
    assert np.allclose(z[4, :5], float(key[1]), atol=1e-11)
    for port in (GPU, DLA):
        slope = (expm(-1e-7 * (g / c[:, None])) @ (port/c))
        assert min(slope) > -1e-12
    return decay, vec


def refs(key, candidate):
    # Fractions apply to the same 40 W module benchmark for each candidate.
    alternatives = {"balanced_proxy": (BALANCED, .42), "CPU_concentrated_proxy": (CONCENTRATED, 1.12),
                    "GPU_concentrated_probe": (GPU, 1.12), "DLA_concentrated_probe": (DLA, 1.12),
                    "compute_only_equal_probe": ((UNIT[0] + GPU + DLA)/3, .42),
                    "unpartitioned_background_probe": (BALANCED * (1.-11.4/40)
                        + 11.4/40 * ((1.-candidate.bypass)*UNIT[3] + candidate.bypass*UNIT[4]), .42)}
    for name, (fraction, target) in alternatives.items():
        assert np.all(fraction >= 0) and abs(sum(fraction)-1) < 1e-12
        rise = np.linalg.solve(candidate.g, 40 * fraction)
        hot = max(rise[:3])
        apparent = (hot-rise[4])/40
        yield dict(rpa=key[1], model=candidate.name, reference=name,
                   target_comparison_k_w=target, hotspot_over_ttp_k_w=apparent,
                   residual_k_w=apparent-target, hotspot_c=hot+50, ttp_c=rise[4]+50,
                   **{f"q_{n}_fraction": q for n,q in zip(NODES, fraction)})


def material_rows():
    s = REG["silicon"]
    material = []
    areas = s["area_bounds_mm2"] | {"whole_die": [s["whole_die_prior_mm2"]]*2}
    for block, (amin, amax) in areas.items():
        tmin, tmax = np.array(s["thickness_mm"])*1e-3
        cmin, cmax = s["cv_j_m3_k"]
        kmin, kmax = s["k_w_m_k"]
        material.append(dict(part=block+"_silicon", area_min_mm2=amin, area_max_mm2=amax,
            thickness_min_mm=tmin*1e3, thickness_max_mm=tmax*1e3,
            c_min_j_k=cmin*amin*1e-6*tmin, c_max_j_k=cmax*amax*1e-6*tmax,
            vertical_r_min_k_w=tmin/(kmax*amax*1e-6), vertical_r_max_k_w=tmax/(kmin*amin*1e-6),
            basis="conditional silicon geometry; whole die and GPU use third-party area prior"))
    for part in REG["material_scenarios"]:
        material.append(dict(part=part["part"],
            c_min_j_k=part["cv_j_m3_k"] * 1e-6 * part["vol_min_cm3"],
            c_max_j_k=part["cv_j_m3_k"] * 1e-6 * part["vol_max_cm3"],
            basis=part["scope"]))
    return material


class Response:
    """Exact, zero-order-held temperature rise over ambient."""

    def __init__(self, candidate):
        self.g = candidate.g
        self.c = candidate.c
        self.root = np.sqrt(self.c)
        self.a = -self.g / self.c[:, None]
        self.rate, vectors = np.linalg.eigh(-self.g / np.outer(self.root, self.root))
        self.vectors = vectors

    def steady(self, watts):
        return np.linalg.solve(self.g, watts)

    def advance(self, before, watts, seconds):
        equilibrium = self.steady(watts)
        decay = np.exp(self.rate * seconds)
        modes = ((before - equilibrium)*self.root) @ self.vectors
        change = (modes * decay) @ self.vectors.T / self.root
        return equilibrium + change

    def check(self, y, q, dt, z):
        # Independent state-space exponential integrates the sink flow as a seventh state.
        aug = np.zeros((8,8))
        aug[:6, :6] = self.a
        aug[:6, 7] = q/self.c
        aug[6, :6] = self.g.sum(axis=1)
        direct = expm(dt*aug) @ np.r_[y, 0., 1.]
        state_error = max(abs(direct[:6] - z))
        balance = abs(np.dot(self.c, z-y) + direct[6] - dt*q.sum())
        assert state_error < 2e-10 and balance < 5e-8
        return float(state_error), float(balance)


def legal_history(p, rate, action, seconds=WARM_SECONDS):
    tested = period(p, rate, action, startup=True)
    if "temperature" not in tested:
        return tested
    # The same duration and phase are used for each model, with a replayed startup.
    assert seconds >= 4 and seconds % 2 == 0
    replay = Replay(p, ((*rate, 12),))
    schedule = replay.make([action] * 12)
    th = p.thermal
    stable = th.fixed_point(replay.slice(schedule, 4, 6))
    start = th.run(replay.slice(schedule, 0, 4))[0]
    y = stable + np.exp((seconds-4)*th.rate)*(start-stable)
    return tested | dict(temperature=th.to_temp(y).tolist(), history_s=seconds)


def thermal_stimuli():
    for name, change in (("gpu_step", GPU), ("dla_step", DLA), ("gpu_to_dla", DLA-GPU),
                         ("joint_step", GPU+DLA)):
        base = GPU if name == "gpu_to_dla" else np.zeros(6)
        yield name, (), base, (change,), change
    for name, delta in (("gpu", GPU), ("dla", DLA)):
        for width in REG["pulse_widths_s"]:
            yield f"{name}_pulse_{width:g}s", (width,), np.zeros(6), (delta, np.zeros(6)), np.zeros(6)
    interval = REG["alternating_half_period_s"]
    end = int(TIMES[-1]/interval)
    yield "gpu_dla_alternating", tuple(j*interval for j in range(1,end)), np.zeros(6), (GPU,DLA)*(end//2), None


def transient(key, candidate, p, warm):
    solver = Response(candidate)
    err = np.zeros(2)
    data = []
    ambient = p.net.ambient
    idle = p.el.base_w(*clocks(p.el), p.bypass)
    for entry, initial in (("idle", solver.steady(idle)), ("legal_warm", np.array(warm["temperature"])-ambient)):
        for name, breaks, extra_base, changes, dc in thermal_stimuli():
            reference = idle + extra_base
            event = tuple(sorted(set((0., *TIMES, *breaks))))
            heated = initial.copy()
            quiet = initial.copy()

            def collect(t, heated, quiet, kind, phase=""):
                delta = heated-quiet
                data.append(dict(mode=key[0], rpa=key[1], model=candidate.name, entry=entry,
                    signal=name, sample=kind, time_s=t, periodic_phase=phase,
                    **{f"{n}_delta_k": x for n,x in zip(NODES,delta)},
                    **{f"{n}_absolute_c": x+ambient for n,x in zip(NODES,heated)}))

            collect(0., heated, quiet, "initial")
            for left, right in zip(event, event[1:]):
                q = reference + changes[np.searchsorted(breaks, left, side="right")]
                assert min(q) >= 0
                y = solver.advance(heated, q, right-left)
                z = solver.advance(quiet, reference, right-left)
                err = np.maximum(err, solver.check(heated, q, right-left, y))
                heated, quiet = y, z
                collect(right, heated, quiet, "sample")
            if dc is not None:
                collect("", solver.steady(reference+dc), solver.steady(reference), "steady")
            else:
                # Each half has the same duration; the cycle map is an affine contraction.
                bare = solver.advance(solver.advance(np.zeros(6), idle + GPU, .5), idle + DLA, .5)
                state = np.linalg.solve(UNIT-expm(solver.a), bare)
                mid = solver.advance(state, idle+GPU, .5)
                assert np.allclose(solver.advance(mid, idle+DLA, .5), state, atol=1e-11)
                collect("", state, solver.steady(idle), "periodic", "end_dla")
                collect("", mid, solver.steady(idle), "periodic", "end_gpu")
    return data, err


def simple_action(mode, rpa, rate):
    capacity = CapacityModel(CASES[mode, rpa])
    grid = capacity.grid(*rate)
    indices = np.flatnonzero(grid.allowed)
    k = indices[np.argmin(grid.heat[indices].sum(axis=1))]
    g,d,a,b = grid.quota[k]
    return Action(g, d, int(a), int(b))


def model_spec(row, key):
    reference = row.name not in ("legacy_asymmetric",)
    return dict(mode=key[0], rpa=key[1], id=row.name, scope=row.scope,
        capacity_j_k=row.c.tolist(), conductance_w_k=row.g.tolist(), local_r_k_w=row.local_r.tolist(),
        common_r_k_w=row.common_r, lateral_g_w_k=list(row.lateral_g), geometry=row.geometry,
        background_w=11.4, background_fraction_to_ttp=row.bypass, temp_feedback_per_k=0.,
        official_proxy_anchored=reference)


def run():
    refs_out, modes, responses, equilibria, controls, spec = [], [], [], [], [], []
    eps = np.zeros(2)
    for key in CASES:
        rate = (40, 20)
        action = simple_action(*key, rate)
        for candidate in candidates(key):
            decay, vector = validate(key, candidate)
            spec.append(model_spec(candidate, key))
            cases = list(refs(key, candidate))
            if candidate.name != "legacy_asymmetric":
                assert max(abs(x["residual_k_w"]) for x in cases[:2]) < 1e-10
            for row in cases:
                refs_out.append(dict(mode=key[0]) | row)
            # Squared eigenvector components are weights in heat-capacity-normalized coordinates.
            for i, (k, participation) in enumerate(zip(decay[::-1], vector.T[::-1]**2), 1):
                modes.append(dict(mode=key[0], rpa=key[1], model=candidate.name, fastest_first=i,
                    decay_per_s=k, tau_s=1/k, **dict(zip(NODES,participation))))
            p = physical(key, candidate)
            warm = legal_history(p, rate, action)
            assert "temperature" in warm, (key, candidate.name, warm)
            controls.append(dict(mode=key[0], rpa=key[1], model=candidate.name, action=action.text,
                history_seconds=WARM_SECONDS, startup=warm["independent_startup"], period=warm["independent_period"],
                period_hot_c=warm["period_hot_hi"], period_ttp_c=warm["period_ttp_hi"],
                **dict(zip(NODES,warm["temperature"]))))
            rows, err = transient(key, candidate, p, warm)
            eps = np.maximum(err, eps)
            responses.extend(rows)
            gain = np.linalg.solve(candidate.g, UNIT)
            for i, src in enumerate(NODES):
                equilibria.append(dict(mode=key[0], rpa=key[1], model=candidate.name, source=src,
                    **{n+"_k_w":g for n,g in zip(NODES,gain[:,i])}))
    write_json(OUT/"models.json", spec)
    save("materials", material_rows())
    save("official_residuals", refs_out)
    save("modes", modes)
    save("physical_legal_history", controls)
    save("responses", responses)
    save("dc_gain", equilibria)
    write_json(OUT/"physical_validation.json", dict(models=len(spec), response_samples=len(responses),
        fixed_prior_q_balanced=BALANCED.tolist(), fixed_prior_q_cpu=CONCENTRATED.tolist(),
        maximum_expm_state_difference_k=eps[0], maximum_heat_balance_error_j=eps[1],
        condition="all matrices passive, positive definite and correctly grounded",
        smallest_local_response_s=1 / max(x["decay_per_s"] for x in modes)))
    print(f"{len(spec)} models, {len(responses)} samples, energy closure {eps[1]:.3g} J")


if __name__ == "__main__":
    argparse.ArgumentParser(description=__doc__).parse_args()
    run()
