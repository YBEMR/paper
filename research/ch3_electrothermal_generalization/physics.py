"""Passive four-node models and event-by-event affine thermal replay."""

import csv
from fractions import Fraction
import json

import numpy as np
from numba import njit
from scipy.optimize import minimize_scalar


AMBIENT = 35.0
REFERENCE = 35.0
LIMIT = 80.0
TICKS_PER_S = 10_000
NODES = ("CPU1", "CPU2", "GPU", "NPU")
PROBES = dict(equal=[.25]*4, cpu_only=[.5,.5,0,0], gpu_only=[0,0,1,0],
              npu_only=[0,0,0,1], accelerator_heavy=[.1,.1,.4,.4])


def load_electrical(directory):
    cfg = json.loads((directory / "p1_frozen.json").read_bytes())
    idle, busy = {}, {}
    for name in ("cpu_npu_profiles", "gpu_profiles"):
        with (directory / (name + ".csv")).open(newline="", encoding="utf-8") as stream:
            for row in csv.DictReader(stream):
                stage, clock = row["stage"], int(row["k"])
                domain = row.get("domain", "gpu")
                node = {"gpu": 2, "npu": 3}.get(domain, 0 if stage.endswith("pre") else 1)
                power = [float(Fraction(row[key])) for key in
                         ("idle_W", "idle_slope", "busy_W", "busy_slope")]
                assert idle.setdefault((node, clock), tuple(power[:2])) == tuple(power[:2])
                busy[node, clock, stage] = tuple(power[2:])
    return cfg, idle, busy


def all_states(idle, busy):
    """Busy stages, idle OPPs and old-OPP power during a legal DVFS transition."""
    result = [[] for _ in NODES]
    for (node, clock), (watts, slope) in sorted(idle.items()):
        result[node].extend([(clock, "idle", watts, slope),
                             (clock, "switch", watts+(1.5 if node < 2 else 3), slope)])
    for (node, clock, stage), (watts, slope) in sorted(busy.items()):
        result[node].append((clock, stage, watts, slope))
    return result


def parameters(cfg):
    g0, c0 = np.array(cfg["G"]), np.array(cfg["C"])
    g_ground = np.diag(g0.sum(axis=1))
    delta = g0 - g_ground
    original_proxy = np.linalg.inv(g0).mean()
    cases = {"Base": (g0, c0, 1., None, None)}
    for label, r in (("R025", .25), ("R050", .5), ("R125", 1.25)):
        cases[label] = (g0/r, c0, 1., None, None)

    def local(scale):
        g = g_ground + scale*delta
        return g*(np.linalg.inv(g).mean()/original_proxy)

    for target in (1., 3., 6.):
        def error(scale):
            h = np.linalg.inv(local(scale))
            return (h[2,2] - h[2,3] - target)**2
        fit = minimize_scalar(error, bounds=(1, 128), method="bounded",
                              options={"xatol": 1e-11})
        scale = min((1., fit.x, 128.), key=error)
        cases[f"L{target:g}"] = (local(scale), c0, 1., target, scale)
    for label, factor in (("C025", .25), ("C050", .5), ("C200", 2.), ("C500", 5.)):
        cases[label] = (g0, c0*factor, 1., None, None)
    for label, factor in (("B000", 0.), ("B050", .5), ("B200", 2.)):
        cases[label] = (g0, c0, factor, None, None)
    return cases


