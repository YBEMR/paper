"""Passive variable-topology electrothermal models and continuous certificates."""
from dataclasses import dataclass, replace
from functools import lru_cache
from itertools import product
import json
from pathlib import Path
import subprocess
import sys

import numpy as np
from numba import njit
from scipy.linalg import expm
from scipy.optimize import brentq

HERE = Path(__file__).resolve().parent
OUT = HERE / "results"
REG = json.loads((HERE / "REGISTRATION.json").read_text(encoding="utf8"))
sys.path.insert(0, str(HERE.parent / "jetson_three_factor_exploration"))
from physics import CASES, beta_curve, join_ledger, modes_value, spectral, transient
from cross_validation import NODES, save, write

PROXY = np.asarray(REG["power_proxy"])
WEIGHT = np.asarray(REG["temperature_weights"])
MODE = REG["mode"]
TTP = 4
REFERENCE_T = 70.0
G0 = np.array(CASES[MODE, "1"]["thermal_conductance_w_per_k"])
C0 = np.array(CASES[MODE, "1"]["capacity_j_per_k"])
TEMPERATURE_MATCH = WEIGHT @ np.linalg.solve(G0, PROXY)[:3]


@dataclass(frozen=True)
class Network:
    name: str
    labels: tuple
    g: np.ndarray
    c: np.ndarray
    inject: np.ndarray
    plate: np.ndarray | None
    feedback: str = "zero"
    group: str = "topology"
    external: np.ndarray | None = None
    target_r: float | None = None
    target_half: float | None = None

    @property
    def response(self):
        return np.linalg.solve(self.g, self.inject)

    @property
    def balanced(self):
        return float(WEIGHT @ (self.response @ PROXY)[:3])

    @property
    def transfer(self):
        z = self.response
        return float(z[1, 1] - z[1, 2])

    def test(self):
        if not np.all(np.isfinite(self.g)) or not np.all(np.isfinite(self.c)):
            raise ValueError("nonfinite network")
        if np.any(self.c <= 0) or not np.allclose(self.g, self.g.T, atol=1e-12):
            raise ValueError("capacity or reciprocity")
        if np.any(self.g - np.diag(self.g.diagonal()) > 1e-12):
            raise ValueError("negative pairwise conductance")
        if min(self.g.sum(axis=1)) < -1e-11 or np.any(self.inject < -1e-11):
            raise ValueError("negative ambient conductance or injection weight")
        np.testing.assert_allclose(self.inject.sum(axis=0), 1, atol=1e-12)
        rates, _, _ = spectral(self.g, self.c)
        _, beta = beta_curve(MODE, self.feedback)
        if np.min(beta) < 0:
            raise ValueError("negative feedback coefficient")
        envelope = self.g.copy()
        envelope[1, 1] -= max(beta)
        stable = float(np.linalg.eigvalsh(envelope)[0])
        if stable <= 0:
            raise ValueError("no positive common stability envelope")
        return float(-1 / rates[-1]), stable, float(max(beta) * self.response[1, 1])


def graph(n, edges, ambient):
    g = np.diag(np.asarray(ambient, dtype=float))
    eye = np.eye(n)
    for left, right, conductance in edges:
        vector = eye[left] - eye[right]
        g += conductance * np.outer(vector, vector)
    return g


def shared_with_branches(resistance, r_environment):
    g = G0.copy()
    for node in (1, 2):
        delta = np.eye(6)[node] - np.eye(6)[3]
        g += (1 / resistance - 1 / .96) * np.outer(delta, delta)
    g[5, 5] += 1 / r_environment - 1 / REG["reference_r_sink_K_W"]
    return g


def fit_balanced(net):
    return replace(net, g=net.g * (net.balanced / TEMPERATURE_MATCH))


def without_plate(net):
    # Preserve the retained-port DC response exactly. Redistribute eliminated capacitance
    # by its zero-frequency harmonic weights and use their linear plate observable.
    keep = [0, 1, 2, 3, 5]
    weights = -net.g[keep, TTP] / net.g[TTP, TTP]
    g = net.g[np.ix_(keep, keep)] - net.g[TTP, TTP] * np.outer(weights, weights)
    inject = net.inject[keep] + weights[:, None] * net.inject[TTP, :]
    return Network("merged", tuple(net.labels[j] for j in keep), g,
                   net.c[keep] + net.c[TTP] * weights, inject, weights,
                   external=np.array([0, 0, 0, 0, 1.]))


