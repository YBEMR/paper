"""Native and counterfactual equilibrium diagnostics on fixed quota and clock domains."""

import argparse
import csv
from dataclasses import dataclass
import gzip
from io import StringIO
from itertools import product
import json
from pathlib import Path
import sys

import numpy as np

ROOT = Path(__file__).resolve().parent
CFG = json.loads((ROOT / "protocol.json").read_text(encoding="utf-8"))
LEGACY = ROOT / "legacy"
OLD = json.loads((LEGACY / "config" / "p1_frozen.json").read_text(encoding="utf-8"))
sys.path.insert(0, str(ROOT.with_name("jetson_orin_thermal_validation")))
from thermal import mvp, network

LIMIT = CFG["limit_c"]
TOL = 1e-8


def save(out, name, rows, packed=False):
    all_keys = list(dict.fromkeys(k for row in rows for k in row))
    stream = StringIO(newline="")
    writer = csv.DictWriter(stream, fieldnames=all_keys, lineterminator="\n")
    writer.writeheader()
    for row in rows:
        writer.writerow({k: format(v, ".11g") if isinstance(v, (float, np.floating)) else v
                         for k, v in row.items()})
    data = stream.getvalue().encode("utf-8")
    (out / (name + (".csv.gz" if packed else ".csv"))).write_bytes(
        gzip.compress(data, mtime=0) if packed else data)


def number(value):
    from fractions import Fraction
    return float(Fraction(value))


@dataclass
class Profiles:
    seconds: np.ndarray
    increment: np.ndarray
    idle: np.ndarray
    beta: np.ndarray
    idle_beta: np.ndarray


