"""Isolated task-specific profiles and frozen eight-node continuous replay."""

import argparse
import csv
from dataclasses import dataclass, replace
from hashlib import sha1, sha256
from functools import lru_cache
import json
import os
from pathlib import Path
import sys

for var in ("OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "OMP_NUM_THREADS", "NUMBA_NUM_THREADS"):
    os.environ[var] = "1"

import numpy as np
from scipy.linalg import eigh, expm
from scipy.optimize import linprog
from numba import njit

from tx2 import HERE, REG, write_csv, write_json

NODES = np.array([0, 1, 2, 3, 4, 6])
SEGMENTS = tuple([np.s_[:8], np.s_[8:]])
RAIL_SOURCE = "jetson_task_profile_screening/results/archet_profiles.csv"


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def array(value):
    return np.asarray(value)


def blob_matches(path, blob):
    raw = path.read_bytes().replace(b"\r\n", b"\n")
    assert sha1(f"blob {len(raw)}\0".encode()+raw).hexdigest() == blob, path


def freeze(sources, archet=None):
    for rel, digest in load(HERE / "FROZEN_INPUTS.json").items():
        blob_matches(archet if rel == RAIL_SOURCE and archet else sources / rel, digest)
    xavier = sources / "jetson_xavier_reference_model"
    e = load(xavier / "XAVIER_STUDY.json")["electrical"]
    file = archet or sources / RAIL_SOURCE
    with file.open(encoding="utf-8-sig", newline="") as stream:
        evidence = list(csv.DictReader(stream))
    assert len(evidence) == 100 and sum(bool(r["latency_ms"]) for r in evidence) == 90
    paired = {}
    for r in evidence:
        key = tuple(r[k] for k in ("board", "memory_gb", "power_mode", "network"))
        paired.setdefault(key, {})[r["target"]] = r
    for ways in paired.values():
        for r in ways.values():
            if r["latency_ms"]:
                energy = 1000*float(r["gmac"])/float(r["efficiency_gmac_s_w"])
                assert abs(energy - float(r["module_equiv_mj"])) < 1e-8
    write_csv("archet_same_source.csv", evidence)
    write_csv("archet_orderings.csv", [
        dict(zip(("board", "memory_gb", "mode", "network"), key)) |
        {"gpu_ms": g["latency_ms"], "dla_ms": d["latency_ms"], "gpu_mJ": g["module_equiv_mj"],
         "dla_mJ": d["module_equiv_mj"], "winner": ("DLA" if float(d["module_equiv_mj"]) <
         float(g["module_equiv_mj"]) else "GPU") if d["module_equiv_mj"] else "no_DLA_record"}
        for key, ways in paired.items() for g, d in [(ways["GPU"], ways["DLA"])]])
    selected = [(key[-1], ways) for key, ways in paired.items() if key[:3] == ("AGX", "32", "MAXN")]
    assert len(selected) == 5
    names = [k for k, _ in selected]
    g, d = (array([float(w[r]["latency_ms"]) for _, w in selected]) for r in ("GPU", "DLA"))
    pg, pd = (array([float(w[r]["module_equiv_w"]) for _, w in selected]) for r in ("GPU", "DLA"))
    p = array(e["gpu_increment_W"])
    beta = load(HERE / "tx2_summary.json")["gpu_rail_transfer_proxy_fraction_per_K"]
    slopes = array([beta[k]["median"] for k in ("low", "high")])
    assert np.all(slopes >= 0)
    tick = .0001

    def definition(tasks, gpu_at_high, dla, gpu_p, dla_p, beta_p, pre, post, precision):
        k = len(tasks)
        tt = np.column_stack((gpu_at_high*e["gpu_MHz"][1]/e["gpu_MHz"][0], gpu_at_high, dla))
        inc = np.column_stack((np.broadcast_to(gpu_p, (k,2)), np.broadcast_to(dla_p,(k,))))
        return {"tasks": tasks, "precision_contract": precision, "source_latency_ms": tt.tolist(),
                "duration_ticks": np.ceil(tt/(1000*tick)-1e-9).astype(int).tolist(),
                "pre_ticks": np.ceil(array(pre)/(1000*tick)-1e-9).astype(int).tolist(),
                "post_ticks": np.ceil(array(post)/(1000*tick)-1e-9).astype(int).tolist(),
                "activity_increment_W": inc.tolist(), "gpu_beta_W_K": np.broadcast_to(beta_p,(k,2)).tolist()}
    legacy = definition(e["classes"], array(e["gpu_ms_at_1377"]), array(e["dla0_ms_fixed"]), p,
                        e["dla0_increment_W"], e["gpu_active_beta_W_K"], e["cpu_pre_ms"], e["cpu_post_ms"],
                        "frozen FP16 synthetic contract")
    common = (names, g, d)
    cpu = ([.2]*len(names), [.2]*len(names), "synthetic INT8 identical service for GPU and DLA, one abstract request")
    uniform = definition(*common, p, e["dla0_increment_W"], [0,0], *cpu)
    gpu_p = np.outer(pg/pg.mean(), p)
    dla_p = pd/pd.mean()*e["dla0_increment_W"]
    task = definition(*common, gpu_p, dla_p, [0,0], *cpu)
    transferred = definition(*common, gpu_p, dla_p, gpu_p*slopes, *cpu)
    profiles = {"E0": legacy, "E0-matched": uniform, "E1": task, "E2": transferred}
    write_json("profiles.json", {"tick_s": tick, "ref_C": 35, "clock_labels_MHz": e["gpu_MHz"]+[e["dla_cap_MHz"]],
               "source_anchor_mean_module_proxy_W": {"GPU": pg.mean(), "DLA": pd.mean()},
               "task_shape_gpu": dict(zip(names, (pg/pg.mean()).tolist())),
               "task_shape_dla": dict(zip(names, (pd/pd.mean()).tolist())),
               "relative_slope_per_K": slopes.tolist(), "profiles": profiles, "electrical_common": e})
    rows = []
    for label, p0 in profiles.items():
        for i, task in enumerate(p0["tasks"]):
            for j, (device, f) in enumerate(zip(("GPU","GPU","DLA"),e["gpu_MHz"]+[e["dla_cap_MHz"]])):
                watts = p0["activity_increment_W"][i][j]
                dt = p0["duration_ticks"][i][j]*1000*tick
                idle = (e["gpu_idle_W"]+[e["dla_idle_W_including_dla1"]])[j]
                rows.append({"profile": label, "task": task,"device": device,"model_clock_MHz": f,
                             "duration_ms": dt, "device_idle_W": idle, "activity_increment_W": watts,
                             "busy_device_W": idle+watts, "beta_W_K": (p0["gpu_beta_W_K"][i]+[0])[j],
                             "active_reference_mJ": watts*dt})
    write_csv("electrical_profiles.csv", rows)


@dataclass
class Profile:
    name: str
    tasks: tuple
    duration: np.ndarray
    watts: np.ndarray
    beta: np.ndarray
    pre: np.ndarray
    post: np.ndarray
    idle: np.ndarray
    fixed: np.ndarray
    cpu_pre_W: float
    cpu_post_W: float
    external: float
    switch_ticks: int
    switch_W: float
    tick: float = .0001
    ambient: float = 35
    deadline_ticks: int = 350

    @property
    def k(self):
        return len(self.tasks)

    @property
    def costs(self):
        return self.watts*self.duration*self.tick

    @property
    def switch_j(self):
        return self.switch_ticks*self.tick*self.switch_W

    @property
    def legal_routes(self):
        return self.duration+(self.pre+self.post)[:,None] <= self.deadline_ticks

    def base(self, clock):
        result = self.fixed.copy()
        result[1] = self.idle[clock]
        return result


@lru_cache(maxsize=None)
def profile(name):
    data = load(HERE / "profiles.json")
    item = data["profiles"][name]
    e = data["electrical_common"]
    return Profile(name, tuple(item["tasks"]), array(item["duration_ticks"]),
                   array(item["activity_increment_W"]), array(item["gpu_beta_W_K"]),
                   array(item["pre_ticks"]), array(item["post_ticks"]), array(e["gpu_idle_W"]),
                   array([e["cpu_idle_W"],0,e["dla_idle_W_including_dla1"],e["PVA_W"],e["DRAM_W"],0,0,0]),
                   e["cpu_pre_increment_W"], e["cpu_post_increment_W"], e["external_W"],
                   round(e["gpu_switch_ms"]/(1000*data["tick_s"])), e["gpu_switch_increment_W"])


def models(sources):
    spec = load(sources / "jetson_xavier_reference_model/five_family_models.json")
    return spec["main"]


def bind_runtime(sources):
    global R, thermal
    sys.path.insert(0, str(sources / "jetson_xavier_reference_model"))
    import xavier_runtime as R
    import thermal
    assert R.TICK == .0001 and R.TEMP == 35 and R.DEADLINE == 350


def linear_components(p, net):
    t = p.duration*p.tick
    k = p.k
    use = np.stack((t*array([1,1,0]), t*array([0,0,1]),
                    np.broadcast_to(p.pre[:,None]*p.tick,(k,3)),
                    np.broadcast_to(p.post[:,None]*p.tick,(k,3)))).reshape(4,-1)
    task = np.repeat(np.eye(k),3,axis=1)
    step = np.zeros((8,k,3))
    step[0] = (p.pre*p.cpu_pre_W+p.post*p.cpu_post_W)[:,None]*p.tick
    step[1] = p.costs*array([1,1,0])
    step[2] = p.costs*array([0,0,1])
    heat = step.reshape(8,-1)
    return use, task, heat, net.dc @ heat


def capacity(p, net, thermal_limit):
    use, task, _, dc = linear_components(p, net)
    constraints = np.c_[use, np.zeros(4)]
    rhs = np.ones(4)
    if thermal_limit:
        constraints = np.vstack((constraints, np.c_[dc[NODES],np.zeros(len(NODES))]))
        rhs = np.r_[rhs, 80-p.ambient-(net.dc @ p.base(0))[NODES]]
    ans = linprog(np.r_[np.zeros(3*p.k), -1.], A_eq=np.c_[task,-np.ones(p.k)],
                  b_eq=np.zeros(p.k), A_ub=constraints, b_ub=rhs,
                  bounds=[(0,None) if ok else (0,0) for ok in p.legal_routes.ravel()]+[(0,None)],
                  method="highs")
    assert ans.success
    return -ans.fun


def freeze_cases(sources):
    histories = load(sources / "jetson_xavier_hot_history/histories.json")
    payloads = models(sources)
    rows = []
    fractions = {"light": .45, "medium": .70, "heavy": .88, "critical": .98}
    for name, model, load_name, stream, history in REG["route_b"]["candidate_cases"]:
        h = histories[model][history]
        assert h["admitted"] and h["drained"] and max(array(h["history_hi_C"])[NODES]) <= 80
        p = profile(name)
        control = p if name == "E0" else profile("E1")
        net = thermal.from_payload(payloads[model])
        compute = capacity(control,net,False)
        steady = capacity(control,net,True)
        def req(level):
            return int(min(.95*compute, fractions[level]*min(compute, steady)))
        rate, low = req(load_name), req("light")
        counts = [low]*8+[rate]*8 if stream == "low-high" else [rate]*8+[low]*8 if stream == "high-low" else [rate]*16
        release, kind, _, _ = jobs(p, counts)
        key = "-".join((name,model,load_name,stream))
        rows.append({"id":key, "profile":name,"model":model,"stream":stream,"history":history,
                     "counts_per_task":counts,"requests":len(release),"horizon_s":16,"deadline_ms":35,
                     "release_kind_sha256": sha256(array([release,kind]).astype("<i8").tobytes()).hexdigest(),
                     "compute_upper_per_task_s":compute,"reference_steady_thermal_relax_upper_per_task_s":steady,
                     "legal_routes_low_high_dla":dict(zip(p.tasks,p.legal_routes.tolist())),
                     "history_record":h})
    write_json("cases.json",rows)


def jobs(p, rates):
    per_s = round(1/p.tick)
    release, kind, ordinal, window = [],[],[],[]
    for w, n in enumerate(rates):
        count = n*p.k
        release.extend(w*per_s + np.round((np.arange(count)+.5)*per_s*.95/count).astype(int))
        kind.extend(np.tile(np.arange(p.k),n))
        ordinal.extend(np.repeat(np.arange(n),p.k))
        window.extend(np.full(count,w))
    return tuple(array(v).astype(np.int64) for v in (release,kind,ordinal,window))


@dataclass(frozen=True)
class Stage:
    dla: tuple
    high: tuple
    pattern: int = 0


def stage(dla, high, pattern=0):
    return Stage(tuple(map(int,dla)),tuple(map(int,high)),int(pattern))


def genotype(plan):
    return [dict(dla=s.dla,high=s.high,pattern=s.pattern) for s in plan]


def allocate(p, plan, rates, job):
    _, kind, ordinal, window = job
    row = window//8
    n = array(rates)[window]
    d = array([s.dla for s in plan])[row,kind]
    h = array([s.high for s in plan])[row,kind]
    g = n-d
    taken = ordinal*d//n
    who = (((ordinal+1)*d//n) > taken).astype(np.int64)
    ix = ordinal-taken
    patterns = array([s.pattern for s in plan])[row]
    front = ix < h
    back = ix >= g-h
    center = (ix >= (g-h)//2) & (ix < (g-h)//2+h)
    nzg = np.maximum(g,1)
    spread = (ix+1)*h//nzg > ix*h//nzg
    clocks = np.choose(patterns,(front,back,center,spread)).astype(np.int64)
    clocks[who == 1] = 0
    return who, clocks


def verify(p, job, who, clocks, timing, initial):
    release, k, _, _ = job
    start, end, switches, outgoing = timing
    assert np.all(start[:,0] >= release) and np.all(start[:,1:] >= end[:,:-1])
    lengths = p.duration[k,np.where(who==1,2,clocks)]
    assert np.array_equal(end-start, np.c_[p.pre[k], lengths, p.post[k]])
    g, d = np.flatnonzero(who==0), np.flatnonzero(who==1)
    for a, subset in ((0,np.arange(len(who))),(1,g),(1,d),(2,np.argsort(start[:,2]))):
        assert np.all(start[subset[1:],a] >= end[subset[:-1],a])
    if len(g):
        previous_end = np.r_[0,end[g[:-1],1]]
        previous_f = np.r_[initial,clocks[g[:-1]]]
        changed = previous_f != clocks[g]
        tr = switches[g][changed]
        assert np.all(tr[:,0] >= previous_end[changed])
        assert np.array_equal(tr[:,1], start[g[changed],1])
        assert np.all(tr[:,1]-tr[:,0] == p.switch_ticks) and np.array_equal(tr[:,2],previous_f[changed])
        assert np.all(switches[g][~changed] == -1) and outgoing == clocks[g[-1]]
    assert np.all(switches[d] == -1)
    return int(np.min(release+p.deadline_ticks-end[:,2]))


def ledger(p, timing, who, clocks, kind, incoming, horizon, split):
    start,end,transitions,_ = timing
    g = np.flatnonzero(who == 0)
    d = np.flatnonzero(who == 1)
    changed = g[transitions[g,0] >= 0]
    when = np.unique(np.r_[0,horizon,split,start.ravel(),end.ravel(),transitions[changed,0]])
    assert when[-1] == horizon
    delta = np.zeros((len(when),3))
    mode = np.zeros(len(when),np.int64)

    def pulse(a,b,node,value):
        np.add.at(delta[:,node],np.searchsorted(when,a),value)
        np.add.at(delta[:,node],np.searchsorted(when,b),-value)
    pulse(start[:,0],end[:,0],0,p.cpu_pre_W)
    pulse(start[:,2],end[:,2],0,p.cpu_post_W)
    pulse(start[g,1],end[g,1],1,p.watts[kind[g],clocks[g]])
    pulse(start[d,1],end[d,1],2,p.watts[kind[d],2])
    pulse(transitions[changed,0],transitions[changed,1],1,p.switch_W)
    np.add.at(delta[:,1],np.searchsorted(when,transitions[changed,1]),
              p.idle[clocks[changed]]-p.idle[transitions[changed,2]])
    key = 1+2*kind[g]+clocks[g]
    np.add.at(mode,np.searchsorted(when,start[g,1]),key)
    np.add.at(mode,np.searchsorted(when,end[g,1]),-key)
    q = np.broadcast_to(p.base(incoming),(len(when)-1,8)).copy()
    q[:,:3] += delta.cumsum(axis=0)[:-1]
    state = mode.cumsum()[:-1]
    assert np.all((state >= 0) & (state <= 2*p.k)) and np.min(q) >= -1e-8
    return when, q, state


class Physics:
    def __init__(self, p, payload):
        self.p = p
        self.net = thermal.from_payload(payload)
        self.beta = np.r_[0,p.beta.ravel()]
        self.dc, self.mode, self.vectors, self.inverse = [],[],[],[]
        for beta in self.beta:
            matrix = self.net.k.copy()
            matrix[1,1] -= beta
            values, u = eigh(matrix/np.outer(self.net.root,self.net.root))
            assert values.min() > 0
            self.dc.append(np.linalg.inv(matrix))
            self.mode.append(values)
            self.vectors.append(u/self.net.root[:,None])
            self.inverse.append(u.T*self.net.root)
        self.dc,self.mode,self.vectors,self.inverse = map(array,(self.dc,self.mode,self.vectors,self.inverse))
        self.e8 = expm(-self.net.k/self.net.c[:,None]*8)

    def walk(self, entries, initial, traces=False):
        p, net = self.p,self.net
        args = (self.dc,self.mode,self.vectors,self.inverse,self.beta,net.c,net.g,
                R.LIMIT,p.ambient,p.tick,traces)
        return R.continuous_walk(*entries,initial,*args)


def allocation_vectors(p, s, count):
    d,h = array(s.dla),array(s.high)
    assert np.all(d >= 0) and np.all(h >= 0) and np.all(d+h <= count)
    return np.c_[count-d-h,h,d].reshape(3*p.k)


def reconstruct(p, plan, case, job=None):
    rates = case["counts_per_task"]
    job = jobs(p,rates) if job is None else job
    incoming = case["history_record"]["clock"]
    horizon = round(case["horizon_s"]/p.tick)
    who, clocks = allocate(p,plan,rates,job)
    release,kind,_,windows = job
    for index,n in enumerate((rates[0],rates[-1])):
        rows = windows == index*8
        options = np.where(who[rows]==1,2,clocks[rows])
        actual = np.bincount(3*kind[rows]+options,minlength=3*p.k)
        assert np.array_equal(actual,allocation_vectors(p,plan[index],n))
    timing = R.forward(release,kind,who,clocks,p.pre,p.post,p.duration[:,:2],
                       np.ascontiguousarray(p.duration[:,2]),p.switch_ticks,incoming)
    slack = int(np.min(release+p.deadline_ticks-timing[1][:,2]))
    if slack < 0 or timing[1][:,2].max() > horizon:
        return None, slack
    assert verify(p,job,who,clocks,timing,incoming)==slack
    entries = ledger(p,timing,who,clocks,kind,incoming,horizon,horizon//2)
    digest = sha256(np.r_[release,kind,who,clocks,timing[0].ravel(),timing[1].ravel(),
                         timing[2].ravel(),incoming].astype("<i8").tobytes()).hexdigest()
    return (entries,digest,int(timing[3]),int(np.sum(timing[2][:,0]>=0))),slack


def evaluate(p, phy, plan, case, job=None, traces=False):
    data, slack = reconstruct(p,plan,case,job)
    result = {"slack_ms":slack*p.tick*1000, "status":"timing", "plan":genotype(plan)}
    if data is None:
        return result
    events, digest, clock_out, switches = data
    when,q,mode=events
    x = array(case["history_record"]["temperature_C"])-p.ambient
    e = np.sum(np.diff(when)*q.sum(axis=1))*p.tick+case["horizon_s"]*p.external
    middle = case["horizon_s"]/2
    bounds = [0, int(np.searchsorted(when,round(middle/p.tick))),len(when)-1]
    high, low, checkpoints, eps, heat = [],[],[],[],0.
    for i,j in zip(bounds,bounds[1:]):
        x, lo, hi, energy, residual, _, curve = phy.walk((when[i:j+1],q[i:j],mode[i:j]),x,traces)
        heat += energy
        high.append(hi.tolist())
        low.append(lo.tolist())
        checkpoints.append((x+p.ambient).tolist())
        eps.append(residual)
    hi,lo=array(high).max(axis=0),array(low).max(axis=0)
    status = R.classify(lo,hi)
    complete = heat+case["horizon_s"]*p.external
    result.update(status=status, reference_J=e.item(), full_J=complete, feedback_J=complete-e,
                  node_lower_C=lo.tolist(),node_upper_C=hi.tolist(),stage_lower_C=low,stage_upper_C=high,
                  checkpoint_C=checkpoints,margin_C=float(np.min(R.LIMIT-hi)),digest=digest,events=len(mode),
                  initial_clock=case["history_record"]["clock"],clock_out=clock_out,switches=switches,
                  max_step_balance_J=max(eps))
    return result


def average_prediction(p, phy, plan, case, components=None):
    _,_,heat,_ = components if components is not None else linear_components(p,phy.net)
    x = array(case["history_record"]["temperature_C"])-p.ambient
    hi = x.copy()
    step = case["horizon_s"]/2
    op = phy.e8 if step==8 else expm(-phy.net.k/phy.net.c[:,None]*step)
    for s,n in zip(plan,(case["counts_per_task"][0],case["counts_per_task"][-1])):
        v = allocation_vectors(p,s,n)
        duty = v.reshape(p.k,3)[:,:2]*p.duration[:,:2]*p.tick
        temp_p = p.base(0)+heat@v
        temp_p[1] += min(p.idle[1]-p.idle[0],(p.idle[1]-p.idle[0])*duty[:,1].sum())
        eq = phy.net.dc@temp_p
        x0 = x
        x = eq+op@(x-eq)
        temp_p[1] += np.sum(duty*p.beta)*max(0.,(x[1]+x0[1])/2)
        eq = phy.net.dc@temp_p
        x = eq+op@(x0-eq)
        hi=np.maximum(hi,x)
    return float(np.max(hi[NODES]+p.ambient))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("sources",type=Path,help="research directory at the frozen base")
    cli.add_argument("--archet",type=Path,help="equivalent verified source file for sparse checkouts")
    args=cli.parse_args()
    freeze(args.sources,args.archet)
    bind_runtime(args.sources.resolve())
    freeze_cases(args.sources)