def original_platform():
    source = REG["frozen"]["p1"] + ":research/cross_scene_taskflow_diagnostic/config/p1_frozen.json"
    raw = subprocess.check_output(["git", "--no-lazy-fetch", "show", source], cwd=HERE)
    return json.loads(raw)


def topology():
    typical = np.eye(6)[4]
    base = Network("nominal", tuple(NODES), G0, C0, np.eye(6), typical,
                   external=np.eye(6)[5])
    weak = replace(base, name="weak", g=shared_with_branches(.96, REG["weak_r_sink_K_W"]))
    small = replace(base, name="small", c=np.array([.05, .05, .02, 7.38, 17.5, 50.]))
    r = REG["design"]["matched_local_branch_K_W"]
    shared = shared_with_branches(r, REG["reference_r_sink_K_W"])
    excess = WEIGHT @ np.linalg.solve(shared, PROXY)[:3] - TEMPERATURE_MATCH
    matched = replace(base, name="matched_local_heat",
                      g=shared_with_branches(r, REG["reference_r_sink_K_W"] - excess))
    matched = tune_half(matched, response_times(base)[0], group="topology")
    merged = without_plate(base)
    restructured = Network("restructured", ("CPU", "GPU", "DLA", "internal", "sink"),
        graph(5, [(i, 4, v) for i, v in enumerate(REG["design"]["new_shared_links_W_K"])]
              + [(3, 4, 2.5), (0, 3, .06), (1, 3, .06), (2, 3, .06)],
              [0, 0, 0, .12, 1.22]), merged.c, merged.inject, None,
        external=np.array([0, 0, 0, 0, 1.]))
    direct = REG["design"]["local_direct_W_K"]
    coupling = zip(((0, 1), (0, 2), (1, 2)), REG["design"]["local_compute_cross_W_K"])
    edges = [(a, b, v) for (a, b), v in coupling]
    edges.extend((i, 3, v) for i, v in enumerate(REG["design"]["local_compute_to_board_W_K"]))
    background = np.zeros((4, 6))
    background[:3, :3] = np.eye(3)
    background[3, 3:] = 1.
    local = Network("local", ("CPU", "GPU", "DLA", "board"),
        graph(4, edges, direct), np.r_[C0[:3], REG["design"]["local_board_capacity_J_K"]],
        background, None, external=np.ones(4))
    p1 = original_platform()
    projection = np.array([[1, 0, 0], [1, 0, 0], [0, 1, 0], [0, 0, 1]])
    injection = np.c_[np.eye(3), np.tile(np.array(REG["design"]["p1_background_split"])[:, None], (1, 3))]
    migrated = Network("p1_migration", ("CPU", "GPU", "DLA"),
        projection.T @ p1["G"] @ projection,
        projection.T @ p1["C"], injection, None, external=np.ones(3))
    networks = [base, weak, matched, merged, fit_balanced(restructured), fit_balanced(local),
                migrated, fit_balanced(replace(migrated, name="p1_migration_matched")), small]
    return {net.name: net for net in networks}


def half_time(tau, amp, fraction=.5):
    target = amp.sum() * fraction
    if target <= 0:
        raise ValueError("local response has no positive steady target")
    def residual(t):
        return float(-np.expm1(-t / tau) @ amp - target)
    grid = np.r_[0, np.geomspace(1e-7, max(tau) * 30, 160)]
    values = -np.expm1(-grid[:, None] / tau) @ amp - target
    found = np.flatnonzero(values >= 0)
    if not len(found):
        raise ValueError("no half response bracket")
    j = found[0]
    return brentq(residual, grid[j-1], grid[j], xtol=1e-11)


def response_times(net, g=None):
    g = net.g if g is None else g
    tau, a = modes_value(g, net.c, net.inject[:, 1] - net.inject[:, 2])
    return half_time(tau, a[1]), half_time(tau, a[1] - a[2]), tau, a


