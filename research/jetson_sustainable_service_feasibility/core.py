"""Common frozen-physics interfaces and explicitly relaxed capacity bounds."""
from functools import lru_cache
from hashlib import sha256
import csv
import gzip
import json
from pathlib import Path
import sys

import numpy as np
from numba import njit
from scipy.optimize import linprog

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "jetson_xavier_hot_history"))
import common as H
import xavier_runtime as R

REG = json.loads((HERE / "REGISTRATION.json").read_text(encoding="utf-8-sig"))
NODES = np.flatnonzero(np.isfinite(R.LIMIT))
TICK_MS = 1000 * R.TICK
PRE = R.CPU_PRE * R.TICK
POST = R.CPU_POST * R.TICK
RUN = np.column_stack((R.GPU, R.DLA)) * R.TICK
CPU = PRE * R.E["cpu_pre_increment_W"] + POST * R.E["cpu_post_increment_W"]
BASE = R.background(0).copy()
BASE[1] = min(R.GPU_IDLE)
Q = np.zeros((8, 6))
Q[0] = np.repeat(CPU, 3)
for k in range(2):
    Q[1, 3*k:3*k+2] = RUN[k, :2] * (
        R.GPU_ACTIVE + np.maximum(R.GPU_IDLE - BASE[1], 0))
    Q[2, 3*k+2] = RUN[k, 2] * R.E["dla0_increment_W"]
RESOURCE = np.array([
    np.repeat(PRE, 3), np.repeat(POST, 3),
    [RUN[0,0],RUN[0,1],0,RUN[1,0],RUN[1,1],0],
    [0,0,RUN[0,2],0,0,RUN[1,2]],
])
DEMAND_A = np.array([1,1,1,0,0,0])
TOTAL = np.ones(6)


def write(name, rows):
    path = HERE / name
    pretty = not name.endswith(".gz")
    raw = json.dumps(rows, ensure_ascii=False, allow_nan=False, indent=2 if pretty else None,
                     separators=None if pretty else (",", ":"), default=lambda x: x.item()) + "\n"
    if pretty:
        path.write_text(raw, encoding="utf-8", newline="\n")
    else:
        path.write_bytes(gzip.compress(raw.encode("utf-8"), mtime=0))


