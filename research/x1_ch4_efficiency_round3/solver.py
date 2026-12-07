"""Research scheduling policy that consumes only case inputs and online observations."""

from dataclasses import dataclass
from hashlib import sha256
from time import perf_counter
from unittest.mock import patch

import evaluate
import numpy as np
from compact import search
from mapping_diversity import policy
from mapspace.search import products
from multirank import rank_scenes
from progressive import LocalMenu


class MappingCost:
    """Dual of a fractional activity/occupancy relaxation at the entry temperature."""

    def __init__(self, case, plant, initial, jobs, px):
        self.width = case["scene_s"] * 10000
        self.classes = len(case["counts"][0])
        self.scenes = len(case["counts"])
        self.labels = self.classes * (jobs[:, 0] // self.width) + jobs[:, 1]
        self.tables = []
        tick = px.dur / 10000
        for device, indices in enumerate((np.arange(8), np.arange(8, 12))):
            minimum = indices[0]
            duration = tick[:, indices]
            energy = duration * (px.act[:, indices] + px.idle[indices] - px.idle[minimum]
                                 + plant.beta * initial[device+1] * (px.bs[:, indices] - px.ib[minimum]))
            limits = (case["scene_s"] + case["deadline_ms"] / 1000)
            delta = duration[:, :, None] - duration[:, None, :]
            difference = energy[:, None, :] - energy[:, :, None]
            with np.errstate(divide="ignore", invalid="ignore"):
                prices = difference[delta != 0] / delta[delta != 0]
            prices = np.unique(np.r_[0., prices[prices > 0]])
            # Every observed order can finish with its seed frequencies.
            # Prices are only used to rank mappings, never to reject them.
            costs = (energy[None] + prices[:, None, None] * duration[None]).min(axis=2).T
            self.tables.append((costs, prices * limits))

    def score(self, mapping, *, price_capacity=True):
        labels = self.labels + mapping.astype(np.int64) * (self.scenes * self.classes)
        counts = np.bincount(labels, minlength=2 * self.scenes * self.classes)
        counts = counts.reshape(2, self.scenes, self.classes)
        if not price_capacity:
            return float(sum((n @ values[:, 0]).sum() for n, (values, _) in zip(counts, self.tables)))
        return float(sum((n @ values - penalty).max(axis=1).sum()
                         for n, (values, penalty) in zip(counts, self.tables)))


@dataclass
class Candidate:
    plan: np.ndarray
    key: str
    mapping: str
    forecast: float
    origin: tuple


class CandidateSearch:
    """Use the frozen whole-flow routes with either one menu or a two-level menu."""

    def __init__(self, case, formal, four, trace, jobs, horizon, entry, plant, initial):
        self.case, self.formal, self.four, self.trace = case, formal, four, trace
        self.jobs, self.horizon, self.entry = jobs, horizon, entry
        self.plant, self.initial = plant, initial
        self.x = formal.x
        self.rates = list(map(tuple, case["counts"]))
        self.width = case["scene_s"] * 10000
        self.boundaries = np.arange(1, len(self.rates)) * self.width
        self.sections = np.split(jobs, np.searchsorted(jobs[:, 0], self.boundaries))
        self.indexes = [self.x.release_index(section) for section in self.sections]
        self.local, self.replays, self.forecast = {}, {}, {}
        self.modes = [{} for _ in self.rates]
        self.scorer = MappingCost(case, plant, initial, jobs, self.x.px)
        self.used_checks = 0

    def menus(self, prefix, gradual, stop):
        case = self.case
        result = {}
        max_caps = tuple(search.PROFILE["capacities_ticks"])
        for rate in dict.fromkeys(self.rates):
            if perf_counter() >= stop:
                return []
            if gradual:
                if rate not in self.local:
                    self.local[rate] = LocalMenu(rate, self.formal, self.four, case, self.trace)
                menu = self.local[rate].build(0 if prefix else 2, 1 if prefix else len(max_caps), stop)
            else:
                menu = self.frozen_menu(rate, max_caps)
            result[rate] = menu
        menus = [result[rate] for rate in self.rates]
        for i, (section, index, menu) in enumerate(zip(self.sections, self.indexes, menus)):
            modes = self.modes[i]
            for q in menu:
                if q not in modes:
                    modes[q] = self.x.assignment(section, index, q)
            if len(menus) > 2 and not prefix:
                unique = {}
                for q in menu:
                    unique.setdefault((q[:2+len(self.rates[0])], modes[q].tobytes()), q)
                menus[i] = tuple(unique.values())
        return menus

    def frozen_menu(self, rate, capacities):
        case, x = self.case, self.x
        replay, reference = x.cm.replay, x.ref_fast
        replays, scores = {}, {}

        def replay_once(j, modes, horizon, entry):
            key = modes.tobytes()
            if key not in replays:
                replays[key] = replay(j, modes, horizon, entry)
            else:
                self.trace.counts["local_replay_reused"] += 1
            return replays[key]

        def score_once(j, plan, horizon, entry):
            identity = id(plan)
            if identity not in scores:
                scores[identity] = reference(j, plan, horizon, entry)
            return scores[identity]

        with patch.object(x.cm, "replay", replay_once), patch.object(x, "ref_fast", score_once):
            args = rate, case["deadline_ms"]*10, case["tail_ms"]*10
            if len(rate) == 2:
                return self.formal.menu(*args, True, case["plant"].split("-")[-1], True, capacities)
            return self.four.menu(*args, case["profile"], True, capacities)

    def replay(self, function, jobs, mode, horizon, entry):
        key = mode.tobytes()
        if key in self.replays:
            self.trace.counts["full_replay_reused"] += 1
            return self.replays[key]
        plan, ok = function(jobs, mode, horizon, entry)
        result = (plan if ok else None, ok)
        self.replays[key] = result
        return result

    def collect(self, prefix, gradual, stop):
        menus = self.trace.timed("menu_build", self.menus)(prefix, gradual, stop)
        if not menus or not all(menus) or perf_counter() >= stop:
            return []
        cm = self.x.cm
        original_replay = cm.replay

        def replay(*args):
            return self.replay(original_replay, *args)

        if prefix:
            groups = [sorted((float(sum(p) + self.plant.beta * (b @ self.initial)), q)
                             for q in menu for p, b in [evaluate.average(q)]) for menu in menus]
            paths = ((0., *path) for path in products(groups, [1] * len(groups)))
            menus = [tuple(q for _, q in group) for group in groups]
            pool, checks = policy.screen(paths, menus, self.modes, self.jobs, self.horizon, self.entry,
                                         replay, stop, max_checks=32)
        else:
            cap = search.PROFILE["max_checks"] - self.used_checks
            active, _ = search.compact_policy(self.rates, frozen=True)
            if hasattr(active, "map_candidates"):
                active.max_checks = cap
                cm.replay = replay
                try:
                    pool, meta = active.map_candidates(menus, self.modes, self.jobs, self.horizon, self.entry,
                                                       self.plant, self.initial, self.case, 128, stop)
                    checks = meta["screen_attempts"]
                finally:
                    cm.replay = original_replay
            else:
                rank = self.formal.rank_pairs if len(menus) == 2 else rank_scenes
                ranked, _ = rank(menus, self.plant, self.initial, self.case["scene_s"], "Proposed")
                paths = ranked if len(menus) == 2 else ranked.iter_until(stop)
                pool, checks = policy.screen(paths, menus, self.modes, self.jobs, self.horizon, self.entry,
                                             replay, stop, max_checks=cap)
        self.used_checks += checks
        out = []
        seen = set()
        for row in pool:
            if perf_counter() >= stop:
                break
            p = row["plan"]
            key = self.x.schedule_hash(p)
            if key in seen:
                continue
            seen.add(key)
            bits = p[:, 0] >= 8
            mapping = sha256(bits.tobytes()).hexdigest()
            if mapping not in self.forecast:
                self.forecast[mapping] = self.scorer.score(bits)
            path = tuple(menu[i] for menu, i in zip(menus, row["path"]))
            out.append(Candidate(p, key, mapping, self.forecast[mapping], path))
        return out


def priority(pool, visited):
    """Anchor on the native rank, alternate relaxed rank, prefer new maps thereafter."""
    if not pool:
        return []
    by_proxy = sorted(enumerate(pool), key=lambda item: (item[1].forecast, item[0]))
    order = [p for pair in zip(pool, (p for _, p in by_proxy)) for p in pair]
    unique = dict.fromkeys(visited)
    novelty, remainder = [], []
    included = set()
    anchor = pool[0]
    for p in (anchor, *order):
        if p.key in included:
            continue
        included.add(p.key)
        (novelty if p.mapping not in unique or p is anchor else remainder).append(p)
        unique[p.mapping] = None
    return novelty + remainder


def solve(case, formal, four, trace, arm, stop, warm):
    x = formal.x
    cm = x.cm
    plant, entry, initial, history, jobs, horizon = formal.setup(case)
    if history["entry_peak"] > case["limit_C"] + 1e-8:
        history = dict(history, safe=False)
    rec = dict(case=case, jobs=jobs, jobs_hash=x.schedule_hash(jobs), H_ticks=horizon, history=history,
               entry=entry, initial_rise_K=initial, methods={}, plans={}, certificates={})
    if not history["safe"]:
        return rec
    generation = CandidateSearch(case, formal, four, trace, jobs, horizon, entry, plant, initial)
    gradual = arm == "gradual"
    online = arm != "complete_late"
    phase = "prefix" if gradual else "complete"
    pool = []
    seeds, visited, nominated, tuned_maps, attempted = [], set(), set(), set(), set()
    decisions = []
    cert_cost, tune_cost = 0., None
    certified = 0
    slots = 0

    def certify(plan, label, origin):
        if perf_counter() >= stop:
            return None
        key = x.schedule_hash(plan)
        if key in attempted:
            return None
        attempted.add(key)
        cm.validate(jobs, plan, horizon, entry)
        ledger = cm.ledger(jobs, plan, horizon, entry)
        value, trajectory = cm.evaluate(case["plant"], ledger, initial)
        if perf_counter() >= stop:
            trace.counts["late_certificates"] += 1
            return None
        cross = [int(np.sum((jobs[:, 0] < boundary) & (plan[:, 2]+2 > boundary)))
                 for boundary in generation.boundaries]
        mapping = sha256((plan[:, 0] >= 8).tobytes()).hexdigest()
        cert = dict(value, reference_J=ledger[2], switches=ledger[3], mapping=mapping,
                    cross=sum(cross), cross_per_boundary=cross,
                    slack_ms=float(min(jobs[:, 2]-plan[:, 2]-2)/10))
        rec["plans"][key], rec["certificates"][key] = plan, cert
        trace.mark(key, label, origin, cert, plan)
        return cert, ledger, trajectory

    def add_seed(candidate):
        start = perf_counter()
        outcome = certify(candidate.plan, phase + "_seed", candidate.origin)
        if outcome is None:
            return False
        cert, ledger, trajectory = outcome
        visited.add(candidate.mapping)
        seeds.append((candidate, cert, ledger, trajectory))
        decisions.append(dict(action="certify", key=candidate.key, mapping=candidate.mapping,
                              forecast=candidate.forecast, phase=phase, t=trace.now()))
        return perf_counter()-start

    def select():
        safe_exists = any(c[1]["safe"] for c in seeds)
        available = [item for item in seeds if item[0].key not in nominated
                     and (item[1]["safe"] or not safe_exists)]
        if not available:
            return None
        if safe_exists:
            return min(available, key=lambda item: (item[0].mapping in tuned_maps, item[0].forecast,
                                                    item[1]["J"], item[0].key))
        return min(available, key=lambda item: (item[0].mapping in tuned_maps, item[1]["peak"],
                                                item[0].forecast, item[0].key))

    def remaining():
        return None if stop == float("inf") else stop-perf_counter()

    def tune(candidate, early):
        p, cert, ledger, trajectory = candidate
        before = perf_counter()
        nominated.add(p.key)
        tuned_maps.add(p.mapping)
        label = ("early_safe" if cert["safe"] else "early_heat") if early else "late_tune"
        decisions.append(dict(action=label, key=p.key, mapping=p.mapping, forecast=p.forecast,
                              phase=phase, t=trace.now(), remaining_s=remaining()))
        plan = x.retime(jobs, p.plan, horizon, entry, ledger, trajectory*plant.beta)
        assert np.array_equal(plan[:, 0] >= 8, p.plan[:, 0] >= 8)
        trace.counts["certificate_trace_reused"] += 1
        certify(plan, label, p.key)
        return perf_counter() - before

    exhausted = False
    reason = "deadline"
    while perf_counter() < stop:
        left = stop - perf_counter()
        available = select() if slots < 4 else None
        can_certify = bool(pool) and certified < (4 if phase == "prefix" else 20)
        can_extend = not exhausted and certified < 20 and not can_certify
        # Warm timing starts from measured certificate cost. Cold estimates include
        # a single first-specialization allowance based on the preceding round.
        estimate = tune_cost if tune_cost is not None else 2 * cert_cost + (0. if warm else 2.5)
        early = online and slots == 0 and len(seeds) >= 2
        time_for_tune = online and left <= estimate + cert_cost
        if available is not None and (early or time_for_tune or not (can_certify or can_extend)):
            if left >= estimate or not (can_certify or can_extend):
                tune_cost = tune(available, early and (can_certify or can_extend))
                slots += 1
                continue
        if can_certify:
            measured = add_seed(pool.pop(0))
            if measured is not False:
                cert_cost = (cert_cost + measured)/2 if certified else measured
                certified += 1
            continue
        if can_extend:
            new_phase = phase if not decisions else "complete"
            is_prefix = new_phase == "prefix"
            incoming = generation.collect(is_prefix, gradual, stop)
            decisions.append(dict(action="expand", phase=new_phase, t=trace.now(),
                                  checks=generation.used_checks, candidates=len(incoming), remaining_s=remaining()))
            phase = new_phase
            pool = priority([p for p in incoming if p.key not in attempted], visited)
            exhausted = not is_prefix
            continue
        reason = "all_actions_exhausted"
        break

    trace.stats.update(decisions=decisions, realized_checks=generation.used_checks, seeds=certified,
                       seed_maps=len(visited), tuning=slots, stop_reason=reason)
    winner = trace.best[1] if trace.best else None
    rec["methods"]["Proposed"] = dict(winner=winner, certs=len(rec["certificates"]),
                                      screen_attempts=generation.used_checks, seeds=certified, tuning=slots,
                                      timeout=perf_counter() >= stop)
    return rec
