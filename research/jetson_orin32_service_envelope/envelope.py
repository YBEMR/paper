"""Enumerate the service envelope from the frozen stage and conductance tables."""

import argparse
from dataclasses import dataclass
from hashlib import sha256
from itertools import product
import json
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
OUT = HERE / "results"
ANCHOR = "80c079cb06851e342c53bb4f9de8271fcf4f3d7d"
FROZEN = HERE.parent / "jetson_orin32_model_simplification"
SOURCES = {
    "NOMINAL.json": "903b3c3361ad3328e30d6da97f373bcdc6de956a69662df09edc3b6731e7e126",
    "results/resolved_models.json": "986acbe56d0e06d6544497bfaea3bc6d6e22880d00248043354f59571bf1689d",
}
A_RATES = (20, 40, 60, 80)
B_RATES = range(20, 111)
MODES = ("maxn", "mode40")
RESISTANCES = ("0.75", "1")
FRACTIONS = (0, .35, .65, .85, .95, 1)
EPS = 1e-9


def frozen_input():
    values = []
    for path, digest in SOURCES.items():
        raw = (FROZEN / path).read_bytes()
        assert sha256(raw.replace(b"\r\n", b"\n")).hexdigest() == digest, path
        values.append(json.loads(raw))
    nominal, resolved = values
    assert nominal["fallback"] == "0" and nominal["temp_feedback"] == 0
    assert nominal["window_s"] == 1 and nominal["deadline_s"] == [.3, .3]
    cases = {(mode, r): resolved[f"nominal_{mode}_{r}"] for mode, r in product(MODES, RESISTANCES)}
    for (mode, r), case in cases.items():
        assert case["inputs"]["rpa"] == r and case["inputs"]["ambient_c"] == "50"
        assert case["opp_mhz"] == nominal["opp_mhz"][mode]
        assert case["activity_feedback"] == 0 and case["cadence"] == 1
    return nominal, cases


NOMINAL, CASES = frozen_input()
LIMIT = NOMINAL["limits"]
THERMAL_LIMITS = np.array([LIMIT["hotspot_C"]] * 3 + [np.inf, LIMIT["ttp_C"], np.inf])


def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf8", newline="\n")


@dataclass
class Grid:
    quota: np.ndarray  # GPU MHz, DLA MHz, A to DLA, B to DLA
    utilization: np.ndarray
    heat: np.ndarray
    peak: np.ndarray

    @property
    def capacity(self):
        return self.utilization.max(axis=1) <= 1 + EPS

    @property
    def allowed(self):
        return self.capacity & (self.peak <= LIMIT["power_W"] + EPS)


class CapacityModel:
    def __init__(self, case):
        self.case = case
        self.coefficients = []
        for action in case["actions"]:
            dt = np.asarray(action["stage_second"]).reshape(4, 4)
            lane = np.asarray(action["lane"]).reshape(4, 4)
            watts = np.asarray(action["increment_w"]).reshape(4, 4)
            usage = np.column_stack([(dt * (lane == k)).sum(1) for k in range(4)])
            assert np.count_nonzero(dt, axis=1).tolist() == [3] * 4
            work = dt * watts
            energy = np.column_stack([
                (work * ((lane == 0) | (lane == 3))).sum(1),
                (work * (lane == 1)).sum(1), (work * (lane == 2)).sum(1), np.zeros((4, 3)),
            ])
            activity = np.column_stack([(watts * (lane == k)).max(1) for k in (1, 2)])
            base = np.array(action["base_w_by_node"])
            freq = action["gpu_mhz"], action["dla_mhz"]
            self.coefficients.append((freq, usage, energy, activity, base, 2 * watts[:, 0].max()))

    def grid(self, a_rate, b_rate):
        a, b = np.indices((a_rate + 1, b_rate + 1)).reshape(2, -1)
        counts = np.column_stack([a_rate - a, a, b_rate - b, b])
        present = counts > 0
        quotas, occupancy, heat, peak = [], [], [], []
        for (gpu, dla), usage, energy, activity, base, cpu in self.coefficients:
            quotas.append(np.column_stack([np.full(a.size, gpu), np.full(a.size, dla), a, b]))
            occupancy.append(counts @ usage)
            heat.append(counts @ energy + base)
            peak.append(base.sum() + cpu + (present[:, :, None] * activity).max(axis=1).sum(axis=1))
        return Grid(*(np.concatenate(x) for x in (quotas, occupancy, heat, peak)))

    def b_count_ceiling(self):
        gpu = min(coeff[1][2, 1] for coeff in self.coefficients)
        dla = min(coeff[1][3, 2] for coeff in self.coefficients)
        return int((1 + EPS) / gpu) + int((1 + EPS) / dla)


