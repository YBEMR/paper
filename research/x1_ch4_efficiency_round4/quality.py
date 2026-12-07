"""Complete-route nomination policies over the registered X1 scheduling model."""

from hashlib import sha256
from time import perf_counter
from unittest.mock import patch

import numpy as np
from compact import search
from mapping_diversity import policy
from multirank import rank_scenes
from solver import Candidate, CandidateSearch, priority


ARMS = ("native_mix", "wide_mix", "native_old", "native_price", "native_exact")


class CompleteSearch(CandidateSearch):
    def full(self, wide, stop):
        menus = self.trace.timed("menu_build", self.menus)(False, False, stop)
        if not menus or not all(menus) or perf_counter() >= stop:
            return []
        active, route = search.compact_policy(self.rates, frozen=True)
        self.trace.stats.update(route)
        cm = self.x.cm
        original = cm.replay

        def reuse(*args):
            return self.replay(original, *args)

        if hasattr(active, "map_candidates"):
            with patch.object(cm, "replay", reuse):
                pool, meta = active.map_candidates(menus, self.modes, self.jobs, self.horizon, self.entry,
                                                   self.plant, self.initial, self.case, 128 if wide else 20, stop)
            self.used_checks = meta["screen_attempts"]
        else:
            rank = self.formal.rank_pairs if len(menus) == 2 else rank_scenes
            ranked, _ = rank(menus, self.plant, self.initial, self.case["scene_s"], "Proposed")
            paths = ranked if len(menus) == 2 else ranked.iter_until(stop)
            pool, self.used_checks = active.screen(paths, menus, self.modes, self.jobs, self.horizon, self.entry,
                                                   reuse, stop)
            if not wide:
                pool = active.choose(pool, "cap", 20)
        output = {}
        for row in pool:
            if perf_counter() >= stop:
                break
            plan = row["plan"]
            key = self.x.schedule_hash(plan)
            if key in output:
                continue
            bits = plan[:, 0] >= 8
            mapping = sha256(bits.tobytes()).hexdigest()
            if mapping not in self.forecast:
                self.forecast[mapping] = self.scorer.score(bits)
            origin = tuple(menu[i] for menu, i in zip(menus, row["path"]))
            output[key] = Candidate(plan, key, mapping, self.forecast[mapping], origin)
        return list(output.values())


class ObservedCost:
    """Last measured per-work-unit cost from earlier solves in this worker."""

    def __init__(self):
        self.cert_rate = None
        self.tune_rate = None

    def estimate(self, count, width, warm):
        cert = (self.cert_rate or .00005) * count
        if self.tune_rate is not None:
            tune = max(cert, self.tune_rate * count * width)
        else:
            tune = 4 * cert + (0 if warm else 2.5)
        return cert, tune