def tune_half(net, target, group):
    local = net.c[1] + net.c[2]
    reservoir = 3 if len(net.c) > 3 else 0
    ceiling = 1 + .995 * net.c[reservoir] / local
    def candidate(log_scale):
        c = net.c.copy()
        c[1:3] *= np.exp(log_scale)
        c[reservoir] += local - sum(c[1:3])
        return replace(net, c=c)
    def residual(log_scale):
        return response_times(candidate(log_scale))[0] - target
    low, high = np.log(.0001), np.log(ceiling)
    if residual(low) * residual(high) > 0:
        raise ValueError("half-response target infeasible with positive fixed total capacity")
    fitted = candidate(brentq(residual, low, high, xtol=1e-10))
    if abs(response_times(fitted)[0] - target) > 1e-7:
        raise ValueError("half-response mismatch")
    return replace(fitted, group=group, target_half=target)


def tune_local_resistance(net, target):
    # Change the two compute-to-ambient branches. First try exact proxy matching via
    # the CPU/board branches. Preserve the requested transfer if matching is infeasible.
    ext = net.g.sum(axis=1)
    local = np.array([0, ext[1], ext[2], 0])
    rest = ext - local

    def variant(k, j):
        return replace(net, g=net.g + np.diag((k-1)*local + (j-1)*rest))

    def achieve(j):
        def residual(log_k):
            return variant(np.exp(log_k), j).transfer - target
        a, b = -12., 12.
        if residual(a) * residual(b) > 0:
            raise ValueError("local branch shape cannot achieve the requested transfer")
        return variant(np.exp(brentq(residual, a, b)), j)

    original = achieve(1.)
    try:
        bounds = np.log([.05, 50.])
        def match(log_j):
            return achieve(np.exp(log_j)).balanced - TEMPERATURE_MATCH
        if match(bounds[0]) * match(bounds[1]) <= 0:
            return achieve(np.exp(brentq(match, *bounds)))
    except (ValueError, np.linalg.LinAlgError):
        pass
    return original


@lru_cache(None)
def catalog():
    primary = topology()
    rows = dict(primary)
    errors = []
    natural = response_times(primary["nominal"])[0]
    local_half = response_times(primary["local"])[0]

    def add(name, group, parent, r=None, t=None, b="zero"):
        try:
            source = primary[parent]
            net = replace(source, name=name, group=group, feedback=b, target_r=r)
            if r is not None:
                if parent == "nominal":
                    net = replace(net, g=shared_with_branches(r, REG["reference_r_sink_K_W"]))
                else:
                    net = tune_local_resistance(net, r)
                if abs(net.transfer - r) > 1e-7:
                    raise ValueError("transfer target mismatch")
            if t is not None:
                net = tune_half(net, t, group)
            net.test()
            rows[name] = net
        except (ValueError, AssertionError, np.linalg.LinAlgError) as err:
            errors.append(dict(model=name, topology=parent, group=group, target_r=r,
                               target_half=t, feedback=b, reason=str(err)))

    for parent, half in (("nominal", natural), ("local", local_half)):
        for r in REG["transfer_K_W"]:
            add(f"{parent}_R{r:g}", "resistance", parent, r=r, t=half)
        for t in REG["half_s"]:
            add(f"{parent}_T{t:g}", "capacity", parent, t=t)
        for beta in REG["feedback"][1:]:
            label = "nominal_freq" if parent == "nominal" and beta == "resnet_mean008" else f"{parent}_{beta}"
            add(label, "feedback", parent, b=beta)
    for parent, tag, settings in (
        ("nominal", "joint", product(*REG["factorial"])),
        ("local", "local_joint", REG["local_joint"]),
    ):
        for r, t, b in settings:
            add(f"{tag}_R{r:g}_T{t:g}_{b}", tag, parent, r=r, t=t, b=b)
    return rows, errors