def p1_profile(device, stages):
    filename = "gpu_profiles.csv" if device == "gpu" else "cpu_npu_profiles.csv"
    data = {}
    with (LEGACY / "config" / filename).open(encoding="utf-8", newline="") as file:
        for row in csv.DictReader(file):
            if row["stage"] not in stages:
                continue
            record = [number(row[name]) for name in ("ticks", "busy_W", "idle_W", "busy_slope", "idle_slope")]
            data[int(row["k"]), row["stage"]] = record
    seconds, busy, idle, beta, idle_beta = np.array(
        [[data[k, stage] for stage in stages] for k in range(len(data)//len(stages))]
    ).transpose((2, 0, 1))
    return Profiles(seconds/10000, busy-idle, idle[:, 0], beta, idle_beta[:, 0])


def orin_profile(device, grid):
    table = np.array([mvp.bounds(device, float(frequency)) for frequency in grid])
    idle = table[:, 0] * mvp.NOMINAL["idle_fraction"]
    activity = np.broadcast_to((table[:, 1] - idle)[:, None], (len(grid), 2))
    seconds = np.array([mvp.latency(device, frequency, mvp.NOMINAL) + mvp.NOMINAL["handoff_ms"]
                        for frequency in grid]) / 1000
    return Profiles(seconds, activity, idle, np.zeros_like(activity), np.zeros_like(idle))


@dataclass
class Platform:
    name: str
    gpu_frequency: np.ndarray
    npu_frequency: np.ndarray
    cpu_frequency: np.ndarray
    accel: tuple
    r: np.ndarray
    local: np.ndarray
    feedback_reference: float
    target_ratio: float = 0

    def uniform_heat(self):
        return self.local @ np.full(3, 1/3)

    def projected(self, response=None):
        return self.local.T @ (self.r if response is None else response) @ self.local

    def shape_ratio(self, response=None):
        projection = self.projected(response)
        diagonal = np.trace(projection) / 3
        common = (projection.sum() - np.trace(projection)) / 6
        return common / (diagonal - common)

    def response(self, shape):
        if shape in ("r_low", "r_high"):
            return self.r * CFG["whole_r_multiplier"][shape == "r_high"]
        if shape != "shape":
            return self.r
        project = self.projected()
        common = (project.sum() - np.trace(project))/6
        contrast = np.trace(project)/3 - common
        r = self.r.copy()
        if self.target_ratio >= self.shape_ratio():
            r += self.target_ratio * contrast - common
        else:
            index = np.flatnonzero(self.local.sum(axis=1))
            # This branch has one node per compute domain.
            assert len(index) == 3
            r[index, index] += common / self.target_ratio - contrast
        local = self.uniform_heat()
        hotspot = self.local.T @ self.r @ local
        r *= max(hotspot) / max(self.local.T @ r @ local)
        assert np.isclose(self.shape_ratio(r), self.target_ratio)
        assert np.isclose(max(self.local.T @ r @ local), max(hotspot))
        assert np.all(r > 0)
        return r


def platforms():
    old_g = np.array(OLD["G"])
    old_local = np.array([[.5, 0, 0], [.5, 0, 0], [0, 1, 0], [0, 0, 1]])
    p1 = Platform("old", np.array(OLD["gpu"]["freq_MHz"]), 1000*np.array(OLD["npu"]["f"]),
                  1000*np.array(OLD["cpu"]["f"]),
                  (p1_profile("gpu", ("A.main", "B.main")), p1_profile("npu", ("A.main", "B.main"))),
                  np.linalg.inv(old_g), old_local, OLD["reference_C"])
    net = network(CFG["orin"]["thermal_model"], CFG["orin"]["rpa_k_per_w"])
    new = Platform("orin", mvp.GPU, mvp.DLA, np.array([mvp.PLATFORM["cpu_mhz"]]),
                   (orin_profile("gpu", mvp.GPU), orin_profile("dla", mvp.DLA)), np.linalg.inv(net.g),
                   np.eye(6)[:, :3], mvp.REFERENCE)
    p1.target_ratio, new.target_ratio = new.shape_ratio(), p1.shape_ratio()
    return p1, new


def frequency_indices(plat):
    board = CFG[plat.name]
    if plat.name == "old":
        return tuple(board["activity_reference_opp_indexes"]), board["fixed_opp_indexes"]
    select = lambda a, candidates: int(np.flatnonzero(np.isclose(candidates, a))[0])
    convert = lambda pair: (0, select(pair[0], plat.gpu_frequency), select(pair[1], plat.npu_frequency))
    return convert(board["activity_reference_mhz"]), [convert(p) for p in board["fixed_mhz"]]


def activity_anchor(plat, ratio_multiplier=1):
    (_, g, n), _ = frequency_indices(plat)
    reference = np.array(CFG[plat.name]["loads"][0])
    target = "npu" if plat.name == "old" else "dla"
    n_count = np.array(CFG[plat.name][f"activity_reference_quota_to_{target}"])
    ref_counts = np.array([reference - n_count, n_count])
    profiles = plat.accel
    joules = np.array([pr.seconds[k] * pr.increment[k] for pr, k in zip(profiles, (g, n))])
    energies = (joules * ref_counts).sum(axis=1)
    overall = float(np.sqrt(np.prod(joules[0] / joules[1])))
    changes = np.array([np.sqrt(ratio_multiplier), 1/np.sqrt(ratio_multiplier)])
    scale = energies.sum() / (changes @ energies)
    factors = scale * changes
    assert np.isclose(factors @ energies, energies.sum())
    row = dict(platform=plat.name, gpu_mhz=plat.gpu_frequency[g], npu_mhz=plat.npu_frequency[n],
               gpu_a_j=joules[0,0], gpu_b_j=joules[0,1], npu_a_j=joules[1,0], npu_b_j=joules[1,1],
               ratio_a=joules[0,0]/joules[1,0], ratio_b=joules[0,1]/joules[1,1], ratio_geom=overall,
               ratio_multiplier=ratio_multiplier, gpu_scale=factors[0], npu_scale=factors[1],
               ref_energy_j=energies.sum(), ref_energy_scaled_j=factors@energies,
               native_shape_ratio=plat.shape_ratio(), donor_shape_ratio=plat.target_ratio,
               reference_rise_K=max(plat.local.T@plat.r@plat.uniform_heat()))
    return row, factors, ref_counts


@dataclass
class Grid:
    platform: Platform
    load: tuple
    opp: np.ndarray
    quota: np.ndarray
    counts: np.ndarray
    cpu_active: np.ndarray
    cpu_idle: np.ndarray
    cpu_beta: np.ndarray
    accelerator_seconds: np.ndarray
    external_w: float
    domain_count: int
    capacity_count: int

    @property
    def n(self):
        return len(self.quota)

    def metadata(self, i):
        cpu, gpu, npu = self.opp[i]
        plat = self.platform
        return dict(cpu_mhz=plat.cpu_frequency[cpu], gpu_mhz=plat.gpu_frequency[gpu],
                    npu_mhz=plat.npu_frequency[npu], a_to_npu=self.quota[i,0], b_to_npu=self.quota[i,1],
                    gpu_busy_s=self.accelerator_seconds[i,0], npu_busy_s=self.accelerator_seconds[i,1])


def build_grid(plat, load):
    load = np.asarray(load)
    axes = [np.arange(len(x)) for x in (plat.cpu_frequency, plat.gpu_frequency, plat.npu_frequency)]
    axes += [np.arange(k + 1) for k in load]
    exhaustive = np.stack(np.meshgrid(*axes, indexing="ij"), axis=-1).reshape(-1, 5)
    opp, quota = exhaustive[:, :3], exhaustive[:, 3:]
    counts = np.stack((load - quota, quota), axis=1)
    seconds = np.column_stack([(pr.seconds[opp[:, i+1]] * counts[:, i]).sum(axis=1)
                               for i, pr in enumerate(plat.accel)])
    ok = (seconds <= 1 + TOL).all(axis=1)
    if plat.name == "old":
        profile = p1_profile("cpu", ("A.pre", "A.post", "B.pre", "B.post"))
        phases = np.repeat(load, 2)
        cpu_t = profile.seconds @ phases
        ok &= cpu_t[opp[:, 0]] <= 2 + TOL
        betas = profile.idle_beta[opp[:, 0]]
        cpu_active = ((profile.seconds * profile.increment) @ phases)[opp[:, 0]]
        cpu_idle = 2 * profile.idle[opp[:, 0]]
        power_ok = ok
    else:
        occup = [(load @ mvp.NOMINAL[key])/1000 for key in ("pre_ms", "post_ms")]
        ok &= max(occup) <= 1 + TOL
        cpu_active = np.full(len(opp), mvp.POWER["cpu_high_w"] * np.mean(occup))
        cpu_idle = betas = np.zeros(len(opp))
        peaks = np.column_stack([pr.idle[opp[:, i+1]] + pr.increment[opp[:, i+1]].max(axis=1)
                                 for i, pr in enumerate(plat.accel)])
        peak = mvp.POWER["background_w"] + mvp.POWER["cpu_high_w"] + (peaks*(seconds > 0)).sum(axis=1)
        power_ok = ok & (peak + mvp.PLATFORM["budget_reserve_w"] <= mvp.PLATFORM["budget_w"] + TOL)
    return Grid(plat, tuple(load), opp[power_ok], quota[power_ok], counts[power_ok], cpu_active[power_ok],
                cpu_idle[power_ok], betas[power_ok], seconds[power_ok],
                OLD["external_W"] if plat.name == "old" else 0., len(opp), int(ok.sum()))


def electric(grid, treatment, factors, anchor_counts):
    p = grid.platform
    act = [grid.cpu_active]
    idle = [grid.cpu_idle]
    beta = [grid.cpu_beta]
    peak_parts = []
    for d, pr in enumerate(p.accel):
        level = grid.opp[:, d+1]
        busy = grid.accelerator_seconds[:, d]
        available = busy > 0
        stage_seconds = pr.seconds[level] * grid.counts[:, d]
        increment = pr.increment.copy()
        if treatment == "uniform_task":
            weights = pr.seconds * anchor_counts[d]
            uniform = (increment * weights).sum(axis=1) / weights.sum(axis=1)
            increment = np.broadcast_to(uniform[:, None], increment.shape)
            assert np.allclose((increment*weights).sum(axis=1), (pr.increment*weights).sum(axis=1))
        if treatment == "relative":
            increment *= factors[d]
        act.append((stage_seconds*increment[level]).sum(axis=1))
        if treatment in ("idle_low", "idle_gate"):
            low = treatment == "idle_low"
            base = busy*pr.idle[level] + (1-busy)*pr.idle[0]*low
            base_slope = busy*pr.idle_beta[level] + (1-busy)*pr.idle_beta[0]*low
        else:
            on = available if p.name == "orin" else np.ones_like(available)
            base = on*pr.idle[level]
            base_slope = on*pr.idle_beta[level]
        idle.append(base)
        beta.append(base_slope + (stage_seconds*(pr.beta[level] - pr.idle_beta[level,None])).sum(axis=1))
        peak_parts.append(np.where(available, pr.idle[level]+increment[level].max(axis=1),
                                   pr.idle[0] if treatment == "idle_low" else 0))
    idle, act, beta = [np.column_stack(v) for v in (idle, act, beta)]
    peak_guard = np.ones(grid.n, dtype=bool)
    if p.name == "orin":
        high = mvp.POWER["background_w"] + mvp.POWER["cpu_high_w"] + np.sum(peak_parts,axis=0)
        if treatment == "feedback_uniform" and CFG["steady_power_feedback_guard"]:
            high *= 1+CFG["uniform_power_temp_per_k"]*(LIMIT-p.feedback_reference)
        peak_guard = high+mvp.PLATFORM["budget_reserve_w"] <= mvp.PLATFORM["budget_w"]+TOL
    return idle, act, beta, peak_guard


def project_electric(grid, treatment, factors, anchor_counts, feedback):
    p = grid.platform
    idle, act, beta, guard = electric(grid, treatment, factors, anchor_counts)
    if p.name == "old":
        sources = act @ p.local.T
        if treatment == "sources":
            frac = CFG["old"]["source_local_in_hybrid"]
            sources = frac*sources + (1-frac)*act.sum(axis=1, keepdims=True)*p.uniform_heat()
        base = idle @ p.local.T + sources
        beta = beta @ np.array([[1,1,0,0],[0,0,1,0],[0,0,0,1]])
    else:
        net = network(CFG["orin"]["thermal_model"], CFG["orin"]["rpa_k_per_w"])
        base = net.power(idle + act)
        if treatment == "sources":
            move = (1-mvp.NOMINAL["local_fraction"])*act
            base[:, :3] += move
            base[:, 3] -= move.sum(axis=1)
        beta = np.zeros_like(base)
    assert np.all(base >= 0)
    reference = (idle+act).sum(axis=1) + (mvp.POWER["background_w"] if p.name == "orin" else 0)
    assert np.allclose(base.sum(axis=1), reference)
    mode = treatment if treatment.startswith("feedback_") else feedback
    if mode == "feedback_off":
        beta = np.zeros_like(beta)
    elif mode == "feedback_uniform":
        beta = CFG["uniform_power_temp_per_k"] * base
    return base, beta, guard


def solve_response(grid, ambient, prepared, r):
    p = grid.platform
    base, beta, guard = prepared
    source = base + beta * (ambient - p.feedback_reference)
    rhs = source @ r.T
    if np.any(beta):
        # Require every candidate to be a contraction under a common absolute feedback bound.
        envelope = np.abs(r)*np.max(np.abs(beta), axis=0)
        assert np.max(np.abs(np.linalg.eigvals(envelope))) < 1
        system = np.eye(r.shape[0]) - r[None, :, :]*beta[:, None, :]
        rise = np.linalg.solve(system, rhs[:, :, None])[:, :, 0]
    else:
        rise = rhs
    heat = source + beta * rise
    assert np.all(heat >= -TOL)
    assert np.max(np.abs(heat @ r.T-rise)) < 1e-7
    temp = ambient + rise
    energy = heat.sum(axis=1) + grid.external_w
    nodes = temp[:, :4 if p.name == "old" else 3]
    peak = nodes.max(axis=1)
    in_range = np.ones(grid.n, dtype=bool)
    if p.name == "old":
        in_range = (temp.min(axis=1) >= OLD["valid_C"][0]-TOL) & (peak <= OLD["valid_C"][1]+TOL)
    return energy, peak, in_range, guard


def front(energy, peak, ids):
    order = ids[np.lexsort((peak[ids], energy[ids]))]
    previous = np.r_[np.inf, np.minimum.accumulate(peak[order])[:-1]]
    return order[peak[order] < previous-TOL]


def report(grid, evaluated, mask):
    energy, peak, nominal_range, power_guard = evaluated
    subset = np.flatnonzero(mask)
    common = dict(domain=len(subset), capacity_total=grid.capacity_count,
                  raw_enumerated_total=grid.domain_count, own_valid_count=int((mask & nominal_range).sum()),
                  counterfactual_budget_pass=int((mask & power_guard).sum()))
    if len(subset) == 0:
        return common | dict(status="no_domain"), np.array([], dtype=int)
    opt = subset[np.lexsort((peak[subset], energy[subset]))[0]]
    cool = subset[np.lexsort((energy[subset], peak[subset]))[0]]
    safe = subset[peak[subset] <= LIMIT+TOL]
    chosen = safe[np.lexsort((peak[safe], energy[safe]))[0]] if len(safe) else None
    frontier = front(energy, peak, subset)
    common.update(energy_peak_gap_c=peak[opt]-peak[cool], safe_n=len(safe), safe_fraction=len(safe)/len(subset),
                  n_front=len(frontier), gap_if_budget_rescreened_c=None,
                  status=("inactive" if peak[opt] <= LIMIT+TOL else "active_feasible" if len(safe) else "infeasible"),
                  energy_extra_safe_j=energy[chosen]-energy[opt] if chosen is not None else None)
    if (mask & power_guard).any():
        usable = np.flatnonzero(mask & power_guard)
        best = usable[np.lexsort((peak[usable], energy[usable]))[0]]
        common["gap_if_budget_rescreened_c"] = peak[best]-peak[usable].min()
    for prefix, index in (("min_e", opt), ("cool", cool), ("safe", chosen)):
        if index is None:
            continue
        values = grid.metadata(index) | dict(energy_j=energy[index], peak_c=peak[index],
                                             margin_c=LIMIT-peak[index], pass_own_budget=bool(power_guard[index]))
        common.update({prefix+"_"+key: value for key, value in values.items()})
    return common, frontier


def experiment(out):
    old, orin = platforms()
    anchors = [activity_anchor(p)[0] for p in (old, orin)]
    kappa = anchors[1]["ratio_geom"]/anchors[0]["ratio_geom"]
    sources = []
    native, factors_out, crosses, frontier_rows, point_rows = [], [], [], [], []
    designs = {f: (f, f if f in ("shape","r_low","r_high") else "native", "native")
               for f in CFG["one_factor"]}
    designs |= {"native": ("native","native","native"),
                "both": ("relative","shape","native")}
    for p, ratio in ((old, kappa), (orin, 1/kappa)):
        anchor_row, factors, ref_counts = activity_anchor(p, ratio)
        sources.append(anchor_row)
        _, fixed = frequency_indices(p)
        cross_suite = {"00": "native", "01": "shape", "10": "relative", "11": "both"}
        for load in CFG[p.name]["loads"]:
            grid = build_grid(p, load)
            factor_inputs = {key: project_electric(grid, e if e not in ("shape","r_low","r_high") else "native",
                                                   factors, ref_counts, f)
                             for key, (e, _, f) in designs.items()}
            responses = {key: p.response(h) for key, (_,h,_) in designs.items()}
            groups = {"all": np.ones(grid.n, dtype=bool)}
            for opp in fixed:
                label = f"{p.gpu_frequency[opp[1]]:g}/{p.npu_frequency[opp[2]]:g}"
                groups[label] = np.all(grid.opp == opp, axis=1)
            for ambient in CFG["ambient_c"]:
                results = {key: solve_response(grid, ambient, inp, responses[key])
                           for key, inp in factor_inputs.items()}
                baseline = results["native"]
                cross_valid = np.logical_and.reduce([results[key][2] for key in cross_suite.values()])
                extra = [(f"rpa_{r:.2f}", solve_response(grid, ambient, factor_inputs["native"],
                          np.linalg.inv(network(CFG["orin"]["thermal_model"], r).g)))
                         for r in CFG["orin"]["extra_native_rpa_k_per_w"]] if p.name == "orin" else []
                for group, mask in groups.items():
                    common = dict(platform=p.name, a_rate=load[0], b_rate=load[1],
                                  ambient_c=ambient, frequency_group=group)
                    for identity, result in [("native", baseline), *extra]:
                        domain = mask & result[2]
                        row, indexes = report(grid, result, domain)
                        native.append(common | dict(case=identity, held_frequency_candidates=int(mask.sum()),
                                                    valid_range_excluded=int((mask & ~result[2]).sum())) | row)
                        frontier_rows.extend(common | dict(case=identity, energy_j=result[0][i], peak_c=result[1][i])
                                             | grid.metadata(i) for i in indexes)
                        if identity == "native" and ambient == 35 and domain.any():
                            ids = np.flatnonzero(domain)
                            sample = np.unique(np.r_[ids[np.linspace(0,len(ids)-1,min(140,len(ids)),dtype=int)], indexes])
                            point_rows.extend(common | dict(energy_j=result[0][i],peak_c=result[1][i]) for i in sample)
                    for key in ("native", *CFG["one_factor"]):
                        paired = baseline[2] & results[key][2]
                        matched = mask & paired
                        row = report(grid, results[key], matched)[0]
                        reference = report(grid, baseline, matched)[0]
                        gap = row.get("energy_peak_gap_c")
                        base_gap = reference.get("energy_peak_gap_c")
                        factors_out.append(common | dict(factor=key, excluded_for_common_validity=int((mask & ~paired).sum()),
                                                         matched_native_gap_c=base_gap,
                                                         matched_native_peak_c=reference.get("min_e_peak_c"),
                                                         matched_native_safe_fraction=reference.get("safe_fraction"),
                                                         delta_gap_c=(gap-base_gap if gap is not None else None)) | row)
                    matched = mask & cross_valid
                    rows = {key: report(grid, results[key], matched)[0] for key in cross_suite.values()}
                    gaps = [rows[name].get("energy_peak_gap_c") for name in cross_suite.values()]
                    interact = (gaps[3]-gaps[2]-gaps[1]+gaps[0]) if all(x is not None for x in gaps) else None
                    for arm, key in cross_suite.items():
                        crosses.append(common | dict(arm=arm, interaction_gap_c=interact,
                                                     excluded_for_common_validity=int((mask & ~cross_valid).sum()),
                                                     ratio_direction="widen" if p.name=="old" else "narrow") | rows[key])
    for name, data, packed in (
        ("normalization",sources,False), ("native",native,False), ("one_factor",factors_out,True),
        ("crossed",crosses,True), ("pareto",frontier_rows,True), ("scatter",point_rows,True),
    ):
        save(out,name,data,packed)
    print("steady rows",len(native),len(factors_out),len(crosses),"frontier",len(frontier_rows), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=ROOT / "results")
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    experiment(args.out)
