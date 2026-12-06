"""Low-cost quota prefix, progressive expansion and early-DVFS X1 pilot."""
import itertools
from time import perf_counter

import evaluate
import numpy as np

from mapping_diversity import policy
from mapspace.search import products


def cheap_menu(c, jobs, index, horizon, formal, four, size):
    """One capacity slice, both quota extrema, first legal phase by fixed order."""
    x = formal.x
    rows = []
    # Local timing only selects recipes. Delivery uses live clocks and the full job stream.
    local_entry = np.array([0, 8])
    for gpu, dla in itertools.product(range(8), range(8, 12)):
        box = x.deadline_box(jobs, gpu, dla, x.px.dur)
        if box is None:
            continue
        if size == 2:
            options = x.quotas(c, gpu, dla, True, box[:2], (10000,), endpoints=True)
            phases = ((0, 0), (c[0]//2, c[1]//2), (0, c[1]//2), (c[0]//2, 0))
        else:
            options = four.integer_pool(c, gpu, dla, box[:2], (10000,))
            a, b, d, e = (v//2 for v in c)
            phases = ((0, 0, 0, 0), (a, b, d, e), (0, b, 0, e), (a, 0, d, 0))
        for quota in sorted(options):
            for phase in dict.fromkeys(phases):
                recipe = (gpu, dla, *quota, *phase, *c)
                modes = x.assignment(jobs, index, recipe)
                if np.any(x.px.dur[jobs[:, 1], modes] > box[2]):
                    continue
                _, ok = x.cm.replay(jobs, modes, horizon, local_entry)
                if ok:
                    rows.append(recipe)
                    break
    return tuple(sorted(rows))


def solve_case(case, formal, four, search, trace, arm, stop):
    x = formal.x
    cm = x.cm
    plant, entry, initial, history, jobs, horizon = formal.setup(case)
    if history["entry_peak"] > case.get("limit_C", 80) + 1e-8:
        history = dict(history, safe=False)
    rec = dict(case=case, jobs=jobs, jobs_hash=x.schedule_hash(jobs), H_ticks=horizon,
               history=history, entry=entry, initial_rise_K=initial,
               methods={}, plans={}, certificates={})
    if not history["safe"]:
        return rec

    rates = list(map(tuple, case["counts"]))
    size = len(rates[0])
    seconds = case["scene_s"]
    width = seconds * 10000
    sections = np.split(jobs, np.searchsorted(jobs[:, 0], width * np.arange(1, len(rates))))
    indexes = [x.release_index(part) for part in sections]
    thermal = plant.beta * np.repeat(initial[1:3], [8, 4])
    boundaries = np.arange(1, len(rates)) * width
    full_limit = search.PROFILE["max_checks"]
    seeds = []
    refined = set()
    processed = set()
    traces = {}
    checks = 0

    def certify(plan, phase, origin):
        if perf_counter() >= stop:
            return
        key = x.schedule_hash(plan)
        if key in rec["certificates"]:
            return
        cm.validate(jobs, plan, horizon, entry)
        ledger = cm.ledger(jobs, plan, horizon, entry)
        evaluation, temperature = cm.evaluate(case["plant"], ledger, initial)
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
            traces[key] = ledger, temperature
            seeds.append(key)

    def refine(phase, slots):
        certs = rec["certificates"]
        eligible = [k for k in seeds if certs[k]["mapping"] not in refined]
        safe = [k for k in eligible if certs[k]["safe"]]
        if safe:
            order = sorted(safe, key=lambda k: (
                certs[k]["J"] - policy.potential(jobs, rec["plans"][k], width, len(rates), thermal, x.px), k))
        elif not any(certs[k]["safe"] for k in seeds):
            order = sorted(eligible, key=lambda k: (certs[k]["peak"], certs[k]["J"], k))
        else:
            order = []
        before = len(refined)
        for key in order:
            if len(refined) >= min(4, before + slots) or perf_counter() >= stop:
                break
            mapping = certs[key]["mapping"]
            if mapping in refined:
                continue
            refined.add(mapping)
            ledger, temperature = traces[key]
            plan = x.retime(jobs, rec["plans"][key], horizon, entry, ledger, temperature * plant.beta)
            certify(plan, phase, key)

    def local(c):
        if size == 2:
            one, end = formal.workload([c], 1, 10*case["deadline_ms"], 10*case["tail_ms"])
        else:
            one, end = four.workload([c], 1, 10*case["deadline_ms"], 10*case["tail_ms"])
        return cheap_menu(c, one, x.release_index(one), end, formal, four, size)

    def modes_for(menus):
        return [{q: x.assignment(part, i, q) for q in menu}
                for part, i, menu in zip(sections, indexes, menus)]

    start = perf_counter()
    low = {c: trace.timed("cheap_menu", local)(c) for c in dict.fromkeys(rates) if perf_counter() < stop}
    if all(c in low for c in rates):
        menus = [low[c] for c in rates]
        modes = modes_for(menus)
        groups = []
        for menu in menus:
            values = []
            for q in menu:
                p, b = evaluate.average(q)
                estimate = seconds * (sum(p) + .3 + plant.beta * (b @ initial))
                values.append((estimate, q))
            groups.append(sorted(values))
        for path in products(groups, [1]*len(rates)):
            if checks >= 32 or len(seeds) >= 4 or perf_counter() >= stop:
                break
            choices = tuple(group[i][1] for group, i in zip(groups, path))
            mode = np.concatenate([m[q] for m, q in zip(modes, choices)])
            signature = mode.tobytes()
            if signature in processed:
                continue
            processed.add(signature)
            checks += 1
            plan, ok = cm.replay(jobs, mode, horizon, entry)
            if ok:
                certify(plan, "cheap_seed", choices)
            if arm == "early" and not refined and len(seeds) >= 2 and any(rec["certificates"][k]["safe"] for k in seeds):
                refine("early_tune", 1)
    if arm == "early" and not refined:
        refine("early_tune", 1)
    trace.stats["cheap_checks"] = checks
    trace.stats["cheap_seeds"] = len(seeds)
    trace.stats["cheap_end_s"] = trace.now()
    trace.stats["cheap_phase_s"] = perf_counter() - start

    if arm != "cheap" and perf_counter() < stop:
        capacities = tuple(search.PROFILE["capacities_ticks"])
        if size == 2:
            menus = [formal.menu(c, 10*case["deadline_ms"], 10*case["tail_ms"], True,
                                 case["plant"].split("-")[-1], True, capacities) for c in rates]
        else:
            menus = [four.menu(c, 10*case["deadline_ms"], 10*case["tail_ms"], case["profile"],
                               True, capacities) for c in rates]
        modes = modes_for(menus)
        if len(rates) > 2:
            for i, menu in enumerate(menus):
                unique = {}
                for q in menu:
                    unique.setdefault((q[:2+size], modes[i][q].tobytes()), q)
                menus[i] = tuple(unique.values())

        active, route = search.compact_policy(rates, frozen=True)
        trace.stats.update(route)
        remaining = full_limit - checks
        if hasattr(active, "map_candidates") and perf_counter() < stop:
            active.max_checks = remaining
            selected, meta = active.map_candidates(menus, modes, jobs, horizon, entry, plant, initial,
                                                   case, 20, stop)
            checks += meta["screen_attempts"]
        elif perf_counter() < stop:
            if len(menus) == 2:
                paths, meta = formal.rank_pairs(menus, plant, initial, seconds, "Proposed")
            else:
                ranked, meta = formal_rank(menus, plant, initial, seconds)
                paths = ranked.iter_until(stop)
            pool, attempts = policy.screen(paths, menus, modes, jobs, horizon, entry, cm.replay,
                                            stop, max_checks=remaining)
            checks += attempts
            selected = pool
            # Reserve a route for distinct mappings before consuming same-map frequency variants.
            selected = policy.choose(pool, "unique", min(20, len(pool))) + selected
            meta.update(screened=len(pool), screened_maps=len({v["bits"] for v in pool}))
        else:
            selected, meta = [], {}
        trace.stats.update(meta)
        for v in selected:
            if len(seeds) >= 20 or perf_counter() >= stop:
                break
            certify(v["plan"], "expanded_seed", v["path"])

    refine("late_tune", 4)
    winner = None if trace.best is None else trace.best[1]
    rec["methods"]["Proposed"] = dict(winner=winner, certs=len(rec["certificates"]),
                                      screen_attempts=checks, seeds=len(seeds), tuning=len(refined),
                                      timeout=perf_counter() >= stop)
    return rec


def formal_rank(menus, plant, initial, seconds):
    # Dynamic import preserves the worker's timing wrapper.
    from multirank import rank_scenes
    return rank_scenes(menus, plant, initial, seconds, "Proposed")