@njit(cache=True)
def propagate(a, b, power, modes, initial, rates, vectors, root, beta, ambient, loss, trace):
    xyz = (initial - ambient) * root
    lower, upper = initial.copy(), initial.copy()
    p_low = p_high = energy = rejected = 0.
    path = np.zeros((len(a) + 1 if trace else 1, len(root)))
    path[0] = initial
    for i in range(len(a)):
        dt = b[i] - a[i]
        k = modes[i]
        alpha, v, lam = beta[k], vectors[k], rates[k]
        q = power[i].copy()
        q[1] += alpha * (ambient - REFERENCE_T)
        y = xyz @ v
        slope = y * lam + (q / root) @ v
        h = np.expm1(dt * lam) / lam
        before = xyz / root + ambient
        xyz = (y + h * slope) @ v.T
        after = xyz / root + ambient
        endpoint_max = np.maximum(before, after)
        derivative = (slope @ v.T) / root
        second = (np.abs(slope * lam) @ np.abs(v).T) / root
        bound = endpoint_max + np.where(np.abs(derivative) > second * dt + 1e-12, 0.,
                                       second * dt * dt / 8.)
        lower = np.maximum(lower, endpoint_max)
        upper = np.maximum(upper, bound)
        p_low = max(p_low, power[i].sum() + alpha * (endpoint_max[1] - REFERENCE_T))
        p_high = max(p_high, power[i].sum() + alpha * (bound[1] - REFERENCE_T))
        area = ((y * dt + (h - dt) / lam * slope) @ v.T) / root
        energy += q.sum() * dt + alpha * area[1]
        rejected += area @ loss
        if trace:
            path[i+1] = after
    return xyz / root + ambient, lower, upper, p_low, p_high, energy, rejected, path


def status(low, high, watts_lo, watts_hi, limit):
    eps = 1e-6
    if watts_lo > REG["power_limit_W"] + eps:
        return "power"
    if np.any(low > limit + eps):
        return "hot"
    if watts_hi <= REG["power_limit_W"] + eps and np.all(high <= limit - eps):
        return "safe"
    return "unresolved"


