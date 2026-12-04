"""Explicit electric attribution and passive RC candidates for normal-mode NX 8GB."""
import csv
from dataclasses import dataclass
from functools import lru_cache
import json
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
OUT = HERE / "results"
REG = json.loads((HERE / "REGISTRATION.json").read_text(encoding="utf8"))
FROZEN = json.loads((HERE / "inputs/frozen_models.json").read_text(encoding="utf8"))
with (HERE / "inputs/archet_anchors.csv").open(encoding="utf8", newline="") as handle:
    ANCHORS = {row["task"]: row for row in csv.DictReader(handle)}
TASKS = REG["tasks"]
DEVICES = ("gpu", "dla")
CPU = REG["electrical"]
REFERENCE = REG["anchor_C"]

def anchor(task, device, block):
    row = ANCHORS[task]
    ms = float(row[f"{block}_{device}_ms"])
    mj = 1000 * float(row["gmac"]) / float(row[f"{block}_{device}_eff"])
    return ms / 1000, mj / ms, mj

def device_idle(device, clock):
    return CPU["base_device_idle_W"][DEVICES.index(device)] * (
        .45 + .55 * clock / REG["modes"]["MAXN"][device][-1])

class Electric:
    def __init__(self, mode, pair, family="nominal", fallback=False):
        self.mode = mode
        self.tasks = tuple(pair)
        self.family = family
        self.fallback = fallback
        self.agx = mode == "agx"
        if self.agx:
            assert self.tasks == ("ResNet50", "ResNet34-SSD") and not fallback
            ref = FROZEN["agx"]
            self.clocks = tuple(tuple(ref["opp_mhz"][name]) for name in DEVICES)
            self.actions = {(r["gpu_mhz"], r["dla_mhz"]): r for r in ref["actions"]}
        else:
            self.spec = REG["modes"][mode]
            self.clocks = tuple(tuple(self.spec[dev]) for dev in DEVICES)
            self.background = self.spec["idle_W"][family == "high_idle"] - sum(CPU["base_device_idle_W"])

    @lru_cache(maxsize=None)
    def shape(self, task, dev, clock):
        hi_dt, hi_w, _ = anchor(task, dev, "nx_maxn")
        lo_dt, lo_w, _ = anchor(task, dev, "nx_10w")
        hi_clock = REG["modes"]["MAXN"][dev][-1]
        lo_clock = REG["modes"]["10W"][dev][-1]
        emc = (3200 / self.spec["emc"]) ** CPU["nx_group_emc_exponent"]
        low_emc = (3200 / 2133) ** CPU["nx_group_emc_exponent"]
        if dev == "gpu":
            def clock_factor(f):
                return .22 + .78 * (hi_clock / f) ** .96
            tpc_exp = np.log(lo_dt / hi_dt / clock_factor(lo_clock) / low_emc) / np.log(2)
            duration = hi_dt * clock_factor(clock) * (4 / self.spec["tpc"]) ** tpc_exp * emc
        else:
            exponent = np.log(lo_dt / hi_dt / low_emc) / np.log(hi_clock / lo_clock)
            duration = hi_dt * (hi_clock / clock) ** exponent * emc
        bg_hi = REG["modes"]["MAXN"]["idle_W"][self.family == "high_idle"] - sum(CPU["base_device_idle_W"])
        bg_lo = REG["modes"]["10W"]["idle_W"][self.family == "high_idle"] - sum(CPU["base_device_idle_W"])
        high = hi_w - bg_hi - device_idle(dev, hi_clock)
        low = lo_w - bg_lo - device_idle(dev, lo_clock)
        scale_lo = .775 if dev == "gpu" else 1.
        scale = .55 + .45 * self.spec["tpc"] / 4 if dev == "gpu" else 1.
        exponent = np.log(low / high / scale_lo) / np.log(lo_clock / hi_clock)
        # The two-mode fit is anchored. Its slope includes voltage, EMC and attribution.
        active = high * (clock / hi_clock) ** exponent * scale
        assert min(active, duration) > 0
        return duration, active

    @lru_cache(maxsize=None)
    def base(self, freq):
        if self.agx:
            q = self.actions[freq]["base_w_by_node"]
            return np.array([q[0], q[1], q[2], sum(q[3:])])
        return np.array([0., device_idle("gpu", freq[0]), device_idle("dla", freq[1]), self.background])

    @lru_cache(maxsize=None)
    def stages(self, k, target, freq):
        if self.agx:
            a = self.actions[freq]
            return tuple((int(lane), t, w) for lane, t, w in zip(
                a["lane"][k][target], a["stage_second"][k][target], a["increment_w"][k][target]) if lane >= 0)
        task = self.tasks[k]
        clock = freq[target]
        stage_ms = REG["cpu_pre_post_ms"][task]
        scale = (3200 / self.spec["emc"]) ** CPU["cpu_emc_sensitivity"]
        prep, post = [(x * scale + [0.10, 0.20][target]) / 1000 for x in stage_ms]
        duration, watts = self.shape(task, DEVICES[target], clock)
        main = [(target + 1, duration, watts)]
        if target and self.fallback:
            gpu_duration, gpu_watts = self.shape(task, "gpu", freq[0])
            main.append((1, gpu_duration * (.10 if k == 0 else .20) + .0001, gpu_watts))
        return ((0, prep, CPU["cpu_busy_each_W"]), *main, (3, post, CPU["cpu_busy_each_W"]))

    def reference_j(self, task, target, freq):
        dev = DEVICES[target]
        if self.agx:
            return anchor(task, dev, "agx_maxn")[2] / 1000
        block = "nx_10w" if self.mode == "10W" else "nx_maxn"
        return anchor(task, dev, block)[2] / 1000

    def slopes(self, flavor):
        gpus = self.clocks[0]
        if flavor != "freq":
            return {f: .008 * (flavor == "uniform") for f in gpus}
        curve = np.array(FROZEN["tx2_resnet_slopes"])
        coords = (curve[:, 0] - curve[0, 0]) / (curve[-1, 0] - curve[0, 0])
        local = np.linspace(0, 1, len(gpus)) if len(gpus) == 1 else (np.array(gpus)-gpus[0])/(gpus[-1]-gpus[0])
        beta = np.interp(local, coords, curve[:, 1])
        return dict(zip(gpus, beta * (.008 / beta.mean())))