def solve(case, formal, four, trace, arm, stop, warm, observations):
    x = formal.x
    cm = x.cm
    plant, entry, initial, history, jobs, horizon = formal.setup(case)
    if history["entry_peak"] > case["limit_C"] + 1e-8:
        history = dict(history, safe=False)
    rec = dict(case=case, jobs=jobs, jobs_hash=x.schedule_hash(jobs), H_ticks=horizon, history=history,
               entry=entry, initial_rise_K=initial, methods={}, plans={}, certificates={})
    if not history["safe"]:
        return rec
    generation = CompleteSearch(case, formal, four, trace, jobs, horizon, entry, plant, initial)
    wide = arm == "wide_mix"
    exact = arm == "native_exact"
    pool = generation.full(wide, stop)
    decisions = [dict(action="pool", t=trace.now(), candidates=len(pool), checks=generation.used_checks)]
    if not exact:
        pool = priority(pool, ())
    thermal = plant.beta * np.repeat(initial[1:3], [8, 4])
    seeds, attempted, tuned_keys, old_maps, tuned_maps = [], set(), set(), set(), set()
    cert_times, tune_times = [], []
    slots = 0
    count, width = len(jobs), case["deadline_ms"]
    reason = "deadline"

    def certify(plan, stage, origin):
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
        mapping = sha256((plan[:, 0] >= 8).tobytes()).hexdigest()
        cross = [int(np.sum((jobs[:, 0] < boundary) & (plan[:, 2]+2 > boundary)))
                 for boundary in generation.boundaries]
        cert = dict(value, reference_J=ledger[2], switches=ledger[3], mapping=mapping, cross=sum(cross),
                    cross_per_boundary=cross, slack_ms=float(min(jobs[:, 2]-plan[:, 2]-2)/10))
        rec["plans"][key], rec["certificates"][key] = plan, cert
        trace.mark(key, stage, origin, cert, plan)
        return cert, ledger, trajectory

    def certify_seed(candidate):
        start = perf_counter()
        value = certify(candidate.plan, "complete_seed", candidate.origin)
        if value is None:
            return
        cert, ledger, trajectory = value
        saving = policy.potential(jobs, candidate.plan, generation.width, len(generation.rates), thermal, x.px)
        cert_times.append(perf_counter()-start)
        seeds.append((candidate, cert, ledger, trajectory, cert["J"]-saving))
        decisions.append(dict(action="certify", t=trace.now(), key=candidate.key, mapping=candidate.mapping,
                              potential_J=saving, forecast=candidate.forecast))

    def nominee(lane):
        safe = [item for item in seeds if item[1]["safe"]]
        if lane == "legacy":
            criterion = ((lambda item: (item[4], item[0].key)) if safe
                         else (lambda item: (item[1]["peak"], item[1]["J"], item[0].key)))
            representatives = {}
            for item in sorted(safe or seeds, key=criterion):
                representatives.setdefault(item[0].mapping, item)
            return next((item for item in representatives.values()
                         if item[0].mapping not in old_maps and item[0].key not in tuned_keys), None)
        possible = [item for item in (safe or seeds) if item[0].key not in tuned_keys]
        if not possible:
            return None
        if not safe:
            return min(possible, key=lambda item: (item[1]["peak"], item[1]["J"], item[0].key))
        return min(possible, key=lambda item: (item[0].mapping in tuned_maps, item[0].forecast,
                                               item[1]["J"], item[0].key))

    def retime(item, lane, early, estimated):
        candidate, cert, ledger, trajectory, old_score = item
        begun = perf_counter()
        tuned_keys.add(candidate.key)
        tuned_maps.add(candidate.mapping)
        if lane == "legacy":
            old_maps.add(candidate.mapping)
        label = ("early_safe" if cert["safe"] else "early_heat") if early else "late_tune"
        decisions.append(dict(action=label, key=candidate.key, mapping=candidate.mapping, lane=lane,
                              forecast=candidate.forecast, old_score=old_score, t=trace.now(),
                              estimate_s=estimated, left_s=None if stop == float("inf") else stop-begun))
        plan = x.retime(jobs, candidate.plan, horizon, entry, ledger, trajectory * plant.beta)
        assert np.array_equal(plan[:, 0] >= 8, candidate.plan[:, 0] >= 8)
        trace.counts["certificate_trace_reused"] += 1
        certify(plan, label, candidate.key)
        tune_times.append(perf_counter()-begun)

    while perf_counter() < stop:
        left = stop - perf_counter()
        cert_est, tune_est = observations.estimate(count, width, warm)
        if cert_times:
            # Initialization paid on the first certificate is not a recurring cost.
            cert_est = max(cert_times[1:] or ([cert_times[0]] if warm else [cert_est]))
        if tune_times:
            tune_est = max(tune_times[1:] or tune_times)
        elif observations.tune_rate is None:
            tune_est = 4 * cert_est + (0 if warm else 2.5)
        may_cert = bool(pool) and len(seeds) < 20
        early = not exact and slots == 0 and len(seeds) >= 2 and may_cert
        lane = "priced" if arm == "native_price" or (arm in ("native_mix", "wide_mix") and slots == 0) else "legacy"
        item = nominee(lane) if slots < 4 else None
        if item is None and lane == "legacy" and arm in ("native_mix", "wide_mix") and slots < 4:
            lane, item = "priced", nominee("priced")
        near_end = not exact and left < cert_est + tune_est
        if item is not None and left >= tune_est and (early or not may_cert or near_end):
            retime(item, lane, early, tune_est)
            slots += 1
            continue
        if may_cert and left >= cert_est:
            certify_seed(pool.pop(0))
            continue
        reason = "no_action_fits" if item is not None or may_cert else "all_actions_exhausted"
        break

    if cert_times:
        observations.cert_rate = max(cert_times[1:] or cert_times) / count
    if tune_times:
        observations.tune_rate = max(tune_times[1:] or tune_times) / (count*width)
    trace.stats.update(decisions=decisions, realized_checks=generation.used_checks, seeds=len(seeds),
                       seed_maps=len({s[0].mapping for s in seeds}), tuning=slots, stop_reason=reason,
                       unused_candidates=len(pool))
    winner = trace.best[1] if trace.best else None
    rec["methods"]["Proposed"] = dict(winner=winner, certs=len(rec["certificates"]),
                                      screen_attempts=generation.used_checks, seeds=len(seeds), tuning=slots,
                                      timeout=perf_counter() >= stop)
    return rec
