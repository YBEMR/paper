"""Fixed-mapping, per-GPU-request frequency coordination and exhaustive gate."""
from itertools import product

import numpy as np
from numba import njit

from xavier_runtime import (E, GPU, GPU_ACTIVE, GPU_IDLE, SWITCH, SWITCH_J, TICK)


@njit
def optimize(ready, latest, duration, heat_integral, coeff, horizon, initial=None):
    # Per-job completion tick and previous OPP completely describe future costs.
    # Layer times are relative to the release to avoid an n * horizon table.
    n, modes = duration.shape
    if n == 0:
        return np.empty(0, np.int64), 0.
    span = max(latest - ready) + 1
    pred_t = np.full((n, span, modes), -1, np.int32)
    pred_f = np.full((n, span, modes), -1, np.int8)
    state = np.full((span, modes), np.inf)
    previous_origin = 0
    older_clock = 0 if initial is None else initial
    for i in range(n):
        current = np.full((span, modes), np.inf)
        origin = ready[i]
        for dt in range(1 if i == 0 else span):
            t = previous_origin + dt
            for old in range(modes):
                if i == 0:
                    if old != older_clock:
                        continue
                    previous = 0.
                else:
                    previous = state[dt, old]
                    if not np.isfinite(previous):
                        continue
                for f in range(modes):
                    start = max(origin, t + SWITCH * (f != old))
                    end = start + duration[i, f]
                    if end > latest[i]:
                        continue
                    e = (previous + GPU_IDLE[old] * (start - t) * TICK
                         + SWITCH_J * (old != f)
                         + (GPU_IDLE[f] + GPU_ACTIVE[f]) * duration[i, f] * TICK
                         + coeff[f] * (heat_integral[end] - heat_integral[start]))
                    ix = end - origin
                    if e < current[ix, f]:
                        current[ix, f] = e
                        pred_t[i, ix, f], pred_f[i, ix, f] = dt, old
        state = current
        previous_origin = origin
    value = np.inf
    dt_best, mode = 0, 0
    for dt in range(span):
        for f in range(modes):
            cost = state[dt, f] + GPU_IDLE[f] * (horizon-previous_origin-dt) * TICK
            if cost < value:
                value, dt_best, mode = cost, dt, f
    if not np.isfinite(value):
        return np.empty(0, np.int64), value
    route = np.empty(n, np.int64)
    for i in range(n-1, -1, -1):
        route[i] = mode
        dt_best, mode = pred_t[i,dt_best,mode], pred_f[i,dt_best,mode]
    return route, value


def gate():
    proof = []
    for init, thermal, tight in product((0,1),(False,True),(False,True)):
        ready = np.array([20, 42, 78, 110])
        latest = ready + (32 if tight else 60)
        duration = GPU[[0,1,0,1]]
        horizon = 190
        integral = np.arange(horizon + 1, dtype=float)**2 / horizon * TICK
        coeff = np.array(E["gpu_active_beta_W_K"]) if thermal else np.zeros(2)
        route, optimum = optimize(ready,latest,duration,integral,coeff,horizon,init)

        def cost(sequence):
            end, old, total = 0, init, 0.
            for i, f in enumerate(sequence):
                start = max(ready[i], end + SWITCH * (old != f))
                finish = start + duration[i,f]
                if finish > latest[i]:
                    return np.inf
                total += (GPU_IDLE[old] * (start-end)
                          + (GPU_IDLE[f]+GPU_ACTIVE[f]) * (finish-start)) * TICK
                total += SWITCH_J * (old != f) + coeff[f]*(integral[finish]-integral[start])
                end, old = finish, f
            return total + GPU_IDLE[old] * (horizon-end) * TICK

        enumerated = min(cost(route_) for route_ in product(range(2),repeat=len(ready)))
        assert np.isclose(optimum, enumerated, rtol=0, atol=1e-12)
        assert not np.isfinite(optimum) or np.isclose(cost(route),optimum,rtol=0,atol=1e-12)
        proof.append(dict(initial=init, thermal=thermal, tight=tight, exhaustive_paths=2**len(ready),
                          optimum_J=float(optimum) if np.isfinite(optimum) else None))
    return proof
