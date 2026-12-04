"""Paired 60 s finite comparison of three Chapter 3 architecture variants."""
import ast
from dataclasses import dataclass
import gzip
from hashlib import sha256
from itertools import product
import json
import subprocess
from time import perf_counter

import numpy as np

from five_family import REG
from thermal import HERE, read_json, write_csv, write_json
from xavier_frequency import gate as frequency_gate, optimize
from xavier_runtime import (CPU_POST, CPU_PRE, DEADLINE, DLA, E, GPU, GPU_ACTIVE,
    GPU_IDLE, LIMIT, Physics, RULE, TEMP, TICK, W, background, classify, counts,
    jobs, ledger, map_jobs, schedule, verify)

REPO = HERE.parents[1]
INITIAL_CLOCK = 0
FORMAL = REG["frozen"]["formal"]
FROZEN = {
    "research/m1b_transient_thermal_quota_20261126/generator.py": ("cuts", "gridpoints"),
    "research/m1e_thermal_quota_ablation/sampler.py": ("synthesize",),
    "research/m1_transient_thermal_quota_20261126/search.py": ("diverse",),
}
SOURCE_LINEAGE = ("research/ch3_direct_thermal_final/cold_cell.py",
                  "research/m6a_global_frequency_mapping/frequency.py")
LIGHT, HEAVY = counts(RULE["nominal_light_utilization"]), counts(RULE["nominal_heavy_utilization"])
N = RULE["horizon_s"]
FLOWS = {"heavy": (HEAVY,)*N, "light_heavy": (LIGHT,)*(N//2)+(HEAVY,)*(N//2)}


def binding():
    scope = {"np": np}
    manifest = {}
    for source in (*FROZEN, *SOURCE_LINEAGE):
        data = subprocess.check_output(["git", "show", f"{FORMAL}:{source}"], cwd=REPO)
        names = FROZEN.get(source, ())
        manifest[source] = {"sha256": sha256(data).hexdigest(), "executed_functions": names}
        functions = [node for node in ast.parse(data).body
                     if isinstance(node, ast.FunctionDef) and node.name in names]
        assert len(functions) == len(names)
        if functions:
            exec(compile(ast.Module(body=functions, type_ignores=[]), source, "exec"), scope)
    return scope, manifest


@dataclass(frozen=True)
class Action:
    key: tuple
    watts: np.ndarray
    score_j: float
    drain: float


def menus(count, sampler):
    output = []
    rates = np.asarray(count)
    q_grid = np.array(list(product(range(count[0] + 1), range(count[1] + 1))))
    cpu_pre = float(rates @ CPU_PRE / W)
    cpu_post = float(rates @ CPU_POST / W)
    for f in range(len(GPU_IDLE)):
        tg, td = GPU[:, f]/W, DLA/W
        plane = np.array([[rates@tg, -tg[0], -tg[1]], [0., *td]])
        use = plane[:,0] + q_grid @ plane[:,1:].T
        valid = (use <= RULE["soft_load_cap"]).all(axis=1)
        allowed = set(map(tuple, q_grid[valid]))
        if not allowed:
            continue
        bg = background(f)
        idle = bg.sum() + E["external_W"]
        cpu = cpu_pre*E["cpu_pre_increment_W"] + cpu_post*E["cpu_post_increment_W"]
        ref = np.r_[idle+cpu+rates@tg*GPU_ACTIVE[f], -tg*GPU_ACTIVE[f]+td*E["dla0_increment_W"]]
        score = ref[0] + q_grid @ ref[1:]
        order = sorted(np.flatnonzero(valid), key=lambda i:(max(use[i]), score[i], *q_grid[i]))
        center = tuple(q_grid[order[0]])
        xs = np.arange(count[0]+1)
        line = (plane[1,0]-plane[0,0]+(plane[1,1]-plane[0,1])*xs)/(plane[0,2]-plane[1,2])
        cap = RULE["quota_per_frequency"]
        proposals = sampler(plane * (1.3 / RULE["soft_load_cap"]), np.empty((0,3)),
                            [center], line, ref, *count, cap)
        keep = dict.fromkeys(q for q in proposals if q in allowed)
        # Include legal timing-plane neighbours if the boundary sampler returned
        # fewer unique candidates than the registered cap.
        for i in order:
            if len(keep) >= cap:
                break
            keep[tuple(q_grid[i])] = None
        for a, b in keep:
            load = plane[:,0] + plane[:,1:] @ [a,b]
            watts = bg.copy()
            watts[:3] += [cpu, load[0]*GPU_ACTIVE[f], load[1]*E["dla0_increment_W"]]
            output.append(Action((f, int(a), int(b)), watts, float(ref@[1,a,b]),
                                 float(max(max(load),cpu_pre,cpu_post))))
    if not output:
        raise ValueError("No analytically feasible actions.")
    return output


@dataclass(frozen=True)
class Prefix:
    recipe: tuple
    x: np.ndarray
    energy: float
    drain: float
    risk: float


def beam(physics, warm, windows, action_menu, selector, guided, stop):
    root_risk = float(np.max(TEMP + warm - LIMIT))
    prefixes = [Prefix(recipe=(), x=warm, energy=0., risk=root_risk, drain=0.)]
    counts_by_layer = []
    for i, z in enumerate(windows):
        if perf_counter() >= stop:
            return (), counts_by_layer
        candidates = []
        for p, item in product(prefixes, action_menu[z]):
            x = physics.forecast(item.watts, p.x)
            forecast = physics.forecast(item.watts, x)
            risk = (max(p.risk, float(max(TEMP+x-LIMIT)), float(max(TEMP+forecast-LIMIT)))
                    if guided else max(0., p.risk, item.drain))
            candidates.append(Prefix(recipe=p.recipe + (item.key,), x=x,
                energy=p.energy+item.score_j, drain=max(p.drain, item.drain), risk=risk))
        order = sorted((dict(id=j, config=p.recipe, energy=p.energy, drain=p.drain, risk=p.risk)
                        for j,p in enumerate(candidates)), key=lambda a:(round(a["energy"],11), a["config"]))
        chosen = selector(order, i == len(windows)-1)[:RULE["beam_width"]]
        prefixes = [candidates[x["id"]] for x in chosen]
        counts_by_layer.append(len(candidates))
    return tuple(x.recipe for x in prefixes), counts_by_layer


def certify(physics, warm, job, who, clocks, initial, keep=False):
    times = schedule(job,who,clocks,initial)
    slack, legal = verify(job,times,who,clocks,initial)
    if not legal:
        return {"status":"deadline", "slack_ms":slack*TICK*1000}, times, None, None
    events = ledger(job,times,who,clocks,initial)
    x, low, high, energy, balance, endpoint_w, curve = physics.walk(events, warm, keep)
    assert balance < 1e-7
    result = {
        "status":classify(low,high), "slack_ms":slack*TICK*1000,
        "energy_J":float(energy + job.horizon*TICK*E["external_W"]),
        "hot_lo_C":float(low[:5].max()), "hot_hi_C":float(high[:5].max()),
        "TTP_hi_C":float(high[6]), "balance_J":float(balance),
        "peak_endpoint_deposited_W":float(endpoint_w), "switches":int(np.sum(times[2][:,0]>=0)),
        "max_interval_envelope_gap_C":float(max(high-low)), "requests":len(who),
    }
    return result, times, events, curve


def promote(physics, warm, job, who, base_clock, timing, events, curve, initial, guided):
    gpu_ids = np.flatnonzero(who == 0)
    theta = np.interp(np.arange(job.horizon+1), events[0], curve[:,1])
    integral = np.r_[0., np.cumsum((theta[1:]+theta[:-1]) * (TICK/2.))]
    ready = timing[1][gpu_ids, 0]
    # Terminal replay checks exact CPU-post queues; the DP keeps a fixed
    # predeclared reserve for this cross-device stage.
    latest = job.release[gpu_ids]+DEADLINE-CPU_POST[job.kind[gpu_ids]]-20
    coeff = physics.beta[1:] if guided else np.zeros(len(GPU_IDLE))
    route, proxy = optimize(ready,latest,GPU[job.kind[gpu_ids]],integral,coeff,job.horizon,initial)
    if not np.isfinite(proxy):
        return None, None, None
    clocks = base_clock.copy()
    clocks[gpu_ids] = route
    result = certify(physics,warm,job,who,clocks,initial)[0]
    return result, int(sum(clocks[gpu_ids] != base_clock[gpu_ids])), clocks


def clock_runs(route):
    if not len(route):
        return []
    cuts = np.r_[0, np.flatnonzero(np.diff(route) != 0)+1, len(route)]
    return [[int(route[i]), int(j-i)] for i,j in zip(cuts[:-1],cuts[1:])]


def archive(name, value):
    raw = json.dumps(value, ensure_ascii=False, separators=(",", ":"),
                     allow_nan=False).encode("utf-8") + b"\n"
    (HERE / name).write_bytes(gzip.compress(raw, mtime=0))


def history(physics, action_menu):
    j = jobs((LIGHT,))
    # Fixed high-GPU point selected by balanced service, independent of model/arm.
    seed = min((a for a in action_menu[LIGHT] if a.key[0] == len(GPU_IDLE)-1),
               key=lambda a:(a.drain,a.score_j,a.key))
    recipe = (seed.key,)
    who, clock = map_jobs(j, (LIGHT,), recipe)
    initial = seed.key[0]
    t = schedule(j,who,clock,initial)
    slack, ok = verify(j,t,who,clock,initial)
    assert ok and t[3] == initial
    events = ledger(j,t,who,clock,initial)
    warm, limit = physics.period(events, RULE["history_s"])
    proof = physics.walk(events, limit)
    assert classify(proof[1],proof[2]) == "safe"
    reset = physics.dc[0] @ background(initial)
    assert np.all(warm >= reset-1e-8)
    return warm, reset, initial, {"recipe":seed.key, "repeat_s":RULE["history_s"],
          "temperature_C":(warm+TEMP).tolist(), "reset_temperature_C":(reset+TEMP).tolist(),
          "periodic_envelope_C":proof[2].tolist(), "periodic_balance_J":float(proof[4]),
          "worst_deadline_slack_ms":slack*TICK*1000}


def verify_physical(physics, common_history, action_menu):
    warm, reset, initial, proof = common_history
    j = jobs((LIGHT,))
    recipe = (tuple(proof["recipe"]),)
    who, clocks = map_jobs(j,(LIGHT,),recipe)
    times = schedule(j,who,clocks,initial)
    out, _, events, curve = certify(physics,warm,j,who,clocks,initial,True)
    steps = np.unique(np.linspace(0,len(events[1])-1,24,dtype=int))
    err = max(np.max(abs(physics.independent(events[2][i],curve[i],events[1][i],
                                            events[0][i+1]-events[0][i])-curve[i+1]))
              for i in steps)
    assert err < 1e-8 and out["status"] == "safe"
    dense_peak_error = 0.
    for i in steps:
        if events[0][i+1]-events[0][i] < 2:
            continue
        key = int(events[2][i])
        for u in (.13,.37,.61,.87):
            sample = physics.independent(key,curve[i],events[1][i],
                u*(events[0][i+1]-events[0][i]))+TEMP
            dense_peak_error = max(dense_peak_error,float(np.max(sample[:5]-out["hot_hi_C"])),
                                  float(sample[6]-out["TTP_hi_C"]))
    assert dense_peak_error <= 1e-8
    # Mixed-sign thermal modal coefficients can hide an interior maximum.
    # Exercise the limiting branch on a unit time interval of a stable network.
    x0 = physics.net.dc @ np.array([0.,12.,0.,0.,0.,0.,0.,0.])
    q = np.array([[4.,0.,6.,0.,0.,0.,0.,0.]])
    evt = (np.array([0,W]),q,np.zeros(1,np.int64))
    hi = physics.walk(evt,x0)[2]
    true_curve = TEMP + physics.net.trajectory(x0,q[0],np.linspace(0,1,1025))
    assert np.max(true_curve - hi) < 1e-8
    # Same timeline in both states: index and resource legality stay unchanged.
    assert verify(j,times,who,clocks,initial)[1]
    return proof | {"augmented_expm_max_C":float(err), "point_above_bound_max_C":dense_peak_error,
                    "peak_interval_dense_cells":1024, "model_deadlines_and_mapping":True}


def trial(physics, initial_data, windows, action_menu, selectors, arm):
    start = perf_counter()
    stop = start+RULE["budget_s"]
    warm, reset, initial, _ = initial_data
    j = jobs(windows)
    seed = tuple(min(action_menu[z],key=lambda a:(a.score_j,a.drain,a.key)).key for z in windows)
    seen, track, dp = {}, [], []
    winner = None
    first = None

    def observe(cert, when, recipe, clocks, stage):
        nonlocal winner, first
        if cert["status"] != "safe" or when > RULE["budget_s"]:
            return
        track.append((when,cert["energy_J"]))
        if first is None:
            first = when
        if winner is None or cert["energy_J"] < winner[0]["energy_J"]-1e-9:
            winner = (cert,recipe,clocks,stage)

    def assess(recipe, stage):
        if recipe in seen or perf_counter() >= stop:
            return
        who, clock = map_jobs(j,windows,recipe)
        cert, t, ev, cv = certify(physics,warm,j,who,clock,initial,True)
        now = perf_counter()-start
        observe(cert,now,recipe,clock,stage)
        if cv is not None:
            mapping_sig = tuple(x[1:] for x in recipe)
            seen[recipe] = (mapping_sig,cert,who,clock,t,ev,cv)
        else:
            seen[recipe] = None

    assess(seed,"seed")
    terminal, layers = beam(physics,warm,windows,action_menu,selectors["diverse"],
                            arm != "Load-risk",stop)
    for recipe in terminal:
        assess(recipe,"search")

    # Select low energy safe, low energy regardless of heat, then coolest.
    # Deterministic mappings are shared between Full and Ref-DP.
    reachable = [(recipe, bundle) for recipe,bundle in seen.items() if bundle is not None]
    by_energy = sorted(reachable, key=lambda t:(t[1][1]["energy_J"], t[0]))
    safe = [x for x in by_energy if x[1][1]["status"] == "safe"]
    cold = sorted(reachable, key=lambda t:(t[1][1]["hot_hi_C"], t[0]))
    picked = set()
    for recipe,(sig,base,who,clock,t,ev,cv) in safe[:1]+by_energy[:1]+cold[:1]+by_energy:
        if sig in picked:
            continue
        if perf_counter() > stop or len(picked)>=RULE["dp_mappings"]:
            break
        picked.add(sig)
        cert, changes, new_clock = promote(physics,warm,j,who,clock,t,ev,cv,initial,arm!="Ref-DP")
        dp.append({"mapping":sig, "base":base, "candidate":cert, "changed_clocks":changes,
                   "counted":bool(perf_counter()<=stop)})
        if cert is not None:
            observe(cert,perf_counter()-start,recipe,new_clock,"DP")

    if winner is None:
        comparable = next(iter(by_energy), None)
        if comparable:
            recipe,bundle = comparable
            winner = (bundle[1],recipe,bundle[3],"diagnostic_no_safe")
    spent = perf_counter()-start
    out = {"safe": first is not None, "first_safe_s":first, "time_s":spent,
           "budget_s":RULE["budget_s"], "window_candidates":layers, "dp_attempts":len(dp),
           "seed_status":seen[seed][1]["status"] if seen.get(seed) else "deadline_or_budget",
           "budget_incumbent_J": {str(sec): min((ej for t,ej in track if t<=sec), default=None)
                                 for sec in RULE["budget_slices_s"]}}
    if winner is None:
        return out, dp, None
    best,recipe,clock,stage = winner
    who,_ = map_jobs(j,windows,recipe)
    cold = certify(physics,reset,j,who,clock,initial)[0]
    reassessed, _, events, curve = certify(physics,warm,j,who,clock,initial,True)
    assert best == reassessed
    points = np.searchsorted(events[0], np.arange(0,j.horizon+1,W//20))
    witness = {"recipe":recipe,"GPU_clock_runs":clock_runs(clock[who==0]),"initial_clock_index":initial,
                "trace_samples":[[round(int(events[0][i])*TICK,4), *np.round(curve[i]+TEMP,7)]
                                 for i in np.unique(points)]}
    key = sha256(json.dumps((recipe,witness["GPU_clock_runs"],initial)).encode()).hexdigest()
    return out | {"selected":best,"reset":cold,"stage":stage,"witness":key}, dp, (key,witness)


def main(preflight_only=False):
    scope, sources = binding()
    action_menu = {count:menus(count,scope["synthesize"]) for count in (LIGHT,HEAVY)}
    instances = {name:Physics(payload) for name,payload in read_json("five_family_models.json")["main"].items()}
    dpgate = frequency_gate()
    histories = {name:history(physics,action_menu) for name,physics in instances.items()}
    inputs = [name for name in ("XAVIER_STUDY.json","five_family_models.json","xavier_runtime.py",
                               "xavier_frequency.py","xavier_campaign.py")]
    write_json("xavier_preflight.json", {
        "gate":"pass","frozen":REG["frozen"], "sources":sources,
        "registration_and_code_sha256":{x:sha256((HERE/x).read_bytes()).hexdigest() for x in inputs},
        "per_model":{name:verify_physical(physics,histories[name],action_menu) for name,physics in instances.items()},
        "dp_exhaustive":dpgate, "counts_light":LIGHT, "counts_heavy":HEAVY,
        "menus":{str(n): [{"action":a.key,"resource_load_s":a.drain,"reference_J":a.score_j}
                         for a in action_menu[n]] for n in (LIGHT,HEAVY)},
        "registered_runs":len(instances)*len(FLOWS)*len(RULE["methods"])*RULE["repeats"],
    })
    if preflight_only:
        return
    runs, dp, witnesses = [], [], {}
    for rep, (name,physics), (flow,windows) in product(range(RULE["repeats"]), instances.items(), FLOWS.items()):
        for k in range(len(RULE["methods"])):
            arm = RULE["methods"][(rep+k)%len(RULE["methods"])]
            out, dp_taken, witness = trial(physics,histories[name],windows,action_menu,scope,arm)
            meta = dict(model=name, flow=flow, repeat=rep+1, arm=arm)
            print(name,flow,rep+1,arm,out["safe"],round(out["time_s"],3),flush=True)
            runs.append(meta|out)
            if witness:
                key,data = witness
                witnesses[f"{name}/{flow}/{key}"] = data
            dp.extend(meta | row for row in dp_taken)
            write_json("xavier_trials.json", runs)
            archive("xavier_dp_pairs.json.gz", dp)
    archive("xavier_schedule_witnesses.json.gz", witnesses)
    write_csv("xavier_trials_summary.csv",
        ("model","flow","repeat","arm","safe","time_s","first_safe_s","energy_J",
         "hot_lo_C","hot_hi_C","TTP_hi_C","slack_ms","reset_status","reset_hot_hi_C","stage"),
        ([r[k] for k in ("model","flow","repeat","arm","safe","time_s","first_safe_s")]
         + [r.get("selected",{}).get(k) for k in ("energy_J","hot_lo_C","hot_hi_C","TTP_hi_C","slack_ms")]
         + [r.get("reset",{}).get(k) for k in ("status","hot_hi_C")]+[r.get("stage")] for r in runs))
    assert len(runs) == RULE["max_formal_runs"]


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--preflight", action="store_true")
    main(parser.parse_args().preflight)