@dataclass
class Network:
    name: str
    nodes: tuple
    g: np.ndarray
    c: np.ndarray
    injection: np.ndarray
    hot: tuple
    auxiliary: tuple = ()
    top: int = -1
    board: int = -1
    package_top: float | None = None
    package_board: float | None = None
    external: float | None = None
    target_half: float | None = None
    target_transfer: float | None = None

    @property
    def gpu(self):
        return self.nodes.index("gpu")

    @property
    def dla(self):
        return self.nodes.index("dla")

    def limits(self, junction):
        lim = np.full(len(self.c), np.inf)
        lim[list(self.hot)] = junction
        for index, limit in self.auxiliary:
            lim[index] = limit
        return lim

    def matrix(self, beta):
        g = self.g.copy()
        g[self.gpu, self.gpu] -= beta
        return g

    def steady(self, q, ambient, beta):
        rhs = q @ self.injection.T
        rhs[..., self.gpu] += beta * (ambient - REFERENCE)
        return np.linalg.solve(self.matrix(beta), rhs.T).T + ambient

def coupling(n, edges, ambient):
    g = np.diag([ambient.get(i, 0.) for i in range(n)])
    for i, j, r in edges:
        assert r > 0
        g[i, i] += 1 / r
        g[j, j] += 1 / r
        g[i, j] -= 1 / r
        g[j, i] -= 1 / r
    return g