def register():
    capacity = []
    registered = []
    for mode in MODES:
        model = CapacityModel(CASES[mode, RESISTANCES[0]])
        for a_rate in A_RATES:
            upper = model.b_count_ceiling()
            cap_max = max(b for b in range(20, upper + 1) if model.grid(a_rate, b).capacity.any())
            limit = next(b for b in range(cap_max, 19, -1) if model.grid(a_rate, b).allowed.any())
            levels = [int(np.floor(20 + (limit - 20) * f + .5)) for f in FRACTIONS]
            capacity.append(dict(mode=mode, a=a_rate, max_capacity_b=cap_max, max_nonthermal_b=limit,
                                 task_time_upper_bound_b=upper, level_b=levels))
            for fraction, b in zip(FRACTIONS, levels):
                registered.append(dict(mode=mode, a=a_rate, b=b, reason=f"capacity_fraction_{fraction:g}"))
            registered.append(dict(mode=mode, a=a_rate, b=limit + 1, reason="above_capacity_envelope"))
            if a_rate == 40:
                for b in (20, 40, 60):
                    registered.append(dict(mode=mode, a=a_rate, b=b, reason="inherited_control"))
                for b in (72, 73, 74):
                    registered.append(dict(mode=mode, a=a_rate, b=b, reason="requested_probe"))
    flows = []
    for mode in MODES:
        heavy = next(x["level_b"][3] for x in capacity if x["mode"] == mode and x["a"] == 40)
        mix = next(x["level_b"][3] for x in capacity if x["mode"] == mode and x["a"] == 20)
        assert mix - 40 >= 20
        for label, low, high in (("load", (40, 20), (40, heavy)),
                                 ("mix", (20, mix), (60, mix - 40)),
                                 ("boundary", (40, 60), (40, 73))):
            flows.extend([dict(mode=mode, flow=label + "_forward", phases=[[*low, 8], [*high, 8]]),
                          dict(mode=mode, flow=label + "_reverse", phases=[[*high, 8], [*low, 8]])])
    output = dict(anchor=ANCHOR, inputs_sha256=SOURCES, service_capacity=capacity,
                  continuous_loads=registered, transitions=flows)
    write_json(HERE / "REGISTRATION.json", output)
    return output


def rank(energy, margin, ids):
    return ids[np.lexsort((ids, margin[ids], energy[ids]))]


def choices(grid, resistance, modes):
    ids = np.flatnonzero(grid.allowed)
    ambient = float(modes["inputs"]["ambient_c"])
    conductance = np.asarray(modes["thermal_conductance_w_per_k"])
    heat = grid.heat[ids]
    temp = np.linalg.solve(conductance, heat.T).T + ambient
    assert np.max(np.abs((temp - ambient) @ conductance - heat), initial=0.) < 1e-9
    energy = heat.sum(axis=1)
    assert np.max(np.abs(temp[:, 4] - (ambient + float(resistance) * energy)), initial=0.) < 1e-9
    margin = np.max(temp - THERMAL_LIMITS, axis=1)
    posterior = (temp[:, :3].max(axis=1) <= LIMIT["posterior_hotspot_C"] + EPS) & (temp[:, 4] <= LIMIT["ttp_C"] + EPS)
    return ids, energy, temp, margin, posterior


