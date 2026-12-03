"""Freeze shared candidate menus from the registered, unchanged platform."""

import argparse
from collections import defaultdict
from hashlib import sha256
from importlib.util import module_from_spec, spec_from_file_location
from itertools import product
import json
from pathlib import Path
import sys
from time import perf_counter

import numpy as np

HERE = Path(__file__).resolve().parent
OUT = HERE / "results"
LEGACY = HERE.parent / "jetson_orin32_service_envelope"
sys.path.insert(0, str(LEGACY))
from envelope import CASES, CapacityModel, choices, write_json
from evidence import Action, Physical, csv_rows, save
from model import bind

legacy_spec = spec_from_file_location("service_envelope_continuous", LEGACY / "continuous.py")
legacy_module = module_from_spec(legacy_spec)
legacy_spec.loader.exec_module(legacy_module)
original_candidates = legacy_module.candidates

FROZEN = {
    "nominal": "80c079cb06851e342c53bb4f9de8271fcf4f3d7d",
    "service": "c2db1b9d7d0a55981d8596013e727f3e19e5d0fd",
    "migration": "c873f29f8d7de092a4e7b5f37969c15dc8dfb97a",
}
INPUTS = {
    "REGISTRATION.json": "7daa88b90347be69f1fc0793a8527783571c926d5e9b1952d18fe0375bf01ce1",
    "results/certified_histories.json": "c83cae389dafbec5c64bd89e02ab9b35a062d98dec6c39c000b6d51146ce54bf",
    "results/steady.csv": "e1d86e90cee7a0d1e3c89f7a766d9c1b4d129038e1acad49ebc204c756cb4f5e",
}
STANDARD = HERE / "REGISTRATION.json"
DIFFICULT = {("maxn", "load_reverse"), ("mode40", "load_reverse"), ("mode40", "mix_forward")}


def check_inputs():
    for name, digest in INPUTS.items():
        raw = (LEGACY / name).read_bytes().replace(b"\r\n", b"\n")
        assert sha256(raw).hexdigest() == digest, name


def load_history(key):
    rows = json.loads((LEGACY / "results/certified_histories.json").read_text(encoding="utf8"))
    row = next(r for r in rows if (r["mode"], r["rpa"]) == key)
    assert row["independent_period"] == row["independent_startup"] == "safe"
    return row | dict(action=Action(**row["action"]), pending=[tuple(x) for x in row["pending"]])