class Plant:
    def __init__(self, base, setting, ambient, limit=None, mode=MODE):
        self.base = base
        self.setting = setting
        self.g, self.c = setting.g, setting.c
        self.f, self.beta = beta_curve(mode, setting.feedback)
        np.testing.assert_array_equal(self.f, base.gpus)
        self.ambient = float(ambient)
        self.limit = REG["compute_limit_C"] if limit is None else limit
        self.limits = np.r_[np.full(3, self.limit), np.full(len(self.c)-3, np.inf)]
        self.initial = np.full(len(self.c), self.ambient)
        self.loss = self.g.sum(axis=1)
        self.effective = np.repeat(self.g[None, :, :], len(self.beta), axis=0)
        self.effective[:, 1, 1] -= self.beta
        decomposition = [spectral(g, self.c) for g in self.effective]
        self.rates, self.vectors = map(np.array, zip(*(d[:2] for d in decomposition)))
        self.root = decomposition[0][2]
        self.minimum_power = min(
            base.el.idle("gpu", f) + k * (ambient-REFERENCE_T)
            for f, k in zip(self.f, self.beta)
        )
        if self.minimum_power <= 0:
            raise ValueError("nonpositive GPU idle/transition power lower bound")

    def index(self, f):
        return int(np.flatnonzero(self.f == f)[0])

    def slices(self, replay, schedule, left, right):
        a, b, q = replay.slice(schedule, left, right)
        switched = [(t, f) for t, _, resource, f in schedule.switches if resource == 1]
        times = np.array([-np.inf, *(round(t, 11) for t, _ in switched)])
        idx = np.array([self.index(schedule.initial[0]), *(self.index(f) for _, f in switched)])
        return a, b, q @ self.setting.inject.T, idx[np.searchsorted(times, a+5e-12, side="right")-1]

    def steady(self, power, index):
        q = np.asarray(power) @ self.setting.inject.T
        q[..., 1] += self.beta[index] * (self.ambient - REFERENCE_T)
        return np.linalg.solve(self.effective[index], q.T).T + self.ambient

    def readings(self, lo, hi, pl, pu, plate_lo=np.nan, plate_hi=np.nan):
        common = status(lo, hi, pl, pu, self.limits)
        native = None
        if self.setting.plate is not None:
            native = status(np.r_[lo, plate_lo], np.r_[hi, plate_hi], pl, pu,
                            np.r_[self.limits, REG["plate_limit_C"]])
        return dict(status=common, native_status=native, tight_status=status(
                    lo, hi, pl, pu, np.r_[np.full(3,REG["tight_compute_limit_C"]),
                                         np.full(len(lo)-3, np.inf)]),
                    hot_lo_c=float(max(lo[:3])), hot_hi_c=float(max(hi[:3])),
                    cpu_hi_c=float(hi[0]), gpu_hi_c=float(hi[1]), dla_hi_c=float(hi[2]),
                    ttp_lo_c=float(plate_lo), ttp_hi_c=float(plate_hi),
                    power_lo_w=float(pl), power_hi_w=float(pu))

    def calc(self, ledger, initial=None, mesh=None, trace=False):
        y = self.initial if initial is None else np.asarray(initial)
        a, b, q, k = join_ledger(ledger, mesh)
        plate = self.setting.plate
        weighted_plate = plate is not None and np.count_nonzero(plate) > 1
        track = trace or weighted_plate
        finish, lo, hi, pl, pu, energy, lost, path = propagate(
            a, b, q, k, y, self.rates, self.vectors, self.root, self.beta,
            self.ambient, self.loss, track)
        diff = abs(energy - lost - self.c @ (finish-y))
        if diff > 1e-5:
            raise ArithmeticError(f"energy balance residual {diff:g}")
        plate_lo, plate_hi = np.nan, np.nan
        if plate is not None:
            plate_lo = (path @ plate).max() if weighted_plate else lo @ plate
            plate_hi = hi @ plate
        result = self.readings(lo, hi, pl, pu, plate_lo, plate_hi)
        result.update(energy_j=float(energy), rejected_j=float(lost), balance_j=float(diff))
        return finish, result, lo, hi, (np.r_[a[0], b], path) if trace else None

    def qualify(self, ledger, initial=None, trace=False):
        out = self.calc(ledger, initial, trace=trace)
        if "unresolved" in (out[1]["status"], out[1]["native_status"], out[1]["tight_status"]):
            out = self.calc(ledger, initial, mesh=.001, trace=trace)
        return out

    def independent(self, ledger, initial=None):
        a, b, q, k = join_ledger(ledger, .004)
        x = (self.initial if initial is None else initial) - self.ambient
        lo = hi = x+self.ambient
        plate = self.setting.plate
        plate_lo = float(lo @ plate) if plate is not None else np.nan
        pl = pu = energy = 0.
        cached = {}
        n = len(self.c)
        dynamics = -self.effective / self.c[None, :, None]
        for start, stop, w, idx in zip(a, b, q, k):
            dt = stop-start
            alpha = self.beta[idx]
            power = w.copy()
            power[1] += alpha * (self.ambient-REFERENCE_T)
            A = dynamics[idx]
            key = idx, round(dt, 12), tuple(np.round(power, 12))
            if key not in cached:
                aug = np.zeros((n+2, n+2))
                aug[:n, :n] = A
                aug[:n, n+1] = power/self.c
                aug[n, 1] = alpha
                aug[n, n+1] = power.sum()
                cached[key] = expm(aug*dt)
            point = cached[key] @ np.r_[x, 0., 1.]
            slope = A @ x + power/self.c
            curvature = float(np.linalg.norm(A @ slope, np.inf))*np.exp(max(0., A.sum(1).max())*dt)
            l = np.maximum(x, point[:n])+self.ambient
            h = l + np.where(abs(slope) > curvature*dt + 1e-12, 0., curvature*dt*dt/8.)
            lo, hi = np.maximum(lo, l), np.maximum(hi, h)
            if plate is not None:
                plate_lo = max(plate_lo, (point[:n]+self.ambient) @ plate)
            pl = max(pl, w.sum()+alpha*(l[1]-REFERENCE_T))
            pu = max(pu, w.sum()+alpha*(h[1]-REFERENCE_T))
            x = point[:n]
            energy += point[n]
        reading = self.readings(lo, hi, pl, pu, plate_lo, hi @ plate if plate is not None else np.nan)
        reading["energy_j"] = float(energy)
        return reading


