"""Budget-aware X1 research solver; uses the registered continuous certificate."""

from collections import Counter
from itertools import product, zip_longest
from time import perf_counter

import evaluate
import numpy as np

from mapping_diversity import policy
from mapspace.search import products


ARMS = ("restart", "progressive", "adaptive", "hot", "combined", "approx")
CAPACITIES = (10000, 9800, 9500, 9000, 8500)
LEVELS = ((1, 32, 4), (2, 128, 10), (5, 384, 20))


class LocalMenu:
    def __init__(self, counts, formal, four, case, trace):
        self.x = formal.x
        self.four = four
        self.trace = trace
        self.counts = counts
        builder = formal.workload if len(counts) == 2 else four.workload
        self.jobs, self.horizon = builder([counts], 1, case["deadline_ms"] * 10, case["tail_ms"] * 10)
        self.index = self.x.release_index(self.jobs)
        self.entry = np.array([0, 8])
        half = tuple(n // 2 for n in counts)
        left = tuple(v if i % 2 == 0 else 0 for i, v in enumerate(half))
        right = tuple(v if i % 2 else 0 for i, v in enumerate(half))
        self.phases = tuple(dict.fromkeys(((0,) * len(counts), half, right, left)))
        self.boxes = {}
        self.quotas = {}
        self.replays = {}
        self.recipes = {}

    def options(self, g, d, box, cap):
        key = g, d, cap
        if key in self.quotas:
            self.trace.counts["progressive_quota_hits"] += 1
            return self.quotas[key]
        self.trace.counts["progressive_quota_builds"] += 1
        if len(self.counts) == 2:
            # One frozen pool call also contains both endpoint solutions.
            full = self.x.quotas(self.counts, g, d, True, box[:2], (cap,))
            if full:
                a, b = self.counts
                dur, inc = self.x.px.dur, self.x.px.inc
                def keys(q):
                    i, j = q
                    energy = (a-i)*inc[0,g] + (b-j)*inc[1,g] + i*inc[0,d] + j*inc[1,d]
                    load = max((a-i)*dur[0,g] + (b-j)*dur[1,g], i*dur[0,d] + j*dur[1,d])
                    return energy, load
                first = min(full, key=lambda q: (*keys(q), *q))
                second = min(full, key=lambda q: (*reversed(keys(q)), *q))
                extrema = {first, second}
            else:
                extrema = set()
        else:
            # The four-class frontier already returns the two extrema per slice.
            full = extrema = self.four.integer_pool(self.counts, g, d, box[:2], (cap,))
        self.quotas[key] = full, extrema
        return full, extrema

    def recipe(self, q, available):
        if q in self.recipes:
            self.trace.counts["progressive_recipe_hits"] += 1
            return self.recipes[q]
        x = self.x
        modes = x.assignment(self.jobs, self.index, q)
        key = modes.tobytes()
        if key in self.replays:
            self.trace.counts["progressive_local_replay_hits"] += 1
        elif np.any(x.px.dur[self.jobs[:, 1], modes] > available):
            self.replays[key] = None
        else:
            self.trace.counts["progressive_local_replays"] += 1
            plan, ok = x.cm.replay(self.jobs, modes, self.horizon, self.entry)
            self.replays[key] = round(x.ref_fast(self.jobs, plan, self.horizon, self.entry), 10) if ok else None
        ref = self.replays[key]
        self.recipes[q] = (ref, q, key) if ref is not None else None
        return self.recipes[q]

    def build(self, level, slices, stop):
        result = []
        for g, d in product(range(8), range(8, 12)):
            if perf_counter() >= stop:
                break
            if (g, d) not in self.boxes:
                self.boxes[g, d] = self.x.deadline_box(self.jobs, g, d, self.x.px.dur)
            box = self.boxes[g, d]
            if box is None:
                continue
            quotas = set()
            for cap in CAPACITIES[:slices]:
                full, extrema = self.options(g, d, box, cap)
                quotas.update(extrema if level == 0 else full)
            legal = []
            for quota in sorted(quotas):
                for phase in self.phases:
                    q = (g, d, *quota, *phase, *self.counts)
                    row = self.recipe(q, box[2])
                    if row is not None:
                        legal.append(row)
                        if level == 0:
                            break
            if level:
                if len(self.counts) == 4:
                    by_mode = {}
                    for row in sorted(legal):
                        by_mode.setdefault(row[2], row)
                    legal = list(by_mode.values())
                legal = sorted(legal)[:self.x.REG["menu_per_pair"]]
            result.extend(q for _, q, _ in legal)
        return tuple(sorted(result))


def candidate_paths(groups):
    labels = {}
    pattern = [labels.setdefault(tuple(group), len(labels)) for group in groups]
    free = products(groups, [1] * len(groups))
    if len(labels) == len(groups):
        yield from free
        return
    tied_groups = [groups[pattern.index(label)] for label in range(len(labels))]
    tied = products(tied_groups, [pattern.count(label) for label in range(len(labels))])
    expanded = (tuple(path[label] for label in pattern) for path in tied)
    for pair in zip_longest(free, expanded):
        yield from (item for item in pair if item is not None)


def energy_floor(plant, initial, ledger, idle_state, idle_power, idle_slope):
    """Lower bound for a fixed, validated event sequence at the registered ambient."""
    times, power, ref, _ = ledger
    if np.any(initial < 0) or plant.beta < 0 or np.any(power < 0) or np.any(plant.ambient < 0):
        return -float("inf")
    value = ref
    if (np.all(idle_state >= 0) and np.all(initial >= idle_state)
            and np.all(power[:, :8] >= idle_power) and np.all(power[:, 8:] >= idle_slope)):
        value += plant.beta * float((np.diff(times) / 10000) @ (power[:, 8:] @ idle_state))
    return value - 1e-7 - 1e-10 * abs(value)


def solve_case(case, formal, four, trace, arm, stop, start, warm):
    x = formal.x
    cm = x.cm
    plant, entry, initial, history, jobs, horizon = formal.setup(case)
    limit = case["limit_C"]
    if history["entry_peak"] > limit + 1e-8:
        history = dict(history, safe=False)
    rec = dict(case=case, jobs=jobs, jobs_hash=x.schedule_hash(jobs), H_ticks=horizon,
               history=history, entry=entry, initial_rise_K=initial,
               methods={}, plans={}, certificates={})
    if not history["safe"]:
        return rec
    rates = list(map(tuple, case["counts"]))
    width = case["scene_s"] * 10000
    boundaries = np.arange(1, len(rates)) * width
    sections = np.split(jobs, np.searchsorted(jobs[:, 0], boundaries))
    indexes = [x.release_index(section) for section in sections]
    thermal = plant.beta * np.repeat(initial[1:3], [8, 4])
    signatures, mode_cache, scores = set(), [{} for _ in rates], {}
    counts_by_map = Counter()
    seeds, evaluations, tuned_keys, tuned_maps, attempted = [], {}, set(), {}, set()
    decisions = []
    checks = slots = 0
    early = False
    seed_times, tune_times = [], []
    level = 0
    adaptive = arm in ("adaptive", "hot", "combined", "approx")
    exact = arm in ("combined", "approx")
    epsilon = .0025 if arm == "approx" else 0.
    if exact:
        low = np.array([0, 8])
        idle_state = plant.idle(low)
        # Match the ledger's rounding convention for the comparison system.
        idle_power = np.array([.6, *x.px.idle[low], .3, .85, 0, 0, 0])
        idle_slope = np.array([.004, *x.px.ib[low], 0, 0, 0, 0, 0])
    deadline = stop - start
    finite = np.isfinite(deadline)

    def certify(plan, phase, origin):
        if perf_counter() >= stop:
            return
        key = x.schedule_hash(plan)
        if key in attempted:
            trace.counts["duplicate_plan"] += 1
            return
        attempted.add(key)
        cm.validate(jobs, plan, horizon, entry)
        ledger = cm.ledger(jobs, plan, horizon, entry)
        if exact and not phase.endswith("seed") and trace.best is not None:
            lower = energy_floor(plant, initial, ledger, idle_state, idle_power, idle_slope)
            if lower > trace.best[0] / (1 + epsilon):
                trace.counts["bound_pruned"] += 1
                decisions.append(dict(action="prune", key=key, floor_J=lower, t=trace.now(),
                                      incumbent_J=trace.best[0], epsilon=epsilon))
                return
        evaluation, trajectory = cm.evaluate(case["plant"], ledger, initial)
        mapping = x.hashlib.sha256((plan[:, 0] >= 8).tobytes()).hexdigest()
        cross = [int(np.sum((jobs[:, 0] < t) & (plan[:, 2] + 2 > t))) for t in boundaries]
        certificate = dict(evaluation, reference_J=ledger[2], switches=ledger[3], mapping=mapping,
                           cross=sum(cross), cross_per_boundary=cross,
                           slack_ms=float(min(jobs[:, 2] - plan[:, 2] - 2) / 10))
        if perf_counter() >= stop:
            trace.counts["late_certificates"] += 1
            return
        rec["certificates"][key] = certificate
        rec["plans"][key] = plan
        trace.mark(key, phase, origin, certificate, plan)
        if phase.endswith("seed"):
            potential = policy.potential(jobs, plan, width, len(rates), thermal, x.px)
            seeds.append((key, certificate, potential))
            counts_by_map[mapping] += 1
            evaluations[key] = ledger, trajectory

    def estimates():
        cert = max(.002, .000045 * len(jobs), np.median(seed_times) if seed_times else 0)
        tune = max(.06, .00035 * len(jobs), np.median(tune_times) if tune_times else (0 if warm else 2.4))
        return float(cert), float(tune)

    def nominations():
        _, tune_est = estimates()
        if stop - perf_counter() < min(.12, tune_est * .12):
            return []
        safe_seeds = any(cert["safe"] for _, cert, _ in seeds)
        ranked = []
        for key, cert, potential in seeds:
            if key in tuned_keys or (safe_seeds and not cert["safe"]):
                continue
            forecast = cert["J"] - potential
            former = tuned_maps.get(cert["mapping"])
            if former is not None and (not adaptive or level < 2 or forecast >= former - .0035 * cert["J"]):
                continue
            priority = (forecast, key) if cert["safe"] else (cert["peak"], forecast, key)
            ranked.append((priority, key, cert, potential))
        return sorted(ranked)

    def tune(reason):
        nonlocal slots, early
        choices = nominations()
        if not choices or slots >= 4 or perf_counter() >= stop:
            return False
        _, key, cert, potential = choices[0]
        slots += 1
        tuned_keys.add(key)
        tuned_maps[cert["mapping"]] = cert["J"] - potential
        start_tune = perf_counter()
        decisions.append(dict(action=reason, t=trace.now(), key=key, mapping=cert["mapping"],
                              level=level, checks=checks, maps=len(counts_by_map), slots=slots,
                              potential_J=potential, seed_J=cert["J"], peak_C=cert["peak"],
                              remaining_s=stop-start_tune if finite else None))
        ledger, temperature = evaluations[key]
        if not exact:
            ledger = cm.ledger(jobs, rec["plans"][key], horizon, entry)
            _, temperature = cm.evaluate(case["plant"], ledger, initial)
        else:
            trace.counts["certificate_trace_reused"] += 1
        plan = x.retime(jobs, rec["plans"][key], horizon, entry, ledger, temperature * plant.beta)
        certify(plan, reason, key)
        tune_times.append(perf_counter() - start_tune)
        early = early or reason.startswith("early")
        return True

    def consider_early():
        if not adaptive or early or level == 2 or len(seeds) < 2:
            return
        choices = nominations()
        if not choices:
            return
        _, _, cert, potential = choices[0]
        cert_est, tune_est = estimates()
        now = perf_counter()
        left = stop - now
        if left < max(.15, .55 * tune_est):
            return
        if not cert["safe"]:
            borderline = cert["peak"] <= limit + .25 and cert["upper"] <= limit + .4
            if arm in ("hot", "combined", "approx") and borderline and (len(seeds) >= 4 or level == 1):
                tune("early_heat")
            return
        overdue = finite and (left < 2.2*tune_est + 3*cert_est or now-start > .60*deadline)
        good_coverage = len(counts_by_map) >= (2 if overdue else 3)
        latest_gain = max(0., seeds[-2][1]["J"] - seeds[-1][1]["J"])
        progress_slow = latest_gain < .004 * cert["J"]
        if good_coverage and progress_slow and potential >= (.012 if overdue else .021) * cert["J"]:
            tune("early_safe")

    def reserve_time():
        if not finite or not adaptive or not seeds or slots >= 4:
            return False
        cert_est, tune_est = estimates()
        threshold = min(.42 * deadline, tune_est * (2 if slots == 0 else 1)) + cert_est
        return stop - perf_counter() <= threshold and bool(nominations())

    def replay(recipe):
        nonlocal checks
        for cache, section, index, q in zip(mode_cache, sections, indexes, recipe):
            if q not in cache:
                cache[q] = x.assignment(section, index, q)
        modes = np.concatenate([cache[q] for cache, q in zip(mode_cache, recipe)])
        signature = modes.tobytes()
        if signature in signatures:
            trace.counts["progressive_full_replay_hits"] += 1
            return None
        signatures.add(signature)
        checks += 1
        plan, ok = cm.replay(jobs, modes, horizon, entry)
        return plan if ok else None

    local = {}
    for level, (slices, check_cap, seed_cap) in enumerate(LEVELS):
        if perf_counter() >= stop:
            break
        if reserve_time():
            decisions.append(dict(action="reserve", level=level, t=trace.now(), checks=checks, slots=slots))
            break
        if arm == "restart":
            local = {}
        for rate in dict.fromkeys(rates):
            if rate not in local:
                local[rate] = LocalMenu(rate, formal, four, case, trace)
        menus = {rate: trace.timed("progressive_menu", local[rate].build)(level, slices, stop)
                 for rate in dict.fromkeys(rates) if perf_counter() < stop}
        if any(rate not in menus for rate in rates):
            break
        groups = []
        for rate in rates:
            group = []
            for q in menus[rate]:
                if q not in scores:
                    p, b = evaluate.average(q)
                    scores[q] = case["scene_s"] * (p.sum() + .3 + plant.beta * (b @ initial))
                group.append((scores[q], q))
            groups.append(sorted(group))
        decisions.append(dict(action="expand", level=level, slices=list(CAPACITIES[:slices]),
                              t=trace.now(), checks=checks, slots=slots, menus=list(map(len, groups))))
        if level == 2 and len(rates) == 2:
            # Preserve a separate final-tier admission queue: energy anchors
            # and candidates promising after retiming. Cheap admissions cannot
            # consume the last ten certificates.
            pair_menus = [menus[rate] for rate in rates]
            ranked, _ = formal.rank_pairs(pair_menus, plant, initial, case["scene_s"], "Proposed")
            pending = []
            for score, i, j in ranked:
                if checks >= check_cap or len(pending) >= 64 or perf_counter() >= stop or reserve_time():
                    break
                recipe = pair_menus[0][i], pair_menus[1][j]
                plan = replay(recipe)
                if plan is not None:
                    credit = policy.potential(jobs, plan, width, len(rates), thermal, x.px)
                    mapping = x.hashlib.sha256((plan[:, 0] >= 8).tobytes()).hexdigest()
                    pending.append((float(score - credit), recipe, plan, mapping))
            by_forecast = sorted(pending, key=lambda item: (item[0], item[1]))
            alternating = [item for pair in zip(pending, by_forecast) for item in pair]
            novel = {}
            for item in alternating:
                if item[3] not in counts_by_map:
                    novel.setdefault(item[3], item)
            for _, recipe, plan, _ in (*novel.values(), *alternating):
                if len(seeds) >= seed_cap or perf_counter() >= stop or reserve_time():
                    break
                before = perf_counter()
                certify(plan, "level2_seed", recipe)
                seed_times.append(perf_counter() - before)
            continue
        examined = 0
        for path in candidate_paths(groups):
            if checks >= check_cap or len(seeds) >= seed_cap or perf_counter() >= stop or reserve_time():
                break
            if examined >= 6 * check_cap:
                break
            examined += 1
            recipe = tuple(group[i][1] for group, i in zip(groups, path))
            plan = replay(recipe)
            if plan is not None:
                before = perf_counter()
                certify(plan, f"level{level}_seed", recipe)
                seed_times.append(perf_counter() - before)
                consider_early()

    # All arms use the same four-call cap. An adaptive re-entry uses a real slot.
    while slots < 4 and tune("late_tune"):
        pass
    trace.stats.update(decisions=decisions, realized_checks=checks, seeds=len(seeds),
                       seed_maps=len(counts_by_map), tuning=slots)
    winner = None if trace.best is None else trace.best[1]
    rec["methods"]["Proposed"] = dict(winner=winner, certs=len(rec["certificates"]),
                                      screen_attempts=checks, seeds=len(seeds), tuning=slots,
                                      timeout=perf_counter() >= stop)
    return rec
