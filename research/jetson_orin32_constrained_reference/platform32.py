"""Orin 32 GB candidate data and a six-node physical heat ledger."""

from dataclasses import dataclass
from itertools import product
from pathlib import Path
import csv
import gzip
import io
import json

import numpy as np

HERE = Path(__file__).resolve().parent
REG = json.loads((HERE / "registration.json").read_text(encoding="utf-8"))
RESULTS = HERE / "results"
NODE = ("cpu", "gpu", "dla", "internal", "ttp", "sink")
TREF = REG["ref_c"]
LIMIT = np.array([REG["temperature_limits"]["design_hot"]]*3 +
                 [np.inf, REG["temperature_limits"]["ttp"], np.inf])
SERVICE = REG["service"]
EPS = 1e-9


def save(output, name, records, compress=False):
    """Stable UTF-8 CSV, following the earlier thermal study's result format."""
    rows = list(records)
    if not rows:
        raise ValueError(f"No records for {name}")
    output.mkdir(parents=True, exist_ok=True)
    keys = list(dict.fromkeys(key for row in rows for key in row))
    stream = io.StringIO(newline="")
    writer = csv.DictWriter(stream, keys, lineterminator="\n")
    writer.writeheader()
    for row in rows:
        writer.writerow({k: format(v, ".12g") if isinstance(v, (float, np.floating)) else v
                         for k,v in row.items()})
    data = stream.getvalue().encode("utf-8")
    path = output / (name + (".csv.gz" if compress else ".csv"))
    path.write_bytes(gzip.compress(data, mtime=0) if compress else data)


def anchor(task, engine):
    return next(row for row in REG["anchors"] if (row["task"],row["engine"])==(task,engine))


def electrical_specs():
    yield from product(REG["modes"], REG["power_cases"], REG["latency_cases"], (False, True))