def physical(base):
    nets, errors = catalog()
    rows, modes, models, matrices, wave = [], [], [], [], []
    eye = np.eye(4)
    original = original_platform()
    tau, amplitude = modes_value(np.array(original["G"]), np.array(original["C"]), eye[2]-eye[3])
    original_times = dict(gpu_t50_s=half_time(tau, amplitude[2]), slowest_s=float(tau[-1]),
                          transfer=float(amplitude[2].sum()),
                          gap_half_s=half_time(tau, amplitude[2]-amplitude[3]))
    for net in nets.values():
        slowest, stability, loop_gain = net.test()
        models.append(dict(model=net.name, nodes=net.labels, g_W_K=net.g.tolist(),
                           c_J_K=net.c.tolist(), inject=net.inject.tolist(),
                           plate_weights=None if net.plate is None else net.plate.tolist(),
                           feedback=net.feedback, group=net.group))
        for i, node in enumerate(net.labels):
            for j, source in enumerate(NODES):
                matrices.append(dict(model=net.name, node=node, source=source,
                                     response_K_W=float(net.response[i,j])))
        for f, beta in zip(*beta_curve(MODE, net.feedback)):
            g = net.g.copy()
            g[1,1] -= beta
            h, gap, tau, a = response_times(net, g)
            _t, gpu = modes_value(g, net.c, net.inject[:,1])
            _t, public = modes_value(g, net.c, net.inject @ PROXY)
            y = np.linalg.solve(g, net.inject)
            row = dict(model=net.name, group=net.group, feedback=net.feedback,
                       gpu_MHz=float(f), beta_W_K=float(beta), min_envelope_W_K=stability,
                       max_loop_gain=loop_gain, balanced_K_W=net.balanced,
                       balanced_match_error_K_W=net.balanced-TEMPERATURE_MATCH,
                       public_K_W=float(WEIGHT@y[:3]@PROXY),
                       gpu_self_K_W=float(y[1,1]), dla_self_K_W=float(y[2,2]),
                       gpu_to_dla_K_W=float(y[2,1]), transfer_K_W=float(a[1].sum()),
                       transfer_gap_K_W=float((a[1]-a[2]).sum()), transfer_t50_s=h,
                       local_gap_t50_s=gap, gpu_step_t50_s=half_time(tau, gpu[1]),
                       slowest_s=float(tau[-1]), nominal_slowest_s=slowest,
                       minimum_gpu_idle_35_W=float(base.el.idle("gpu", f)+beta*(35-REFERENCE_T)),
                       target_r=net.target_r, target_half=net.target_half)
            if net.plate is not None:
                v = y @ PROXY
                row.update(hotspot_to_plate_K_W=float(max(v[:3])-net.plate@v))
            rows.append(row)
            for j, decay in enumerate(tau):
                modes.append(dict(model=net.name, gpu_MHz=float(f), tau_s=decay,
                                  gpu_transfer_K_W=a[1,j], gap_K_W=a[1,j]-a[2,j],
                                  balanced_computes_K_W=WEIGHT@public[:3,j],
                                  plate_K_W=net.plate@public[:,j] if net.plate is not None else ""))
            if f == base.gpus[0]:
                for t in np.unique(np.r_[np.geomspace(.003, 300, 90), .25, 1, 2]):
                    v, gstep, common = (transient(t,tau,x) for x in (a,gpu,public))
                    wave.append(dict(model=net.name, t_s=t, gpu_transfer_K=v[1],
                                     gpu_step_K=gstep[1], gap_transfer_K=v[1]-v[2],
                                     balanced_compute_K=WEIGHT@common[:3]))
    controls = topology()
    np.testing.assert_allclose(controls["nominal"].response[:3], controls["merged"].response[:3],
                               atol=1e-12)
    np.testing.assert_allclose(controls["nominal"].balanced, controls["matched_local_heat"].balanced,
                               atol=1e-12)
    for tag, content in dict(physical=rows, response_matrices=matrices,
                             modes=modes, step=wave, construction_failures=errors).items():
        if content:
            save(OUT/f"{tag}.csv.gz", content)
    write(OUT/"models.json", models)
    write(OUT/"p1_reference.json", original_times)
    write(OUT/"catalog_counts.json", dict(valid=len(nets), rejected=len(errors),
          joint_valid=sum(r.group=="joint" for r in nets.values()),
          joint_rejected=sum(r["group"]=="joint" for r in errors)))