def describe(grid, ids, t, p, i, name):
    ix = ids[i]
    g, d, a, b = grid.quota[ix]
    return {name + key: val for key, val in dict(
        gpu=g, dla=d, a_dla=int(a), b_dla=int(b), avg_w=p[i], conservative_w=grid.peak[ix],
        hot_c=t[i, :3].max(), ttp_c=t[i, 4], gpu_c=t[i, 1], dla_c=t[i, 2],
        bottleneck=grid.utilization[ix].max(),
    ).items()}


def summarize(grid, selected, p, t, margin, posterior, total, capacity):
    safe = np.flatnonzero(margin <= EPS)
    hotspot_violation = t[:, :3].max(axis=1) > LIMIT["hotspot_C"] + EPS
    ttp_violation = t[:, 4] > LIMIT["ttp_C"] + EPS
    result = dict(total_quotas=total, capacity_quotas=capacity, admissible=len(selected),
                  safe_quotas=len(safe), safe99_quotas=int(posterior.sum()),
                  hotspot_only=int((hotspot_violation & ~ttp_violation).sum()),
                  ttp_only=int((ttp_violation & ~hotspot_violation).sum()),
                  both_thermal_limits=int((hotspot_violation & ttp_violation).sum()))
    if not len(selected):
        return result | dict(category="D", category99="D", infeasible="power" if capacity else "capacity")
    all_ids = np.arange(len(selected))
    ties = np.flatnonzero(p <= p.min() + EPS)
    best = ties[np.argmin(margin[ties])]
    coolest = int(np.lexsort((all_ids, p, margin))[0])
    result.update(category="A" if margin[best] <= EPS else "B" if len(safe) else "C",
                  category99="A" if posterior[ties].any() else "B" if posterior.any() else "C",
                  safety_fraction=len(safe) / len(selected), tied_energy_count=len(ties),
                  tied_safe_count=int((margin[ties] <= EPS).sum()))
    result.update(describe(grid, selected, t, p, best, "energy_"))
    result.update(describe(grid, selected, t, p, coolest, "margin_"))
    if len(safe):
        ix = rank(p, margin, safe)[0]
        result.update(describe(grid, selected, t, p, ix, "safe_"), safe_cost_w=p[ix] - p[best])
    return result


def screen():
    from evidence import csv_rows, save, validate_legacy

    registration = json.loads((HERE / "REGISTRATION.json").read_text(encoding="utf8"))
    assert registration["anchor"] == ANCHOR and registration["inputs_sha256"] == SOURCES
    results, opp, example = [], [], []
    for mode in MODES:
        model = CapacityModel(CASES[mode, RESISTANCES[0]])
        for a, b in product(A_RATES, B_RATES):
            grid = model.grid(a, b)
            cap = grid.capacity
            for r in RESISTANCES:
                ids, p, t, margin, post = choices(grid, r, CASES[mode, r])
                key = dict(mode=mode, rpa=r, a=a, b=b)
                results.append(key | summarize(grid, ids, p, t, margin, post, len(cap), int(cap.sum())))
                for freq, *_ in model.coefficients:
                    subset = (grid.quota[:, 0] == freq[0]) & (grid.quota[:, 1] == freq[1])
                    keep = subset[ids]
                    opp.append(key | dict(gpu=freq[0], dla=freq[1], capacity_quotas=int((cap & subset).sum()),
                        admissible=int(keep.sum()), safe_quotas=int((keep & (margin <= EPS)).sum()),
                        safe99_quotas=int((keep & post).sum())))
                if a == 40 and b in (72, 73, 74):
                    for i in range(len(ids)):
                        example.append(key | describe(grid, ids, t, p, i, "") |
                            dict(safe97=int(margin[i] <= EPS), safe99=int(post[i])))
        print(mode, "integer screen complete", flush=True)
    assert len(results) == 1456
    save(OUT, "steady", results)
    save(OUT, "steady_by_opp", opp, True)
    save(OUT, "adjacent_quota_ledger", example, True)
    validate_legacy(csv_rows(OUT / "steady.csv"), FROZEN, OUT)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("stage", choices=("register", "screen"))
    if parser.parse_args().stage == "register":
        for item in register()["service_capacity"]:
            print(item)
    else:
        screen()