def precheck(name, params, cfg, idle, busy):
    g, c, factor, target, scale = params
    assert cfg["nodes"] == list(NODES) and cfg["reference_C"] == REFERENCE
    assert cfg["start_tick_ms"] == .1 and cfg["external_W"] == .3
    assert cfg["limit_C"] == LIMIT and cfg["default_deadline_ms"] == 300
    limits = np.array(cfg["valid_C"])
    root = np.sqrt(np.outer(c,c))
    states = all_states(idle, busy)
    p0, b0 = np.array([idle[node, 0] for node in range(4)]).T
    b0 = b0*factor
    b_max = np.array([max(state[3] for state in items) for items in states])*factor
    b_min = np.array([min(state[3] for state in items) for items in states])*factor
    h = np.linalg.inv(g)
    response = {key: (h@power).tolist() for key, power in PROBES.items()}
    eigen = lambda beta: np.linalg.eigvalsh((g-np.diag(beta))/root)
    no_feedback, idle_modes, worst_modes = map(eigen, (np.zeros(4), b0, b_max))
    initial = AMBIENT + np.linalg.solve(g-np.diag(b0), p0+b0*(AMBIENT-REFERENCE))
    minimum = min(w+factor*b*(temp-REFERENCE) for items in states
                  for _, _, w, b in items for temp in limits)
    reasons = []
    if not (np.all(c>0) and np.array_equal(g,g.T) and
            np.all(g[np.triu_indices(4,1)]<0) and min(g.sum(axis=1))>0):
        reasons.append("nonpositive physical thermal component")
    if minimum < 0:
        reasons.append("negative electrical state power in the model temperature range")
    if min(worst_modes) <= 0:
        reasons.append("noncontractive worst-state feedback in the capacity norm")
    if not np.all((initial>=limits[0]) & (initial<=limits[1])):
        reasons.append("idle initial temperature outside the original model range")
    # The native Taylor implementation has hard-coded guards beyond physical validity.
    native_rate = -g/c[:,None] + np.diag(b_max/c)
    native_extents = np.array([
        max(abs((g.sum(axis=1)[node]*AMBIENT + w - REFERENCE*factor*b)/c[node])
            for _,_,w,b in items) for node,items in enumerate(states)])
    native_corners = np.array([np.abs(-g/c[:,None]+np.diag(beta/c)).sum(axis=1)
                               for beta in (b_min,b_max)])
    native_limits = dict(infinity_norm=native_corners.max(),
                         affine_inf_W_over_C=max(native_extents),
                         max_row_sum=max(native_rate.sum(axis=1)),
                         max_coeff_W_per_K=max(abs(factor*state[3]) for items in states for state in items),
                         max_coeff_W=max(abs(state[2]) for items in states for state in items))
    native_limits["state_box_pass"] = bool(
        native_limits["infinity_norm"] <= 5 and native_limits["affine_inf_W_over_C"] <= 400
        and native_limits["max_row_sum"] < 0 and native_limits["max_coeff_W_per_K"] <= .1
        and native_limits["max_coeff_W"] <= 12)
    return dict(model=name, valid=not reasons, errors=reasons, G_W_K=g.tolist(), C_J_K=c.tolist(),
                ambient_links_W_K=g.sum(axis=1).tolist(), minimum_power_W=minimum,
                legal_node_state_counts=[len(x) for x in states],
                beta_factor=factor, beta_max_W_K=b_max.tolist(), idle_beta_W_K=b0.tolist(),
                initial_C=initial.tolist(), resistance_K_W=h.tolist(), transfer_target_K_W=target,
                coupling_multiplier=scale, gpu_to_npu_gpu_drop_K_W=h[2,2]-h[2,3],
                npu_to_gpu_npu_drop_K_W=h[3,3]-h[3,2], no_feedback_tau_s=(1/no_feedback).tolist(),
                idle_tau_s=(1/idle_modes).tolist(), worst_feedback_tau_s=(1/worst_modes).tolist(),
                probe_rises_K_W=response, mean_proxy_K_W=np.mean(response["equal"]),
                max_proxy_K_W=max(response["equal"]), native_guard=native_limits)


