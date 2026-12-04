"""Integer-tick Xavier pipeline and continuous positive RC certificate."""
from dataclasses import dataclass

import numpy as np
from numba import njit
from scipy.linalg import eigh, expm

from five_family import REG
from thermal import from_payload

E = REG["electrical"]
RULE = REG["campaign"]
TICK = RULE["frequency_tick_us"] / 1e6
W = round(RULE["window_s"] / TICK)
TEMP = RULE["application_ambient_C"]
SWITCH = round(E["gpu_switch_ms"] / 1000 / TICK)
DEADLINE = round(RULE["deadline_ms"] / 1000 / TICK)
CPU_PRE = np.ceil(np.asarray(E["cpu_pre_ms"]) / 1000 / TICK - 1e-9).astype(np.int64)
CPU_POST = np.ceil(np.asarray(E["cpu_post_ms"]) / 1000 / TICK - 1e-9).astype(np.int64)
GPU = np.ceil(np.outer(E["gpu_ms_at_1377"], E["gpu_MHz"][-1] /
                       np.asarray(E["gpu_MHz"])) / 1000 / TICK - 1e-9).astype(np.int64)
DLA = np.ceil(np.asarray(E["dla0_ms_fixed"]) / 1000 / TICK - 1e-9).astype(np.int64)
GPU_IDLE = np.asarray(E["gpu_idle_W"])
GPU_ACTIVE = np.asarray(E["gpu_increment_W"])
SWITCH_J = SWITCH * TICK * E["gpu_switch_increment_W"]
LIMIT = np.array([REG["limits"]["application_junction_C"]] * 5 + [np.inf,
    REG["limits"]["official_TTP_design_C"], np.inf])


@dataclass(frozen=True)
class Jobs:
    release: np.ndarray
    kind: np.ndarray
    ordinal: np.ndarray
    window: np.ndarray
    horizon: int


def counts(utilization):
    capacity = ((1 / GPU[:, -1].mean()) + (1 / DLA.mean())) * W
    usable = capacity * RULE["releases_stop_fraction"]
    each = round(usable * utilization / 2)
    return (each, each)


def jobs(windows):
    release, kind, ordinal, window = [], [], [], []
    for w, count in enumerate(windows):
        a, b = count
        events = sorted(((i + .5) / q, k, i) for k, q in enumerate((a, b)) for i in range(q))
        for rank, (_, k, i) in enumerate(events):
            release.append(w * W + round((rank + .5) * W * RULE["releases_stop_fraction"] / (a + b)))
            kind.append(k)
            ordinal.append(i)
            window.append(w)
    return Jobs(*(np.asarray(v, dtype=np.int64) for v in (release, kind, ordinal, window)),
                len(windows) * W)