def csv_write(name, rows):
    with (HERE / name).open("w", encoding="utf-8", newline="") as out:
        fields = list(dict.fromkeys(k for row in rows for k in row))
        writer = csv.DictWriter(out, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def read(name):
    return H.read(name, HERE)


def frozen():
    _, _, payloads, hashes = H.inputs()
    source = H.HERE / "histories.json"
    digest = sha256(source.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
    if digest != "e54883cc317840f234969fb7951ed21d21e4f019a774d7554cc0f099a060a100":
        raise ValueError(f"Frozen history hash mismatch {digest}")
    histories = H.read("histories.json")
    return {name: R.Physics(p) for name,p in payloads.items()}, histories, hashes | {source.name: digest}


def upper(share, physics=None, fixed=None):
    # Duty-only capacity relaxation. Rate optimization permits +/- half a request
    # in mix, enclosing the registered integer rounding policy.
    mat = RESOURCE
    rhs = np.ones(4)
    if physics is not None:
        gain = physics.dc[0][NODES]
        mat = np.vstack((mat, gain @ Q))
        rhs = np.r_[rhs, R.LIMIT[NODES] - R.TEMP - gain @ BASE]
    if fixed is None:
        mix = DEMAND_A - share * TOTAL
        mat = np.vstack((mat, mix, -mix))
        rhs = np.r_[rhs, .5, .5]
        obj, equal, totals = -TOTAL, None, None
    else:
        obj, equal, totals = Q.sum(axis=0), [DEMAND_A, TOTAL], [fixed[0], sum(fixed)]
    result = linprog(obj, A_ub=mat, b_ub=rhs, A_eq=equal, b_eq=totals, method="highs")
    if result.status == 2:
        return None
    if not result.success:
        raise RuntimeError(result.message)
    if fixed is None:
        return -float(result.fun)
    return float(result.fun + BASE.sum() + R.E["external_W"])


def counts(rate, share):
    a = (rate * share + 50) // 100
    return a, rate-a


@njit(cache=True)
def latency_grid(releases, kinds, ordinals, totals, quotas, f, pre, post, duration, dla):
    """Independent empty-window scheduling check, with no incoming clock switch."""
    latency = np.empty(len(quotas), np.int64)
    tail = np.empty(len(quotas), np.int64)
    gpu_done = np.empty(len(releases), np.int64)
    dla_done = np.empty(len(releases), np.int64)
    gpu_idx = np.empty(len(releases), np.int64)
    dla_idx = np.empty(len(releases), np.int64)
    for n in range(len(quotas)):
        pre_state = gpu_state = dla_state = post_state = 0
        nv = nd = worst = 0
        for i in range(len(releases)):
            k = kinds[i]
            pre_state = max(pre_state, releases[i]) + pre[k]
            x = quotas[n, k]
            q = totals[k]
            if (ordinals[i] + 1) * x // q > ordinals[i] * x // q:
                dla_state = max(dla_state, pre_state) + dla[k]
                dla_done[nd], dla_idx[nd] = dla_state, i
                nd += 1
            else:
                gpu_state = max(gpu_state, pre_state) + duration[k, f]
                gpu_done[nv], gpu_idx[nv] = gpu_state, i
                nv += 1
        g = d = 0
        for _ in range(len(releases)):
            take_gpu = d == nd or (g < nv and (gpu_done[g] < dla_done[d] or
                        (gpu_done[g] == dla_done[d] and gpu_idx[g] < dla_idx[d])))
            if take_gpu:
                t, i = gpu_done[g], gpu_idx[g]
                g += 1
            else:
                t, i = dla_done[d], dla_idx[d]
                d += 1
            post_state = max(post_state, t) + post[kinds[i]]
            worst = max(worst, post_state - releases[i])
        latency[n], tail[n] = worst, post_state
    return latency, tail


def candidates(demand, physics, f):
    costs = np.array(demand)
    quotas = np.indices((demand[0]+1, demand[1]+1)).reshape(2,-1).T
    gpu = (costs-quotas) @ RUN[:, f]
    dla = quotas @ RUN[:, 2]
    loads = np.maximum(gpu, dla)
    cpu_load = max(costs @ PRE, costs @ POST)
    valid = (loads <= 1 + 1e-10) & (cpu_load <= 1 + 1e-10)
    qts, gpu, dla, loads = quotas[valid], gpu[valid], dla[valid], loads[valid]
    loads = np.maximum(loads, cpu_load)
    q = np.broadcast_to(R.background(f), (len(qts),8)).copy()
    q[:,0] += costs @ CPU
    q[:,1] += gpu * R.GPU_ACTIVE[f]
    q[:,2] += dla * R.E["dla0_increment_W"]
    energy = q.sum(axis=1) + R.E["external_W"]
    mean = {m: (q @ p.dc[0][NODES].T + R.TEMP).max(axis=1) for m,p in physics.items()}
    j = R.jobs([demand])
    latency, tail = latency_grid(j.release, j.kind, j.ordinal, costs, qts, f,
                                 R.CPU_PRE, R.CPU_POST, R.GPU, R.DLA)
    return qts, loads, energy, mean, latency, tail


@lru_cache(maxsize=256)
def plan(demand, action, initial):
    jobs = R.jobs([demand])
    who, clocks = R.map_jobs(jobs, [demand], [action])
    timing = R.schedule(jobs, who, clocks, initial)
    slack, _ = R.verify(jobs, timing, who, clocks, initial)
    deadline_ms = (R.DEADLINE - slack) * TICK_MS
    end = int(timing[1][:,2].max())
    if end > jobs.horizon or timing[3] != action[0]:
        return None, deadline_ms
    events = R.ledger(jobs, timing, who, clocks, initial)
    arrays = (jobs.release, jobs.kind, who, clocks, *timing[:3], [initial, timing[3], jobs.horizon])
    digest = sha256(b"".join(np.asarray(a, dtype="<i8").tobytes() for a in arrays)).hexdigest()
    return H.Plan((action,), jobs, who, clocks, initial, timing, slack, events, digest), deadline_ms


def describe(cycle, x):
    result = cycle.walk(x)
    assert result[4] <= 1e-7
    return {
        "status": R.classify(result[1], result[2]),
        "low_C": result[1].tolist(), "high_C":result[2].tolist(),
        "energy_J":result[3] + R.E["external_W"],
        "end_C": (result[0] + R.TEMP).tolist(),
    }


def peak(cert, side="high_C"):
    return max(np.asarray(cert[side])[NODES])


def periodic(cycle):
    fixed = np.linalg.solve(np.eye(8)-cycle.op[:8,:8], cycle.op[:8,9])
    cert = describe(cycle, fixed)
    np.testing.assert_allclose(np.asarray(cert["end_C"])-R.TEMP, fixed, atol=2e-8, rtol=0)
    return fixed, cert


def segment(incoming, steady, state, duration):
    """Certify every interval by positive-map enclosure, splitting only if needed."""
    assert duration >= 1 and incoming.plan.timing[3] == steady.plan.initial
    first = describe(incoming, state)
    first_state = incoming.at(state, 1)
    first_state[8] = first["energy_J"]
    final = np.linalg.matrix_power(steady.op, duration - 1) @ first_state
    low, high = np.array(first["low_C"]), np.array(first["high_C"])
    if duration == 1:
        return R.classify(low, high), final, low, high
    starts = np.empty((duration-1,8))
    value = first_state.copy()
    for i in range(duration-1):
        starts[i] = value[:8]
        value = steady.op @ value
    # Guard the floating-point reconstruction of the affine map.
    enclosure = describe(steady, starts.max(axis=0)+1e-7)
    high = np.maximum(high, enclosure["high_C"])
    lower = describe(steady, starts[-1])
    low = np.maximum(low, lower["low_C"])
    if R.classify(low, high) != "unresolved":
        return R.classify(low, high), final, low, high
    high = np.array(first["high_C"])
    for x in starts:
        check = describe(steady,x)
        low, high = np.maximum(low,check["low_C"]), np.maximum(high,check["high_C"])
    return R.classify(low, high), final, low, high

@njit(cache=True)
def affine(q, modes, dt, index, trans, gpu_area, dc, beta):
    a, b = np.eye(8), np.zeros(8)
    energy_map, energy_bias = np.zeros(8), 0.
    for i in range(len(modes)):
        key = modes[i]
        pos = index[i]
        m = trans[pos, key]
        row = gpu_area[pos,key]
        eq = dc[key] @ q[i]
        energy_map += beta[key] * (row @ a)
        energy_bias += q[i].sum() * dt[i] + beta[key]*(eq[1]*dt[i] + row @ (b-eq))
        a, b = m @ a, eq + m @ (b-eq)
    return a, b, energy_map, energy_bias


class Cycle(H.Cycle):
    def __init__(self, physics, plan):
        self.physics, self.plan = physics, plan
        when, watts, keys = plan.events
        steps = np.diff(when)
        periods, index = np.unique(steps, return_inverse=True)
        dt = periods * R.TICK
        mode = physics.mode[None,:,:]
        decay = np.exp(-dt[:,None,None]*mode)
        trans = (physics.vectors[None,:,:,:]*decay[:,:,None,:]) @ physics.inverse[None,:,:,:]
        area = (-np.expm1(-dt[:,None,None]*mode))/mode
        gpu_area = (physics.vectors[None,:,1,:]*area)[:,:,None,:] @ physics.inverse[None,:,:,:]
        a,b,j,h = affine(watts,keys,steps*R.TICK,index,np.ascontiguousarray(trans),
                         np.ascontiguousarray(gpu_area[:,:,0,:]),physics.dc,physics.beta)
        self.op = np.eye(10)
        self.op[:8,:8], self.op[:8,9] = a,b
        self.op[8,:8], self.op[8,9] = j,h+R.E["external_W"]
        assert a.min() >= -1e-10 and max(abs(np.linalg.eigvals(a))) < 1


def check_reference_cycle(physics, p):
    legacy = H.Cycle(physics, p)
    fast = Cycle(physics, p)
    np.testing.assert_allclose(fast.op, legacy.op, atol=3e-9, rtol=0)