def predictors(events, initial, g, c, factor, truth, horizon):
    """Native averaged-coefficient predictor using identical boundaries in the replay."""
    from scipy.linalg import expm

    windows = (horizon-3010)//TICKS_PER_S
    current = initial.copy()
    errors, diagnostics = [], []
    for j in range(windows):
        start = TICKS_PER_S*j
        base_peak = max(current)
        means = []
        for left in range(start, start+TICKS_PER_S, 2500):
            right = left+2500
            first = np.searchsorted(events[:,1], left, side="right")
            last = np.searchsorted(events[:,0], right)
            block = events[first:last]
            weights = np.minimum(block[:,1],right)-np.maximum(block[:,0],left)
            moment = weights @ block[:,2:10]/2500
            moment[4:] *= factor
            means.append(moment)
            current = affine_predict(current, moment, g, c, .25, expm)
            base_peak = max(base_peak, max(current))
            index = np.searchsorted(events[:,1], right)
            assert events[index,1] == right
            errors.extend((current-truth[index,0:4]).tolist())
        extension = max(affine_predict(current, np.mean(means,axis=0),g,c,1.,expm))
        if j < windows-1:
            future = max(0, np.searchsorted(events[:,0], start+2*TICKS_PER_S))
            left = np.searchsorted(events[:,1], start, side="right")
            actual = float(np.max(truth[left:future,4:8]))
            diagnostics.append((j, base_peak, max(base_peak, extension), actual))
    return float(np.mean(np.abs(errors))), max(map(abs,errors)), diagnostics


def affine_predict(temperature, moment, g, c, duration, expm):
    matrix = np.zeros((5,5))
    matrix[:4,:4] = (np.diag(moment[4:])-g)/c[:,None]
    matrix[:4,4] = moment[:4]/c
    step = expm(duration*matrix)
    return AMBIENT + step[:4,:4]@(temperature-AMBIENT) + step[:4,4]


def replay(events, g, c, factor, initial, reset_ticks=()):
    scaled = events.copy()
    scaled[:,6:10] *= factor
    beta, codes = np.unique(scaled[:,6:10], axis=0, return_inverse=True)
    root = np.sqrt(c)
    values, vectors = np.linalg.eigh((np.array([np.diag(row) for row in beta])-g)/np.outer(root,root))
    assert np.all(values < 0)
    reset = np.isin(events[:,0], reset_ticks)
    return propagate(scaled,codes,values,vectors,root,initial,reset)


@njit
def propagate(events, codes, values, vectors, root, initial, reset):
    x = initial-AMBIENT
    energy = np.zeros(4)
    maximum_low, maximum_high = initial.copy(), initial.copy()
    minimum_low, minimum_high = initial.copy(), initial.copy()
    trace = np.empty((len(events),8))
    for i in range(len(events)):
        if reset[i]:
            x = initial-AMBIENT
        lam, vec = values[codes[i]], vectors[codes[i]]
        beta = events[i,6:10]
        watts = events[i,2:6]
        dt = (events[i,1]-events[i,0])/TICKS_PER_S
        u = (x*root) @ vec
        dv = u*lam + (watts/root) @ vec
        z = lam*dt
        term = np.expm1(z)
        finish = ((u+term/lam*dv) @ vec.T)/root
        drift = ((dt*u+(term-z)/(lam*lam)*dv) @ vec.T)/root
        energy += dt*watts + beta*drift
        slope = dv @ vec.T / root
        curvature = np.max(np.abs(lam))*np.sqrt(np.sum(dv*dv))/root
        margin = np.where(np.abs(slope)>curvature*dt+1e-10, 0., curvature*dt*dt/8)
        lo = np.minimum(x,finish) + AMBIENT
        hi = np.maximum(x,finish) + AMBIENT
        minimum_low = np.minimum(minimum_low,lo-margin)
        minimum_high = np.minimum(minimum_high,lo)
        maximum_low = np.maximum(maximum_low,hi)
        maximum_high = np.maximum(maximum_high,hi+margin)
        trace[i,:4] = finish + AMBIENT
        trace[i,4:8] = hi+margin
        x = finish
    return energy, maximum_low, maximum_high, minimum_low, minimum_high, trace