def nx(name, mode="MAXN", transfer=.25, half=.55, external=1.):
    jc, jb, _ = REG["modes"][mode]["theta"]
    if name == "base":
        nodes = ("cpu", "gpu", "dla", "sink")
        edges = [(i, 3, 3 * jc) for i in range(3)]
        g = coupling(4, edges, {3: 1 / external})
        c = [.5, .55, .55, 27.]
        result = Network(name, nodes, g, np.array(c), np.eye(4), (0,1,2),
                         top=3, package_top=jc, external=external, target_half=half)
    else:
        nodes = ("cpu", "gpu", "dla", "die", "sink", "pcb")
        side = (.40 if name == "local_dominant" else
                REG["thermal"]["local_shunt_W_K"] if name == "local_sink" else 0.)
        differential = 1 / (1 / transfer - side)
        spoke = 1.35 * differential
        cross = 3 / (1 / differential - 1 / spoke)
        # The isolated-path package constraints apply to uniform heat loading.
        # Large local-resistance models retain a separate TIM path and report deviations.
        r_top = max(.035, jc - spoke / 3)
        r_board = max(.1, jb - spoke / 3)
        edges = [(i, 3, spoke) for i in range(3)]
        edges += [(0,1,cross), (0,2,cross), (1,2,cross), (3,4,r_top), (3,5,r_board)]
        outside = {i:side for i in range(3)}
        outside.update({4:1/external, 5:1/REG["thermal"]["pcb_ambient_K_W"]})
        g = coupling(6, edges, outside)
        c = np.array([.55,.55,.55,REG["thermal"]["die_C"],27.,REG["thermal"]["pcb_C"]])
        injection = np.zeros((6,4))
        injection[:3,:3] = np.eye(3)
        injection[3,3], injection[5,3] = .65,.35
        result = Network(name,nodes,g,c,injection,(0,1,2),((5,85.),),4,5,
                         spoke/3+r_top,spoke/3+r_board,external,half,transfer)
    # GPU and DLA capacities are equal, so their antisymmetric transfer is one mode.
    c_gpu = half * transfer_amplitude(result)[0] ** -1 / np.log(2)
    result.c[1:3] = c_gpu
    return result

def reference_nets():
    agx, p1 = FROZEN["agx"], FROZEN["p1"]
    injection = np.zeros((6,4))
    injection[:4,:4] = np.eye(4)
    g = np.array(agx["thermal_conductance_w_per_k"])
    c = np.array(agx["capacity_j_per_k"])
    yield Network("agx",tuple(agx["node_names"]),g,c,injection,(0,1,2),((4,80.),),4,external=1.)
    yield Network("p1_transfer",("cpu_pre","cpu_post","gpu","dla"),np.array(p1["G"]),
                  np.array(p1["C"]),np.array([[.5,0,0,.5],[.5,0,0,.5],[0,1,0,0],[0,0,1,0]]),
                  (0,1,2,3))

def modes(net, beta=0.):
    root = np.sqrt(net.c)
    rate, v = np.linalg.eigh(net.matrix(beta) / np.outer(root, root))
    assert np.min(rate) > 0
    return rate, v / root[:,None], v.T * root

def transfer_amplitude(net, beta=0.):
    g = net.matrix(beta)
    p = net.injection[:,1] - net.injection[:,2]
    rate, restore, transform = modes(net,beta)
    dc = np.linalg.solve(g,p)
    return float(dc[net.gpu]), rate, restore * (transform @ dc)

def step_metrics(net, beta=0.):
    r, rate, amp = transfer_amplitude(net,beta)
    index = net.gpu
    def time_at(mask, fraction):
        final = float(np.sum(mask))
        lo, hi = 0., 30/rate.min()
        for _ in range(64):
            t = (lo+hi)/2
            if mask @ (-np.expm1(-t*rate)) < fraction*final:
                lo=t
            else:
                hi=t
        return (lo+hi)/2
    inv = np.linalg.inv(net.matrix(beta))
    gain = beta * np.linalg.inv(net.g)[index,index]
    sink_t50 = time_at((modes(net,beta)[1] * (modes(net,beta)[2] @ (inv @ net.injection[:,3])))[net.top],.5) if net.top >= 0 else None
    return dict(transfer_K_W=r, half_s=time_at(amp[index],.5),
                gap_K_W=float(np.sum(amp[index]-amp[net.dla])),
                gpu_self_K_W=float(inv[index,index]),dla_self_K_W=float(inv[net.dla,net.dla]),
                gpu_from_dla_K_W=float(inv[index,net.dla]), dla_from_gpu_K_W=float(inv[net.dla,index]),
                slowest_s=1/rate.min(), sink_half_s=sink_t50, loop_gain=float(gain),
                cap_total_J_K=float(sum(net.c)), theta_top=net.package_top,theta_board=net.package_board)