def map_jobs(j, windows, recipe):
    pool = np.asarray(windows)[j.window, j.kind]
    plan = np.asarray(recipe, dtype=np.int64)
    q = plan[:, 1:][j.window, j.kind]
    who = ((j.ordinal + 1) * q // pool > j.ordinal * q // pool).astype(np.int64)
    assert np.array_equal(np.bincount(j.window * 2 + j.kind, weights=who,
                                      minlength=2 * len(recipe)).reshape(-1, 2), plan[:, 1:])
    return who, plan[j.window, 0]


@njit
def forward(release, kind, who, clocks, pre, post, gpu, dla, switch, initial):
    n = len(release)
    start = np.zeros((n, 3), np.int64)
    end = np.zeros_like(start)
    transitions = np.full((n, 3), -1, np.int64)
    lane = np.zeros(3, np.int64)
    old = initial
    for i in range(n):
        k = kind[i]
        start[i, 0] = max(lane[0], release[i])
        end[i, 0] = start[i, 0] + pre[k]
        lane[0] = end[i, 0]
        if who[i] == 0:
            f = clocks[i]
            start[i, 1] = max(lane[1] + switch * (f != old), end[i, 0])
            if f != old:
                transitions[i, 0] = start[i, 1] - switch
                transitions[i, 1] = start[i, 1]
                transitions[i, 2] = old
            end[i, 1] = start[i, 1] + gpu[k, f]
            lane[1], old = end[i, 1], f
        else:
            start[i, 1] = max(lane[2], end[i, 0])
            end[i, 1] = start[i, 1] + dla[k]
            lane[2] = end[i, 1]
    ready_order = np.argsort(end[:, 1], kind="mergesort")
    done = 0
    for i in ready_order:
        start[i, 2] = max(done, end[i, 1])
        end[i, 2] = start[i, 2] + post[kind[i]]
        done = end[i, 2]
    return start, end, transitions, old


def schedule(j, who, clocks, initial=0):
    return forward(j.release, j.kind, who, clocks, CPU_PRE, CPU_POST, GPU, DLA, SWITCH, initial)


def verify(j, timing, who, clocks, initial):
    start, end, transitions, _ = timing
    assert np.all(start[:, 0] >= j.release) and np.all(start[:, 1:] >= end[:, :-1])
    assert np.array_equal(end[:, 0] - start[:, 0], CPU_PRE[j.kind])
    assert np.array_equal(end[:, 2] - start[:, 2], CPU_POST[j.kind])
    assert np.all((who == 0) | (who == 1)) and np.all((clocks >= 0) & (clocks < len(GPU_IDLE)))
    assert np.array_equal(end[:, 1] - start[:, 1],
                          np.where(who == 0, GPU[j.kind, clocks], DLA[j.kind]))
    for axis, rows in ((0, np.arange(len(who))), (1, np.flatnonzero(who == 0)),
                       (1, np.flatnonzero(who == 1)), (2, np.argsort(start[:, 2]))):
        assert np.all(start[rows[1:], axis] >= end[rows[:-1], axis])
    gpu_rows = np.flatnonzero(who == 0)
    prior_end = np.r_[0, end[gpu_rows, 1]][:-1]
    prior_clock = np.r_[initial, clocks[gpu_rows]][:-1]
    change = prior_clock != clocks[gpu_rows]
    tr = transitions[gpu_rows[change]]
    assert np.all(tr[:, 0] >= prior_end[change])
    assert np.all(tr[:, 1] - tr[:, 0] == SWITCH)
    assert np.array_equal(tr[:, 1], start[gpu_rows[change], 1])
    slack = np.min(j.release + DEADLINE - end[:, 2])
    return int(slack), bool(slack >= 0 and end[:, 2].max() <= j.horizon)


def background(clock):
    return np.array([E["cpu_idle_W"], GPU_IDLE[clock], E["dla_idle_W_including_dla1"],
                     E["PVA_W"], E["DRAM_W"], 0., 0., 0.])


def ledger(j, timing, who, clocks, initial):
    start, end, transitions, _ = timing
    n = len(start)
    gpu = np.flatnonzero(who == 0)
    dla = np.flatnonzero(who == 1)
    changed = gpu[transitions[gpu, 0] >= 0]
    when = np.unique(np.r_[0, j.horizon, start.ravel(), end.ravel(), transitions[changed, 0]])
    assert when[-1] == j.horizon
    dp = np.zeros((len(when), 5))
    active = np.zeros(len(when), np.int64)

    def pulse(a, b, node, watt):
        np.add.at(dp[:, node], np.searchsorted(when, a), watt)
        np.add.at(dp[:, node], np.searchsorted(when, b), -watt)

    pulse(start[:, 0], end[:, 0], 0, np.full(n, E["cpu_pre_increment_W"]))
    pulse(start[:, 2], end[:, 2], 0, np.full(n, E["cpu_post_increment_W"]))
    pulse(start[gpu, 1], end[gpu, 1], 1, GPU_ACTIVE[clocks[gpu]])
    pulse(start[dla, 1], end[dla, 1], 2, np.full(len(dla), E["dla0_increment_W"]))
    pulse(transitions[changed, 0], transitions[changed, 1], 1,
          np.full(len(changed), E["gpu_switch_increment_W"]))
    np.add.at(dp[:, 1], np.searchsorted(when, transitions[changed, 1]),
              GPU_IDLE[clocks[changed]] - GPU_IDLE[transitions[changed, 2]])
    key = clocks[gpu] + 1
    np.add.at(active, np.searchsorted(when, start[gpu, 1]), key)
    np.add.at(active, np.searchsorted(when, end[gpu, 1]), -key)
    q = np.broadcast_to(background(initial), (len(when) - 1, 8)).copy()
    q[:, :5] += dp.cumsum(axis=0)[:-1]
    groups = active.cumsum()[:-1]
    assert np.all((groups >= 0) & (groups <= 2)) and q.min() >= -1e-8
    return when, q, groups


@njit
def continuous_walk(when, watts, groups, initial, dc, mode, vectors, invert, beta, c, ambient_g,
                    limits, ambient, tick, traces):
    x = initial.copy()
    low = x.copy()
    high = x.copy()
    heat = 0.
    max_balance = 0.
    peak_w = 0.
    curve = np.empty((len(when) if traces else 0, len(x)))
    if traces:
        curve[0] = x
    for i in range(len(groups)):
        key = groups[i]
        q = watts[i]
        dt = (when[i+1] - when[i]) * tick
        eq = dc[key] @ q
        weights = invert[key] @ (x - eq)
        decay = np.exp(-mode[key] * dt)
        val = eq + vectors[key] @ (weights * decay)
        area = eq * dt + vectors[key] @ (weights * (-np.expm1(-mode[key] * dt)) / mode[key])
        ej = q.sum() * dt + beta[key] * area[1]
        heat += ej
        max_balance = max(max_balance, abs(ej - ambient_g @ area - c @ (val - x)))
        peak_w = max(peak_w, q.sum() + beta[key] * max(x[1], val[1]))
        for j in range(len(x)):
            low[j] = max(low[j], val[j])
            bound = eq[j]
            for k in range(len(x)):
                z = vectors[key, j, k] * weights[k]
                bound += max(z, z * decay[k])
            if bound + ambient > limits[j] and max(x[j], val[j]) + ambient <= limits[j]:
                # Every signed exponential is monotone on each subinterval.
                # An upper envelope therefore encloses unseen interior maxima.
                bound = -np.inf
                for u in range(32):
                    left, right = u * dt / 32, (u + 1) * dt / 32
                    part = eq[j]
                    lv = eq[j]
                    for k in range(len(x)):
                        z = vectors[key, j, k] * weights[k]
                        a = z * np.exp(-mode[key, k] * left)
                        b = z * np.exp(-mode[key, k] * right)
                        lv += a
                        part += max(a, b)
                    bound = max(bound, part)
                    low[j] = max(low[j], lv)
            high[j] = max(high[j], bound)
        x = val
        if traces:
            curve[i+1] = x
    return x, low + ambient, high + ambient + 1e-9, heat, max_balance, peak_w, curve


class Physics:
    def __init__(self, payload):
        self.net = from_payload(payload)
        self.beta = np.r_[0., E["gpu_active_beta_W_K"]]
        self.dc, self.mode, self.vectors, self.inverse = [], [], [], []
        for beta in self.beta:
            k = self.net.k.copy()
            k[1, 1] -= beta
            rates, u = eigh(k / np.outer(self.net.root, self.net.root))
            assert rates.min() > 0
            self.dc.append(np.linalg.inv(k))
            self.mode.append(rates)
            self.vectors.append(u / self.net.root[:, None])
            self.inverse.append(u.T * self.net.root)
        self.dc = np.asarray(self.dc)
        self.mode = np.asarray(self.mode)
        self.vectors = np.asarray(self.vectors)
        self.inverse = np.asarray(self.inverse)
        self.idle = self.dc[0] @ background(0)

    def walk(self, events, x, traces=False):
        return continuous_walk(*events, x, self.dc, self.mode, self.vectors, self.inverse, self.beta,
                               self.net.c, self.net.g, LIMIT, TEMP, TICK, traces)

    def forecast(self, q, x):
        return self.net.trajectory(x, q, [1.])[0]

    def period(self, events, cycles):
        ticks, q, state = events
        map_ = np.eye(9)
        for dt, watts, key in zip(np.diff(ticks)*TICK, q, state):
            transition = (self.vectors[key] * np.exp(-self.mode[key] * dt)) @ self.inverse[key]
            steady = self.dc[key] @ watts
            op = np.eye(9)
            op[:8, :8] = transition
            op[:8, 8] = steady - transition @ steady
            map_ = op @ map_
        fixed = np.linalg.solve(np.eye(8)-map_[:8,:8], map_[:8,8])
        warm = (np.linalg.matrix_power(map_, cycles) @ np.r_[self.idle,1.])[:8]
        assert np.all(self.idle <= fixed + 1e-8) and np.all(warm <= fixed + 1e-8)
        one = self.walk(events, self.idle)[0]
        assert np.max(abs(one - (map_ @ np.r_[self.idle, 1.])[:8])) < 1e-7
        return warm, fixed

    def independent(self, key, x, power, ticks):
        generator = np.zeros((9,9))
        conductance = self.net.k.copy()
        conductance[1,1] -= self.beta[key]
        generator[:8,:8] = -conductance / self.net.c[:, None]
        generator[:8,8] = power / self.net.c
        return (expm(generator * (ticks * TICK)) @ np.r_[x,1.])[:8]


def classify(low, high):
    if np.all(high <= LIMIT):
        return "safe"
    if np.any(low > LIMIT):
        return "hot"
    return "unresolved"