def registration():
    check_inputs()
    prior = json.loads((LEGACY / "REGISTRATION.json").read_text(encoding="utf8"))
    base = []
    for flow in prior["transitions"]:
        for rpa, entry in product(("0.75", "1"), ("idle", "warm")):
            mode = flow["mode"]
            name = flow["flow"]
            base.append(dict(id=f"{mode}_{rpa}_{name}_{entry}", mode=mode, rpa=rpa, entry=entry,
                flow=name, phases=flow["phases"], difficult=(mode, name) in DIFFICULT and rpa == "1" and entry == "warm"))
    assert len(base) == 48 and sum(row["difficult"] for row in base) == 3
    probes = [dict(id=f"{mode}_1_A40_B{b}_{entry}", mode=mode, rpa="1", entry=entry,
                   flow=f"A40_B{b}", phases=[[40, b, 16]])
              for mode, b, entry in product(("maxn", "mode40"), (72, 73, 74), ("idle", "warm"))]
    posterior = []
    source = csv_rows(LEGACY / "results/steady.csv")
    for mode in ("maxn", "mode40"):
        eligible = sorted(int(r["b"]) for r in source if r["mode"] == mode and r["rpa"] == "1"
                          and r["a"] == "40" and r["category99"] == "B" and r["category"] != "B")
        assert len(eligible) >= 3
        for b, entry in product((eligible[0], eligible[len(eligible)//2], eligible[-1]), ("idle", "warm")):
            posterior.append(dict(id=f"posterior_{mode}_1_A40_B{b}_{entry}", mode=mode, rpa="1", entry=entry,
                                  flow=f"A40_B{b}", phases=[[40, b, 16]]))
    data = dict(frozen=FROZEN, input_sha256=INPUTS, finite=base, probes=probes, posterior99=posterior)
    write_json(STANDARD, data)
    return data


def encode(action):
    return [action.gpu, action.dla, action.a, action.b]


def project(th, heat, initial, length):
    """Modal propagation at constant average power for ranking only."""
    flow = (heat / th.root) @ th.vector
    end = np.exp(length * th.rate) * initial + (np.expm1(length * th.rate) / th.rate) * flow
    return (end @ th.vector.T) / th.root + th.ambient


def analytics(grid, ids, phys, rates, frozen):
    """Use the original analytic interval sampler on the nominal service plane."""
    answers = set()
    for freq, (g, d) in phys.lookup.items():
        same = ids[np.all(grid.quota[ids, :2] == freq, axis=1)]
        if not len(same):
            continue
        points = grid.quota[same, 2:].astype(np.int64)
        durations, watts = phys.dt[g, d], phys.w[g, d]
        counts = np.asarray(rates)
        local = np.stack([(durations * (phys.lane == lane)).sum(axis=-1) for lane in range(4)], axis=-1)
        sums = (durations * watts).sum(-1)
        base = np.asarray(counts) @ local[:, 0, :]
        change = local[:, 1, :] - local[:, 0, :]
        plane = np.column_stack((base, change.T))
        energy = np.r_[counts @ sums[:, 0] + phys.el.base_w(*freq, phys.bypass).sum(), sums[:, 1] - sums[:, 0]]
        assert np.allclose(plane[:, 0] + points @ plane[:, 1:].T, grid.utilization[same], atol=1e-11, rtol=0)
        costs = energy[0] + points @ energy[1:]
        assert np.allclose(costs, grid.heat[same].sum(axis=1), atol=1e-10, rtol=0)
        coeff = plane[1:3]
        predicted = (coeff[:, 0] + points @ coeff[:, 1:].T).max(1)
        order = np.lexsort((points[:, 1], points[:, 0], costs, predicted))
        center = tuple(points[order[0]])
        a, b = rates
        span = np.arange(a + 1)
        slope = coeff[0, 2] - coeff[1, 2]
        line = ((coeff[1, 0] - coeff[0, 0] + span * (coeff[1, 1] - coeff[0, 1])) / slope
                if abs(slope) > 1e-12 else np.full(a + 1, center[1]))
        slots = min(4, len(points))
        picked = frozen["synthesize"](coeff * 1.3, np.empty((0, 3)), [center], line, energy, a, b, slots)
        allowed = set(map(tuple, points))
        usable = dict.fromkeys(v for v in (*picked, *map(tuple, points[order])) if v in allowed)
        answers.update(Action(*freq, int(x), int(y)) for x, y in list(usable)[:slots])
    return answers


def build_menu(key, rates, phys, capacity, frozen, warm):
    old, grid, ids, energy = original_candidates(capacity, rates, key)
    if not len(ids):
        return {name: [] for name in ("old", "analytic", "common", "wide")}, []
    selected, _, steady, margin, posterior = choices(grid, key[1], CASES[key])
    assert np.array_equal(selected, ids)
    actions = [Action(float(g), float(d), int(a), int(b)) for g, d, a, b in grid.quota[ids]]
    index = {a: i for i, a in enumerate(actions)}
    direct = analytics(grid, ids, phys, rates, frozen)
    heat = grid.heat[ids]
    th = phys.thermal
    warm_state = th.to_modes(np.array(warm["temperature"]))
    one = project(th, heat, warm_state, 1.)
    eight = project(th, heat, warm_state, 8.)
    cool = project(th, heat, th.initial, 8.)
    utilization = grid.utilization[ids].max(1)
    metrics = {
        "energy": energy, "warm_local_1s": one[:, :3].max(1), "warm_local_8s": eight[:, :3].max(1),
        "warm_ttp_8s": eight[:, 4], "steady_local": steady[:, :3].max(1), "steady_ttp": steady[:, 4],
        "capacity_balance": utilization, "gpu_local": eight[:, 1], "dla_local": eight[:, 2],
        "cool_local_8s": cool[:, :3].max(1), "steady_dual_risk": margin,
    }
    reasons = defaultdict(set)
    for action, roles in old.items():
        reasons[action].update("old_" + x for x in roles)
    for action in direct:
        reasons[action].add("analytic")
    global_lists, local_lists = [], []
    for name, values in metrics.items():
        order = np.lexsort((np.arange(len(ids)), energy, values))
        options = []
        for i in order:
            action = actions[i]
            if any(a.freq == action.freq and abs(a.a-action.a) <= max(1, rates[0]//12)
                   and abs(a.b-action.b) <= max(1, rates[1]//12) for a in options):
                continue
            options.append(action)
            reasons[action].add("global_" + name)
            if len(options) == 8:
                break
        global_lists.append(options)
        best_by_freq = {}
        for i in order:
            action = actions[i]
            if action.freq not in best_by_freq:
                reasons[action].add("frequency_" + name)
                best_by_freq[action.freq] = action
        local_lists.append(list(best_by_freq.values()))
    ordered = []
    for j in range(16):
        if j < 8:
            ordered.extend(opts[j] for opts in global_lists if len(opts) > j)
        ordered.extend(opts[j] for opts in local_lists if len(opts) > j)
    old_menu = list(old)
    analytic_menu = list(dict.fromkeys([*old_menu, *sorted(direct, key=lambda a: (energy[index[a]], a))]))
    distinct = list(dict.fromkeys(a for a in ordered if a not in analytic_menu))[:12]
    common = list(dict.fromkeys([*old_menu, *distinct, *(a for a in ordered if a in direct), *analytic_menu]))[:32]
    wide = list(dict.fromkeys([*common, *analytic_menu, *ordered]))[:96]
    assert set(analytic_menu) <= set(wide) and set(old_menu) <= set(common)
    menus = dict(old=old_menu, analytic=analytic_menu, common=common, wide=wide)
    rows = []
    for action in dict.fromkeys([*wide, *analytic_menu]):
        i = index[action]
        rows.append(dict(mode=key[0], rpa=key[1], a=rates[0], b=rates[1], admissible=len(ids),
            action=action.text, direct=int(action in direct), old=int(action in old), common=int(action in common),
            wide=int(action in wide), roles="|".join(sorted(reasons[action])), steady_safe99=int(posterior[i]),
            **{name: values[i] for name, values in metrics.items()},
            heat_w="/".join(f"{x:.12g}" for x in heat[i])))
    # Use full-precision average powers in predictions, never rounded CSV values.
    return {name: [dict(action=encode(a), heat=heat[index[a]].tolist()) for a in menu]
            for name, menu in menus.items()}, rows


def build():
    start = perf_counter()
    check_inputs()
    reg = json.loads(STANDARD.read_text(encoding="utf8"))
    assert reg["frozen"] == FROZEN and reg["input_sha256"] == INPUTS
    frozen, source = bind()
    data = {}
    rows = []
    for key in CASES:
        platform = Physical(CASES[key])
        model = CapacityModel(CASES[key])
        history = load_history(key)
        groups = sorted({tuple(phase[:2]) for r in (*reg["finite"], *reg["probes"])
                         if (r["mode"], r["rpa"]) == key for phase in r["phases"]})
        for rate in groups:
            menu, stats = build_menu(key, rate, platform, model, frozen, history)
            assert menu["common"], (key, rate)
            data["/".join(map(str, (*key, *rate)))] = menu
            rows.extend(stats)
    write_json(OUT / "catalog.json", data)
    save(OUT, "catalog_audit", rows, True)
    write_json(OUT / "construction.json", dict(catalog_seconds=perf_counter()-start,
               load_profiles=len(data), source_manifest=source))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("stage", choices=("register", "catalog"))
    if p.parse_args().stage == "register":
        data = registration()
        print({k: len(data[k]) for k in ("finite", "probes", "posterior99")})
    else:
        build()
