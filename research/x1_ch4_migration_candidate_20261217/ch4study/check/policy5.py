"""One-factor controls for complete-candidate certification and retiming."""

from dataclasses import dataclass, replace
from functools import partial
from hashlib import sha256
from time import perf_counter

import numpy as np
from mapping_diversity import policy
from quality import CompleteSearch, ObservedCost, priority


@dataclass(frozen=True)
class Options:
    priced_slots: int = 1
    order: str = "complementary"
    trigger: int = 2
    price_capacity: bool = True
    estimate: str = "observed"
    cold_specialization_s: float = 2.5
    reuse: bool = True
    reduce_dp: bool = True
    preserve_fixed: bool = False


NATIVE = Options()
OPTIONS = {
    "native_mix": NATIVE,
    "legacy_only": replace(NATIVE, priced_slots=0),
    "price_only": replace(NATIVE, priced_slots=4),
    "two_plus_two": replace(NATIVE, priced_slots=2),
    "native_order": replace(NATIVE, order="native"),
    "deferred": replace(NATIVE, trigger=0),
    "trigger_one": replace(NATIVE, trigger=1),
    "trigger_four": replace(NATIVE, trigger=4),
    "zero_price": replace(NATIVE, price_capacity=False),
    "boundary_only": replace(NATIVE, estimate="boundary"),
    "current_only": replace(NATIVE, estimate="current"),
    "cold_no_reserve": replace(NATIVE, cold_specialization_s=0.0),
    "cold_more_reserve": replace(NATIVE, cold_specialization_s=4.0),
    "no_reuse": replace(NATIVE, reuse=False),
    "no_envelope": replace(NATIVE, reduce_dp=False),
    "protected_fixed": replace(NATIVE, preserve_fixed=True),
    "protected_current": replace(NATIVE, preserve_fixed=True, estimate="current"),
}


class Search(CompleteSearch):
    def __init__(self, *args, options):
        super().__init__(*args)
        self.options = options
        if not options.price_capacity:
            self.scorer.score = partial(self.scorer.score, price_capacity=False)

    def frozen_menu(self, rate, capacities):
        if self.options.reuse:
            return super().frozen_menu(rate, capacities)
        case = self.case
        args = rate, case["deadline_ms"] * 10, case["tail_ms"] * 10
        if len(rate) == 2:
            return self.formal.menu(*args, True, case["plant"].split("-")[-1], True, capacities)
        return self.four.menu(*args, case["profile"], True, capacities)

    def replay(self, function, jobs, mode, horizon, entry):
        if self.options.reuse:
            return super().replay(function, jobs, mode, horizon, entry)
        return function(jobs, mode, horizon, entry)


def costs(observations, count, width, warm, cert_times, tune_times, options):
    if options.estimate == "boundary":
        return 0., 0.
    history = observations if options.estimate == "observed" else ObservedCost()
    cert, tune = history.estimate(count, width, warm)
    if cert_times:
        cert = max(cert_times[1:] or ([cert_times[0]] if warm else [cert]))
    if tune_times:
        tune = max(tune_times[1:] or tune_times)
    elif history.tune_rate is None:
        tune = 4 * cert + (0. if warm else options.cold_specialization_s)
    return cert, tune


def solve(case, formal, four, trace, arm, stop, warm, observations):
    options = OPTIONS[arm]
    fixed_protection = options.preserve_fixed and stop == float("inf")
    x, cm = formal.x, formal.x.cm
    plant, entry, initial, history, jobs, horizon = formal.setup(case)
    if history["entry_peak"] > case["limit_C"] + 1e-8:
        history = dict(history, safe=False)
    rec = dict(case=case, jobs=jobs, jobs_hash=x.schedule_hash(jobs), H_ticks=horizon, history=history,
               entry=entry, initial_rise_K=initial, methods={}, plans={}, certificates={})
    if not history["safe"]:
        return rec
    generation = Search(case, formal, four, trace, jobs, horizon, entry, plant, initial, options=options)
    pool = generation.full(False, stop)
    decisions = [dict(action="pool", t=trace.now(), candidates=len(pool), checks=generation.used_checks)]
    if options.order == "complementary" and not fixed_protection:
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
        cross = [int(np.sum((jobs[:, 0] < boundary) & (plan[:, 2] + 2 > boundary)))
                 for boundary in generation.boundaries]
        cert = dict(value, reference_J=ledger[2], switches=ledger[3], mapping=mapping, cross=sum(cross),
                    cross_per_boundary=cross, slack_ms=float(min(jobs[:, 2] - plan[:, 2] - 2) / 10))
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
        cert_times.append(perf_counter() - start)
        seeds.append((candidate, cert, ledger, trajectory, cert["J"] - saving))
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
                              estimate_s=estimated, left_s=None if stop == float("inf") else stop - begun))
        if options.reuse:
            trace.counts["certificate_trace_reused"] += 1
        else:
            ledger = cm.ledger(jobs, candidate.plan, horizon, entry)
            checked, trajectory = cm.evaluate(case["plant"], ledger, initial)
            assert abs(checked["J"] - cert["J"]) <= 1e-7
        result = x.retime(jobs, candidate.plan, horizon, entry, ledger, trajectory * plant.beta)
        assert np.array_equal(result[:, 0] >= 8, candidate.plan[:, 0] >= 8)
        certify(result, label, candidate.key)
        today = perf_counter() - begun
        tune_times.append(today)
        decisions[-1]["actual_s"] = today

    trigger = 0 if fixed_protection else options.trigger
    priced_slots = 0 if fixed_protection else options.priced_slots
    while perf_counter() < stop:
        left = stop - perf_counter()
        cert_est, tune_est = costs(observations, count, width, warm, cert_times, tune_times, options)
        may_cert = bool(pool) and len(seeds) < 20
        early = trigger > 0 and slots == 0 and len(seeds) >= trigger and may_cert
        lane = "priced" if slots < priced_slots else "legacy"
        item = nominee(lane) if slots < 4 else None
        if item is None and lane == "legacy" and 0 < priced_slots < 4 and slots < 4:
            lane, item = "priced", nominee("priced")
        near_end = left < cert_est + tune_est
        # Keep the deferred control at the end of construction, even under pressure.
        if item is not None and left >= tune_est and (early or not may_cert or (trigger and near_end)):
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
        observations.tune_rate = max(tune_times[1:] or tune_times) / (count * width)
    trace.stats.update(decisions=decisions, realized_checks=generation.used_checks, seeds=len(seeds),
                       seed_maps=len({s[0].mapping for s in seeds}), tuning=slots, stop_reason=reason,
                       unused_candidates=len(pool))
    winner = trace.best[1] if trace.best else None
    rec["methods"]["Proposed"] = dict(winner=winner, certs=len(rec["certificates"]),
                                      screen_attempts=generation.used_checks, seeds=len(seeds), tuning=slots,
                                      timeout=perf_counter() >= stop)
    return rec
