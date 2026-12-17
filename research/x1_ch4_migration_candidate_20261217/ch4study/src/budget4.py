"""X1, simplified Chapter 3 candidates and Chapter 4 budget policies.
The action loop and rank criteria follow policy5.py at 7e2acb94.
"""
from collections import Counter
from types import SimpleNamespace
from hashlib import sha256
from time import perf_counter
import numpy as np
import formal, local
from table_policy import TablePolicy
from compact4 import compact
from pricing import MappingCost, Candidate, priority, Options, costs, ObservedCost, replace

BASE = Options(preserve_fixed=True,estimate='current')
PLAIN = replace(BASE, order='native',priced_slots=0)
ARMS = dict(full=BASE, legacy_wait=replace(PLAIN,trigger=21), legacy_early=PLAIN,
            complement_wait=replace(BASE,trigger=21), protected_current=BASE,
            order_only=replace(BASE,priced_slots=0), slot_only=replace(BASE,order='native'),
            zero_price=replace(BASE,price_capacity=False))

def digest(menus,modes):
    h=sha256()
    for menu,stage in zip(menus,modes):
        h.update(len(menu).to_bytes(4,'little'))
        for q in menu:
            for v in (q,stage[q]):
                h.update(np.asarray(v,dtype='<i8').tobytes())
    return h.hexdigest()


def generate(case, prepare_index, jobs, horizon, entry, plant, initial, options, stop, trace):
    x=formal.x
    width=case["scene_s"]*10000
    rates=list(map(tuple,case["counts"]))
    boundaries=np.arange(1,len(rates))*width
    generation=SimpleNamespace(width=width,rates=rates,boundaries=boundaries,used_checks=0)
    menus=[]; stages=[]; cache={}
    for n,js in zip(rates,np.split(jobs,np.searchsorted(jobs[:,0],boundaries))):
        if perf_counter()>=stop:
            return generation,[],None
        if n not in cache:
            cache[n]=local.exact_menu(n,case["deadline_ms"]*10,case["tail_ms"]*10)
        choices=cache[n]; ix=prepare_index(js)
        stage={q:local.modes(js,ix,q) for q in choices}
        if len(rates)>2:
            distinct={}
            for q in choices:
                distinct.setdefault((q[:2+len(n)],stage[q].tobytes()),q)
            choices=tuple(distinct.values())
        menus.append(choices); stages.append(stage)
    if stop==float("inf"):
        trace.stats['local_hash']=digest(menus,stages)
    trace.stats["menus_s"]=trace.now()
    policy=TablePolicy()
    try:
        selected,meta=policy.map_candidates(menus,stages,jobs,horizon,entry,plant,initial,case,20,stop)
    except TimeoutError:
        trace.stats["pool_timeout"]=True
        return generation,[],policy
    generation.used_checks=meta['screen_attempts']
    trace.stats['screened']=meta['screened']
    scorer=(MappingCost(case,plant,initial,jobs,x.px)
            if stop!=float('inf') and (options.priced_slots or options.order=='complementary') else None)
    seen={}; forecasts={}
    for row in selected:
        if perf_counter()>=stop:break
        plan=row['plan']; key=x.schedule_hash(plan)
        if key in seen:continue
        bits=plan[:,0]>=8
        mapping=sha256(bits.tobytes()).hexdigest()
        if mapping not in forecasts:
            forecasts[mapping]=scorer.score(bits,price_capacity=options.price_capacity) if scorer else 0.
        seen[key]=Candidate(plan,key,mapping,forecasts[mapping],row['path'])
    trace.stats['pool_keys']=list(seen)
    return generation,list(seen.values()),policy


class Trace:
    def __init__(self,started):
        self.started=started; self.stats={}; self.counts=Counter()
        self.best=None; self.events=[]; self.tuned=[]
    def now(self):
        return perf_counter()-self.started
    def mark(self,key,stage,origin,cert,plan):
        self.events.append(dict(id=key,stage=stage,t=self.now()))
        if cert["safe"]:
            row=(cert["J"],key)
            if self.best is None or row<self.best:self.best=row


def solve(case,methods,menu_builder,*,arm,budget_ms,started,**kwargs):
    trace=Trace(started)
    stop=started+budget_ms/1000 if budget_ms else float("inf")
    warm=True
    observations=ObservedCost()
    assert (arm=='full')==(budget_ms==0)
    options = ARMS[arm]
    fixed_protection = options.preserve_fixed and stop == float("inf")
    x, cm = formal.x, formal.x.cm
    plant, entry, initial, history, jobs, horizon = kwargs.get('prepare',formal.setup)(case)
    if history["entry_peak"] > case["limit_C"] + 1e-8:
        history = dict(history, safe=False)
    rec = dict(case=case, jobs=jobs, jobs_hash=x.schedule_hash(jobs), H_ticks=horizon, history=history,
               entry=entry, initial_rise_K=initial, methods={}, plans={}, certificates={})
    if not history["safe"]:
        return rec
    generation,pool,policy=generate(case,kwargs.get('index',x.release_index),jobs,horizon,entry,
                                    plant,initial,options,stop,trace)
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
        result = compact(jobs, candidate.plan, horizon, entry, ledger, trajectory * plant.beta)
        assert np.array_equal(result[:, 0] >= 8, candidate.plan[:, 0] >= 8)
        trace.tuned.append(x.schedule_hash(result))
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
    rec['methods']['Proposed'].update(trace.stats,events=trace.events,counts=dict(trace.counts),
          seeds_for_joint=[a["key"] for a in decisions if a.get("lane")],
          joint_results=trace.tuned)
    return rec