class Electrical:
    """Synthesize candidate, fixed-boundary services and once-booked module power."""
    def __init__(self, mode, power, timing, fallback, source_clock="r36"):
        self.mode = mode
        self.power = REG["power_cases"][power]
        self.timing = REG["latency_cases"][timing]
        self.fallback = fallback
        self.alpha = self.power["alpha"]
        self.source_clock = source_clock
        self.op = REG["modes"][mode]

    def timing_model(self, task, engine):
        row = anchor(task, engine)
        index = "AB".index(task)
        low = REG["reference_low"]
        max_op = REG["modes"]["maxn"]
        f_hi = max(max_op[engine])
        f_lo = low["gpu_r35"] if self.source_clock=="r35" and engine=="gpu" else low[engine]
        if engine == "gpu":
            tpc_exp, emc_exp = self.timing["gpu_abc"]
            floor_fraction = self.timing["floor_gpu"][index]
            tpc_lo = low["tpc"]
        else:
            tpc_exp, emc_exp = 0, self.timing["dla_emc"]
            floor_fraction = self.timing["floor_dla"][index]
            tpc_lo = max_op["tpc"]
        high, low_ms = row["ms"]
        floor = high*floor_fraction
        other = (max_op["tpc"]/tpc_lo)**tpc_exp * (max_op["emc"]/low["emc"])**emc_exp
        freq_exp = np.log((low_ms-floor)/((high-floor)*other))/np.log(f_hi/f_lo)
        assert freq_exp > 0
        return floor, high-floor, f_hi, freq_exp, tpc_exp, emc_exp

    def latency(self, task, engine, freq, tpc=7, emc=3200):
        floor, variable, high, exp, tpc_exp, emc_exp = self.timing_model(task,engine)
        return floor + variable*(high/freq)**exp*(7/tpc)**tpc_exp*(3200/emc)**emc_exp

    def cpu(self, task, device):
        i = "AB".index(task)
        scale = self.timing["cpu_scale"]
        handoff = self.timing["handoff_scale"]*SERVICE["handoff_cpu_ms"][device]
        return (np.array([SERVICE["cpu_pre_ms"][i], SERVICE["cpu_post_ms"][i]])*scale+handoff)/1000

    def main(self, task, device, gpu, dla):
        freq = gpu if device=="gpu" else dla
        base = self.latency(task,device,freq)/1000
        if device=="dla" and self.fallback:
            gpu_tail = (SERVICE["gpu_fallback_fraction"]["AB".index(task)]
                        *self.latency(task,"gpu",gpu)+SERVICE["fallback_reformat_ms"])/1000
            return [(2,base,"dla"), (1,gpu_tail,"gpu_fallback")]
        return [(1 if device=="gpu" else 2,base,device)]

    def idle(self, engine, freq):
        index = ("gpu","dla").index(engine)
        return self.power["idle"][index]*(0.45+0.55*freq/max(REG["modes"]["maxn"][engine]))

    def source_power(self, task, engine, freq, low=None):
        """Estimate activity over one idle-enabled engine with a declared boundary."""
        power = self.power
        row = anchor(task,engine)
        full = 1000*row["gmac"]/(np.array(row["ms"])*np.array(row["efficiency"]))
        known = REG["reference_low"]
        lo = known["gpu_r35"] if self.source_clock=="r35" and engine=="gpu" else known[engine]
        hi = max(REG["modes"]["maxn"][engine])
        baselines = power["background"]*np.array([1,power["mode15_bg_ratio"]])
        idle = np.array([self.idle(engine,hi),self.idle(engine,lo)])
        active = power["anchor_scale"]*full-baselines-idle
        assert min(active)>0
        # The low anchor contains the smaller resource configuration. Its use as a
        # curve endpoint is a declared prior, separate from the exact latency fit.
        exponent = np.log(active[0]/active[1])/np.log(hi/lo)
        assert exponent > 0
        if low is not None:
            return full[1 if low else 0], baselines[1 if low else 0], idle[1 if low else 0], active[1 if low else 0]
        return float(active[0]*(freq/hi)**exponent)

    def base_w(self, gpu, dla, bypass):
        background = self.power["background"]
        return np.array([0,self.idle("gpu",gpu),self.idle("dla",dla),
                         background*(1-bypass),background*bypass,0])

    def capacity(self, load):
        groups = []
        for gpu,dla in product(self.op["gpu"], self.op["dla"]):
            a,b = np.indices((REG["loads_a"]+1,load+1)).reshape(2,-1)
            counts = (REG["loads_a"]-a, a, load-b, b)
            utilization = np.zeros((4,len(a)))  # CPU pre, GPU, DLA, CPU post
            energy = np.zeros((3,len(a)))
            activation = np.zeros((2,len(a)))
            for task,dev,n in zip(("A","A","B","B"),("gpu","dla","gpu","dla"),counts):
                pre,post = self.cpu(task,dev)
                utilization[0] += pre*n
                utilization[3] += post*n
                energy[0] += (pre+post)*n*self.power["cpu_each"]
                for idx,duration,stage in self.main(task,dev,gpu,dla):
                    engine = "gpu" if idx==1 else "dla"
                    freq = gpu if idx==1 else dla
                    act = self.source_power(task,engine,freq)
                    utilization[idx] += duration*n
                    energy[idx] += duration*n*act
                    activation[idx-1] = np.maximum(activation[idx-1],np.where(n>0,act,0))
            peak = (self.base_w(gpu,dla,0).sum()+2*self.power["cpu_each"]+activation.sum(axis=0))
            conservative = peak*(1+self.alpha*(REG["temperature_limits"]["recommended_hot"]-TREF))
            cap = np.max(utilization,axis=0)<=1+EPS
            budget = conservative<=REG["power_limit_w"]+EPS
            groups.append(dict(gpu=np.full(len(a),gpu),dla=np.full(len(a),dla),a=a,b=b,
                               u=utilization.T,task_w=energy.T,cap=cap,budget=budget,
                               envelope=conservative))
        return {key:np.concatenate([g[key] for g in groups]) for key in groups[0]}

    def heat(self, grid, indices, bypass):
        local = grid["task_w"][indices].copy()
        local[:,1] += [self.idle("gpu",f) for f in grid["gpu"][indices]]
        local[:,2] += [self.idle("dla",f) for f in grid["dla"][indices]]
        bg = self.power["background"]
        return np.column_stack((local, np.full(len(indices),bg*(1-bypass)),
                                np.full(len(indices),bg*bypass), np.zeros(len(indices))))


@dataclass
class Network:
    g: np.ndarray
    c: np.ndarray
    balanced_shares: np.ndarray
    local_r: np.ndarray
    ambient: float

    def steady(self, watts, alpha=0):
        if alpha:
            diag = watts[...,None,:]*np.eye(len(self.c))*alpha
            rises = np.linalg.solve(self.g-diag,
                                    (watts*(1+alpha*(self.ambient-TREF)))[...,None])[...,0]
        else:
            rises = np.linalg.solve(self.g, watts.T).T
        actual = watts*(1+alpha*(self.ambient+rises-TREF))
        return self.ambient+rises,actual


def heat_net(family, rpa, ambient, cap_scale=1):
    source = REG["heat"]
    common, local = source["common"], np.array(source["local"][family])
    shares = (source["reference_balanced"]-common)/local
    q_ref = np.r_[shares, 1-shares.sum(),0,0]
    g = np.zeros((6,6))
    split = REG["external_plate_share"]
    for i,j,r in [(0,3,local[0]),(1,3,local[1]),(2,3,local[2]),(3,4,common),(4,5,rpa*split)]:
        edge = np.eye(6)[i]-np.eye(6)[j]
        g += np.outer(edge,edge)/r
    g[5,5] += 1/(rpa*(1-split))
    return Network(g,np.array(source["c_j_per_k"])*cap_scale,q_ref,local,ambient)


def describe(grid, i, prefix=""):
    info = dict(gpu_mhz=grid["gpu"][i],dla_mhz=grid["dla"][i],a_dla=int(grid["a"][i]),
                b_dla=int(grid["b"][i]),power_envelope_w=grid["envelope"][i])
    return {prefix+k:v for k,v in info.items()}
