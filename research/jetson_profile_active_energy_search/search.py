"""Paired candidate generation on the frozen Xavier event model."""

import argparse
import csv
from dataclasses import dataclass
from functools import lru_cache
import gzip
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
import sys
import time

import numpy as np
from scipy.optimize import linprog


HERE = Path(__file__).resolve().parent
REG = json.loads((HERE / 'REGISTRATION.json').read_text())
CAP = REG['run_cpu_cap_s']
WIDTH = REG['beam']
CPU = time.process_time


def dump(path, obj):
    path = Path(path)
    def convert(value):
        return value.tolist() if isinstance(value, np.ndarray) else value.item()
    options = {'allow_nan': False, 'default': convert}
    if path.suffix == '.gz':
        data = json.dumps(obj, separators=(',', ':'), **options).encode()
        path.write_bytes(gzip.compress(data, mtime=0))
    else:
        path.write_text(json.dumps(obj, indent=2, **options) + '\n', encoding='utf-8', newline='\n')


def csv_out(path, rows):
    with Path(path).open('w', encoding='utf-8', newline='') as target:
        writer = csv.DictWriter(target, dict.fromkeys(k for row in rows for k in row), lineterminator='\n')
        writer.writeheader()
        writer.writerows(rows)


def hash_file(path):
    return sha256(path.read_bytes().replace(b'\r\n', b'\n')).hexdigest()


def verify_inputs():
    expected = B.read('frozen_inputs.json')
    for name, digest in expected.items():
        if name.startswith('previous/'):
            path = B.PRIOR / name.split('/', 1)[1]
        else:
            path = (B.H.HERE if name == 'histories.json' else B.H.SOURCE) / name
        assert hash_file(path) == digest, name
    local = {name: hash_file(HERE / name) for name in ('REGISTRATION.json', 'PROFILE_zh.md', 'search.py')}
    for name, folder in [('base.py', B.HERE), ('dp.py', B.HERE), ('proposals.py', B.HERE),
                         ('common.py', B.H.HERE), ('five_family.py', B.H.SOURCE), ('thermal.py', B.H.SOURCE)]:
        expected[name] = hash_file(folder / name)
    assert tuple(R.E['gpu_MHz']) == (900, 1377) and R.TICK == 0.0001 and R.DEADLINE == 350
    assert R.SWITCH == 5 and abs(R.SWITCH_J - .000375) < 1e-12
    return expected, local


def action(quota, route):
    return tuple(map(int, quota)), tuple((int(f), int(n)) for f, n in B.runs(route))


def fingerprint(recipe):
    return sha256(repr(recipe).encode('ascii')).hexdigest()[:24]


def lower_bound(rate):
    """Dual feasible lower bound dropping thermal, switching and queue constraints."""
    mat = np.array([C.DEMAND_A, C.TOTAL])
    rhs = np.array([rate // 2, rate])
    power = C.Q.sum(axis=0)
    lp = linprog(power, A_ub=C.RESOURCE, b_ub=np.ones(4), A_eq=mat, b_eq=rhs, method='highs')
    assert lp.success
    y = np.minimum(0, lp.ineqlin.marginals)
    z = lp.eqlin.marginals.copy()
    z[1] += min(0., float(min(power - y @ C.RESOURCE - z @ mat))) - 1e-12
    slack = min(power - y @ C.RESOURCE - z @ mat)
    assert slack > 0
    return float(y.sum() + z @ rhs + C.BASE.sum() + R.E['external_W']), [y.tolist(), z.tolist(), float(slack)]


def load_score(plan):
    counts = B.route_counts(plan)
    duty = C.RESOURCE @ counts
    return float(np.max(duty) + .05 * duty @ duty)


@dataclass(frozen=True)
class Case:
    name: str
    model: str
    history: str
    rates: tuple
    period: int
    initial: int
    start: tuple


def cases(histories):
    for model, rate in REG['models_and_high_rates'].items():
        layouts = [('steady', REG['history_periodic'], (rate,), REG['periodic_seconds'])]
        if model.endswith('_B'):
            lo, hi = [REG['low_rate']] * 8, [rate] * 8
            layouts += [('low_high', REG['history_finite'], tuple(lo + hi), 0),
                        ('high_low', REG['history_finite'], tuple(hi + lo), 0)]
        for tag, label, rates, period in layouts:
            h = histories[model][label]
            assert h['admitted'] and h['drained']
            yield Case(model + '-' + tag, model, label, rates, period, h['clock'],
                       tuple(np.asarray(h['temperature_C']) - R.TEMP))


def components(rates):
    changes = [0] + [i for i in range(1, len(rates)) if rates[i] != rates[i-1]] + [len(rates)]
    return [tuple(range(i, j)) for i, j in zip(changes, changes[1:])]


def score_op(cycle, state):
    return cycle.op @ state


def interval(physics, cycle, x):
    ending, lo, hi, heat, residual, *_ = physics.walk(cycle.plan.events, x)
    actual = score_op(cycle, np.r_[x, 0., 1.])
    assert residual < 1e-7 and np.max(abs(actual[:8] - ending)) < 1e-7
    assert abs(actual[8] - heat - R.E['external_W']) < 1e-7
    return lo, hi


def join(bounds):
    return np.max([b[0] for b in bounds], axis=0), np.max([b[1] for b in bounds], axis=0)


def periodic_proof(p, entry, steady, start, fixed):
    first = interval(p, entry, start)
    limit = interval(p, steady, fixed)
    if R.classify(*first) != 'safe' or R.classify(*limit) != 'safe':
        return join([first, limit])
    a = steady.op[:8, :8]
    arrival = score_op(entry, np.r_[start, 0., 1.])[:8]
    direction = np.linalg.solve(np.eye(8) - a, np.ones(8))
    assert direction.min() > 0

    def invariant(state):
        scale = max(1e-10, max((state - fixed + 1e-9) / direction))
        box = fixed + scale * direction
        assert np.all(a @ box + steady.op[:8, 9] <= box + 1e-10)
        return interval(p, steady, box)

    tail = invariant(arrival)
    if R.classify(*tail) == 'safe':
        return join([first, (limit[0], tail[1])])
    # Refine positive envelopes over the actual transient. A hot upper
    # envelope alone gives no proof that any executed interval is hot.
    checks = [first, limit]
    for windows in (8, 32, 128, 431):
        starts = [arrival]
        for _ in range(windows - 1):
            starts.append(a @ starts[-1] + steady.op[:8, 9])
        upper = interval(p, steady, np.max(starts, axis=0) + 1e-9)
        last = interval(p, steady, starts[-1])
        checks.append((last[0], upper[1]))
        arrival = a @ starts[-1] + steady.op[:8, 9]
        tail = invariant(arrival)
        if R.classify(*join(checks)) != 'safe' or R.classify(*tail) == 'safe':
            break
    return join(checks + [(limit[0], tail[1])])


class Evaluator:
    def __init__(self, case, physics):
        self.case, self.p = case, physics
        self.window = lru_cache(maxsize=336)(self._window)
        self.bounds = lru_cache(maxsize=512)(self._bounds)
        self.average = lru_cache(maxsize=336)(self._average)
        h = .025
        self.transition = (physics.vectors[0] * np.exp(-physics.mode[0] * h)) @ physics.inverse[0]
        self.area = (np.eye(8) - self.transition) @ physics.dc[0]

    def _window(self, rate, key, initial):
        quota, route = key
        plan = B.build(rate, (quota,), (B.expand(route),), initial)
        if plan is None:
            return None
        return C.Cycle(self.p, plan), load_score(plan), B.ref_j(plan)

    def _bounds(self, rate, key, initial, x):
        return interval(self.p, self.window(rate, key, initial)[0], np.array(x))

    def _average(self, rate, key, initial):
        plan = self.window(rate, key, initial)[0].plan
        ticks, watts, group = plan.events
        energy = np.column_stack([watts, self.p.beta[group]])
        area = np.vstack([np.zeros(9), np.cumsum(np.diff(ticks)[:, None] * energy, axis=0)])
        at = np.arange(0, R.W + 1, 250)
        which = np.searchsorted(ticks, at, side='right').clip(1, len(ticks) - 1) - 1
        area_at = area[which] + (at - ticks[which])[:, None] * energy[which]
        return np.diff(area_at, axis=0) / 250

    def thermal_hint(self, segments):
        peak = -np.inf
        for rate, key, clock, x in segments:
            state = np.array(x)
            power = self.average(rate, key, clock)
            mode_peaks = [np.max(state[B.NODES])]
            for load in power:
                heat = load[:8].copy()
                heat[1] += load[8] * state[1]
                state = self.transition @ state + self.area @ heat
                mode_peaks.append(np.max(state[B.NODES]))
            peak = max(peak, max(mode_peaks))
        return float(peak + R.TEMP)

    def evaluate(self, recipe, thermal):
        case = self.case
        clock = case.initial
        x = np.r_[case.start, 0., 1.]
        segments = []
        duties, refs, slacks, hashes = [], [], [], []
        for rate, key in zip(case.rates, recipe, strict=True):
            result = self.window(rate, key, clock)
            if result is None:
                return {'status': 'timing', 'first_bad_window': len(segments)}
            cycle, duty, ref = result
            segments.append((rate, key, clock, tuple(x[:8])))
            duties.append(duty)
            refs.append(ref)
            slacks.append(cycle.plan.slack)
            hashes.append(cycle.plan.digest)
            x = score_op(cycle, x)
            clock = cycle.plan.timing[3]
        period = None
        if case.period:
            result = self.window(case.rates[0], recipe[0], clock)
            if result is None:
                return {'status': 'timing', 'first_bad_window': 1}
            period, duty, ref = result
            assert period.plan.timing[3] == clock
            x = np.linalg.matrix_power(period.op, case.period - 1) @ x
            refs.append((case.period - 1) * ref)
            slacks.append(period.plan.slack)
            hashes.append(period.plan.digest)
            fixed = np.linalg.solve(np.eye(8) - period.op[:8, :8], period.op[:8, 9])
        now = CPU()
        guidance_segments = segments if period is None else segments + [(case.rates[0], recipe[0], clock, fixed)]
        risk = self.thermal_hint(guidance_segments) if thermal else max(duties) + .02 * np.mean(duties)
        guide_s = CPU() - now
        now = CPU()
        if period is None:
            lo, hi = join([self.bounds(*s) for s in segments])
        else:
            lo, hi = periodic_proof(self.p, cycle, period, np.array(case.start), fixed)
        cert_s = CPU() - now
        return {'status': R.classify(lo, hi), 'J': float(x[8]), 'reference_J': sum(refs),
                'risk': float(risk), 'guide_cpu_s': guide_s, 'cert_cpu_s': cert_s,
                'peak_lo_C': max(lo[B.NODES]), 'peak_hi_C': max(hi[B.NODES]),
                'slack_ticks': min(slacks), 'plan_hashes': hashes}


def dp_action(rate, quota, incoming, reserve):
    job, who, _ = mapping(rate, quota)
    f, _ = run_original(job, who, incoming, reserve)
    return action(quota, f) if len(f) else None


def initial_windows(evaluator, rate):
    n = rate // 2
    # Compare reference cost, deadline legality and load only. Quotas are
    # nominated from the count problem without reading historical witnesses.
    quotas, gpu, high = allocations(rate, R.W)
    counts = np.column_stack([gpu[:, 0]-high[:, 0], high[:, 0], quotas[:, 0],
                              gpu[:, 1]-high[:, 1], high[:, 1], quotas[:, 1]])
    cost = counts @ C.Q.sum(axis=0)
    top = [tuple(map(int, quotas[i])) for i in np.argsort(cost, kind='stable')[:5]]
    for freq in (0, 1):
        q, _, energy, _, delay, tail = C.candidates((n, n), {}, freq)
        eligible = np.flatnonzero((delay <= R.DEADLINE) & (tail <= R.W))
        if eligible.size:
            top.extend(tuple(map(int, q[i])) for i in eligible[np.argsort(energy[eligible])[:2]])
    items = {}
    for quota in dict.fromkeys(top):
        size = rate - sum(quota)
        keys = [action(quota, np.full(size, f)) for f in (0, 1)]
        keys += [dp_action(rate, quota, clock, reserve) for clock, reserve in product((0, 1), (0, PRE_RESERVE))]
        for key in dict.fromkeys(keys):
            if key is None or not key[1]:
                continue
            closed = evaluator.window(rate, key, key[1][-1][0])
            entry = evaluator.window(rate, key, evaluator.case.initial)
            if closed and entry:
                items[key] = closed[2]
    best = sorted(items, key=lambda a: (items[a], a))
    # Reserve two slots for different reference-energy mapping quotas.
    menu = best[:2]
    for key in best[2:]:
        if key[0] not in {a[0] for a in menu}:
            menu.append(key)
        if len(menu) == 4:
            break
    if not menu:
        raise ValueError(f'No common legal start at {rate}')
    return menu


def initial_recipes(evaluator):
    rates = evaluator.case.rates
    menus = {rate: initial_windows(evaluator, rate) for rate in sorted(set(rates))}
    groups = components(rates)
    for choices in product(*(menus[rates[g[0]]] for g in groups)):
        yield tuple(key for g, key in zip(groups, choices, strict=True) for _ in g)


def mutation(recipe, rates, seed, layer, parent, index):
    entropy = [seed, layer, int(parent[:8], 16), index]
    rng = np.random.default_rng(entropy)
    w = int(rng.integers(len(recipe)))
    # Exercise whole-phase and local-window actions with the same rule.
    group = next(g for g in components(rates) if w in g) if index in (0, 3, 6) else (w,)
    quota, code = recipe[w]
    route = B.expand(code)
    operation = ('quota', 'shift', 'split', 'merge', 'flip', 'dp', 'coordinate', 'swap')[index]
    high = np.flatnonzero(route)
    if operation == 'quota':
        q = np.array(quota)
        dim = int(rng.integers(2))
        q[dim] = np.clip(q[dim] + rng.choice([-3, -2, -1, 1, 2, 3]), 0, rates[w] // 2)
        quota = tuple(map(int, q))
        count = rates[w] - sum(quota)
        if count == 0:
            return recipe, operation, group
        route = route[(np.arange(count) * len(route)) // count]
    elif operation == 'shift':
        route = np.roll(route, rng.choice([-7, -3, -1, 1, 3, 7]))
    elif operation in ('split', 'merge') and 1 < len(high) < len(route):
        blocks = len(code[::2])
        blocks = min(len(high), len(route) - len(high), max(1, blocks + (1 if operation == 'split' else -1)))
        candidate = grouped(len(route), len(high), blocks, rng.choice([.05, .25, .5, .75, .95]))
        if candidate is not None:
            route = candidate
    elif operation == 'flip':
        j = int(rng.integers(len(route)))
        route[j:j+int(rng.integers(1, 4))] ^= 1
    elif operation == 'dp':
        candidate = dp_action(rates[w], quota, int(rng.integers(2)), int(rng.choice([0, PRE_RESERVE])))
        if candidate is not None:
            route = B.expand(candidate[1])
    elif operation == 'coordinate':
        # Different starts within one phase can inherit different ending clocks.
        route = np.roll(route, int(rng.choice([-13, -5, 5, 13])))
    elif operation == 'swap':
        a, b = rng.choice(len(route), size=2, replace=False)
        route[a], route[b] = route[b], route[a]
    chosen = action(quota, route)
    out = list(recipe)
    for j in group:
        out[j] = chosen if operation != 'coordinate' or j % 2 == w % 2 else out[j]
    return tuple(out), operation, group


def solve(case, physics, seed, thermal, start_cpu, start_wall, target):
    evaluator = Evaluator(case, physics)
    recipes, events, checkpoint = {}, [], []
    window_catalog = {}
    best = None
    safety_time, target_time = None, None
    decision_s = 0.
    maximum_op = .08
    initial_ids = []

    def visit(recipe, parent, layer, operation, group, begin):
        nonlocal best, safety_time, target_time, maximum_op
        fid = fingerprint(recipe)
        base = {'id': fid, 'parent': parent, 'layer': layer, 'op': operation, 'windows': group}
        if fid in recipes:
            events.append(base | {'status': 'duplicate', 'reason': 'already_evaluated',
                                  'cpu_s': CPU() - start_cpu, 'candidate_cpu_s': CPU() - begin})
            return
        recipes[fid] = recipe
        for key in recipe:
            window_catalog[fingerprint(key)] = key
        base['recipe'] = [fingerprint(key) for key in recipe]
        value = evaluator.evaluate(recipe, thermal)
        cost = CPU() - begin
        maximum_op = max(maximum_op, cost)
        row = base | value | {'cpu_s': CPU() - start_cpu, 'wall_s': time.perf_counter() - start_wall,
                              'candidate_cpu_s': cost, 'reason': 'timing_illegal' if value['status'] == 'timing' else 'eligible'}
        events.append(row)
        if row['status'] == 'safe':
            if safety_time is None:
                safety_time = row['cpu_s']
            if target_time is None and row['J'] <= target:
                target_time = row['cpu_s']
            if best is None or row['J'] < best['J']:
                best = row
                checkpoint.append([row['cpu_s'], row['wall_s'], row['J'], fid])

    t = CPU()
    init = list(initial_recipes(evaluator))
    initial_generation_cpu_s = CPU() - t
    for recipe in init:
        if CPU() - start_cpu + maximum_op >= CAP:
            break
        initial_ids.append(fingerprint(recipe))
        visit(recipe, None, 0, 'common_initial', (), CPU())
    stopped = 'layer_limit'
    layers = []
    for layer in range(1, REG['max_layers'] + 1):
        now = CPU()
        legal = [row for row in events if row.get('reason') == 'eligible' or 'J' in row]
        if not legal:
            stopped = 'no_legal_initial_candidate'
            break
        energy = sorted(legal, key=lambda r: (r['J'], r['id']))
        risk = sorted(legal, key=lambda r: (r['risk'], r['J'], r['id']))
        # Both methods use the same safe incumbent and energy slots.
        chosen = {} if best is None else {best['id']: 'safe_incumbent'}
        for row in energy:
            chosen.setdefault(row['id'], 'energy')
            if len(chosen) >= WIDTH // 2:
                break
        for row in risk:
            if len(chosen) >= WIDTH:
                break
            chosen.setdefault(row['id'], 'guide')
        decision_s += CPU() - now
        layers.append({'layer': layer, 'parents': chosen, 'eligible_not_selected': len(legal)-len(chosen)})
        for parent in chosen:
            for k in range(8):
                if CPU() - start_cpu + maximum_op + .08 >= CAP:
                    stopped = 'cpu_limit_guard'
                    break
                t = CPU()
                recipe, op, group = mutation(recipes[parent], case.rates, seed, layer, parent, k)
                visit(recipe, parent, layer, op, group, t)
            if stopped == 'cpu_limit_guard':
                break
        if stopped == 'cpu_limit_guard':
            break
    elapsed = CPU() - start_cpu
    assert elapsed <= CAP, ('run CPU limit exceeded', case.name, thermal, elapsed)
    out = {'case': case.name, 'seed': seed, 'method': 'Thermal-Search' if thermal else 'Energy-Search',
           'cpu_s': elapsed, 'wall_s': time.perf_counter()-start_wall, 'stop': stopped,
           'initial_ids': initial_ids, 'initial_generation_cpu_s': initial_generation_cpu_s,
           'guide_cpu_s': sum(v.get('guide_cpu_s', 0.) for v in events), 'retention_cpu_s': decision_s,
           'cert_cpu_s': sum(v.get('cert_cpu_s', 0.) for v in events),
           'first_safe_cpu_s': safety_time, 'target_cpu_s': target_time, 'target_J': target,
           'incumbents': checkpoint, 'best': best,
           'best_recipe': recipes[best['id']] if best else None, 'layers': layers,
           'windows': window_catalog, 'candidates': events}
    evaluator.window.cache_clear()
    evaluator.bounds.cache_clear()
    evaluator.average.cache_clear()
    return out


def archived_choices():
    entries = B.read('mixed_witnesses.json.gz')
    previous = B.read('fragments.json.gz')
    options = {}
    for model, rate in REG['models_and_high_rates'].items():
        items = sorted((v for v in entries if v['model'] == model and v['rate'] == rate
                        and v['seconds'] == 1 and v['status'] == 'safe'), key=lambda r: r['full_J'])
        options[model] = [action(v['quota'][0], B.expand(v['routes'][0])) for v in items]
        anchors = {v['rate']: v for v in previous['inputs']}
        paths = sorted((v for v in previous['paths'] if v['model'] == model and v['rate'] == rate
                        and v['proof']['status'] == 'safe'), key=lambda r: r['full_J'])
        for row in paths[:8]:
            info = anchors[rate]
            route = B.expand(info['base_runs'])
            route[info['left_index']:info['right_index']] = row['bits']
            options[model].append(action(info['quota'], route))
        options[model] = list(dict.fromkeys(options[model]))
    return options


def preflight(work, physics):
    options = archived_choices()
    receipts = []
    for case in work:
        ev = Evaluator(case, physics[case.model])
        # This independent feasibility check does not expose recipes to solve().
        low = initial_windows(ev, REG['low_rate'])[:2] if not case.period else [None]
        high = options[case.model]
        if not high:
            raise ValueError('Missing prior witness menu: ' + case.name)
        for lo, hi in product(low, high):
            recipe = tuple(lo if rate == REG['low_rate'] else hi for rate in case.rates)
            result = ev.evaluate(recipe, False)
            if result['status'] == 'safe':
                break
        receipts.append({'case': case.name, 'status': result['status'], 'recipe': recipe, **result})
        ev.window.cache_clear()
        ev.bounds.cache_clear()
    return receipts


def summarize(case, run, floor):
    base = {key: run[key] for key in ('case', 'method', 'seed', 'cpu_s', 'wall_s', 'stop',
                                    'guide_cpu_s', 'retention_cpu_s', 'cert_cpu_s',
                                    'initial_generation_cpu_s', 'first_safe_cpu_s', 'target_J', 'target_cpu_s')}
    best = run['best']
    if best:
        base |= {'safe_J': best['J'], 'lower_J': floor, 'gap_pct': 100*(best['J']/floor - 1),
                 'best_id': best['id'], 'peak_ub_C': best['peak_hi_C'], 'slack_ticks': best['slack_ticks']}
    else:
        base |= {'lower_J': floor}
    for status in ('duplicate', 'timing', 'hot', 'unresolved', 'safe'):
        base[status + '_count'] = sum(c['status'] == status for c in run['candidates'])
    for stamp in REG['milestones_cpu_s']:
        values = [row[2] for row in run['incumbents'] if row[0] <= stamp]
        base['safe_at_' + str(stamp) + 's'] = values[-1] if values else None
    base['jobs'] = sum(case.rates) * (case.period if case.period else 1)
    return base


def reprice(case, p, winner):
    ev = Evaluator(case, p)
    recipe = tuple((tuple(q), tuple(map(tuple, code))) for q, code in winner)
    result = ev.evaluate(recipe, False)
    assert result['status'] == 'safe'
    def check_whole(path, clock):
        windows = [B.demand(rate) for rate in case.rates]
        plan = B.H.make(windows, [(0, *q) for q, _ in path], clock,
                        [block for _, code in path for block in code])
        assert plan.events is not None
        return plan
    whole = check_whole(recipe, case.initial)
    first = B.H.numeric(p, whole, np.array(case.start))
    assert first['status'] == 'safe'
    if case.period:
        closed = check_whole(recipe, whole.timing[3])
        opening = B.period(p, whole)
        steady = B.period(p, closed)
        from verify import replay
        independent = replay(steady, opening, np.array(case.start), case.period)
        assert independent['finite_status'] == independent['tail_status'] == 'safe'
        checked_J = independent['energy_J']
    else:
        checked_J = first['energy_J']
    assert abs(checked_J - result['J']) < 1e-6
    # Apply one shared, cold/reference GPU DP pass to both final mappings.
    # Carry forward clocks, then validate the whole proposal and closed period.
    dp_recipe = []
    last = case.initial
    for rate, (q, code) in zip(case.rates, recipe, strict=True):
        trial = dp_action(rate, q, last, 0)
        if trial is None:
            dp_recipe = []
            break
        dp_recipe.append(trial)
        last = trial[1][-1][0]
    mapped = ev.evaluate(tuple(dp_recipe), False) if dp_recipe else {'status': 'dp_no_route'}
    ev.window.cache_clear()
    ev.bounds.cache_clear()
    return {'winner_J': checked_J, 'independent_full_schedule_sha': whole.digest,
            'same_mapping_dp_status': mapped['status'], 'same_mapping_dp_J': mapped.get('J'),
            'same_mapping_dp_safe_J': mapped.get('J') if mapped['status'] == 'safe' else None,
            'same_mapping_dp_recipe': dp_recipe, 'reprice_verified_peak_C': result['peak_hi_C']}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('research_root', type=Path)
    parser.add_argument('--output', type=Path, default=HERE)
    parser.add_argument('--earlier-cpu-s', type=float, default=0.)
    opts = parser.parse_args()
    t0, w0 = CPU(), time.perf_counter()
    global B, C, R, allocations, grouped, mapping, run_original, PRE_RESERVE
    sys.path.insert(0, str(opts.research_root.resolve() / 'jetson_mixed_frequency_capacity'))
    import base as B
    from proposals import allocations, grouped, mapping
    from dp import run_original, PRE_RESERVE
    C, R = B.C, B.R
    fingerprints, local = verify_inputs()
    models = B.H.read('five_family_models.json', B.H.SOURCE)['main']
    physics = {name: R.Physics(models[name]) for name in REG['models_and_high_rates']}
    histories = B.H.read('histories.json')
    work = list(cases(histories))
    assert len(work) == 10
    out = opts.output
    out.mkdir(parents=True, exist_ok=True)
    max_cpu = min(REG['shared_new_cpu_cap_s'], 7200 - REG['previous_cpu_upper_s']) - opts.earlier_cpu_s
    assert max_cpu > 0
    lower = {rate: lower_bound(rate) for rate in set(v for case in work for v in case.rates)}
    scenarios = []
    for case in work:
        scenario = dict(vars(case))
        jobs = R.jobs([B.demand(rate) for rate in case.rates])
        scenario['release_count'] = len(jobs.release)
        scenario['release_sha'] = B.recipe_hash((jobs.release, jobs.kind))
        scenario['lower_bound_J'] = sum(lower[rate][0] for rate in case.rates) * (case.period if case.period else 1)
        scenarios.append(scenario)
    dump(out/'cases.json', scenarios)
    archived = preflight(work, physics)
    dump(out/'preflight.json', archived)
    preflight_cpu = CPU() - t0
    print('preflight', round(preflight_cpu, 2), [(r['case'], r['status']) for r in archived], flush=True)
    assert preflight_cpu <= max_cpu - 1200, 'Insufficient budget for registered end-to-end maximum'
    all_runs = []
    ledgers = {case.name: [] for case in work}
    for seed in REG['seeds']:
        for case, scenario in zip(work, scenarios, strict=True):
            floor = scenario['lower_bound_J']
            pair = []
            for thermal in ([False, True] if seed % 2 == 0 else [True, False]):
                assert CPU() - t0 + CAP < max_cpu - 20
                trial = solve(case, physics[case.model], seed, thermal, CPU(), time.perf_counter(),
                              floor * REG['quality_target_multiplier'])
                pair.append(trial)
                print(case.name, seed, trial['method'], round(trial['cpu_s'], 2),
                      trial['best']['J'] if trial['best'] else None, len(trial['candidates']), flush=True)
            assert pair[0]['initial_ids'] == pair[1]['initial_ids']
            common = [{r['id']: (r.get('J'), r['status']) for r in v['candidates'] if r['layer'] == 0} for v in pair]
            assert common[0] == common[1]
            summaries = [summarize(case, trial, floor) for trial in pair]
            a, b = sorted(summaries, key=lambda v:v['method'])
            if 'safe_J' in a and 'safe_J' in b:
                b['saving_pct'] = 100 * (1-b['safe_J']/a['safe_J'])
            all_runs.extend(summaries)
            ledgers[case.name].extend(pair)
            dump(out/(case.name + '.json.gz'), ledgers[case.name])
            csv_out(out/'results.csv', all_runs)
    elapsed = CPU()-t0
    assert elapsed < max_cpu
    paired, repriced = [], []
    for case in work:
        for seed in REG['seeds']:
            a, b = sorted((v for v in ledgers[case.name] if v['seed']==seed), key=lambda v:v['method'])
            added = [{v['id'] for v in z['candidates'] if v['layer'] > 0 and v['status']!='duplicate'} for z in (a,b)]
            paired.append({'case': case.name, 'seed': seed, 'energy_unique': len(added[0]),
                           'thermal_unique': len(added[1]), 'intersection': len(added[0]&added[1]),
                           'energy_exclusive': len(added[0]-added[1]), 'thermal_exclusive': len(added[1]-added[0]),
                           'parent_sets_differ': any(set(x['parents']) != set(y['parents'])
                                                     for x,y in zip(a['layers'],b['layers']))})
        for thermal in (False, True):
            mode = 'Thermal-Search' if thermal else 'Energy-Search'
            usable = [v for v in ledgers[case.name] if v['method']==mode and v['best']]
            if usable:
                best = min(usable, key=lambda v:v['best']['J'])
                repriced.append({'case': case.name, 'method': mode, 'seed': best['seed'],
                                 **reprice(case, physics[case.model], best['best_recipe'])})
    csv_out(out/'generation_overlap.csv', paired)
    dump(out/'mapping_reprice.json', repriced)
    dump(out/'audit.json', {'total_cpu_s': CPU()-t0, 'total_wall_s': time.perf_counter()-w0,
                           'preflight_cpu_s': preflight_cpu, 'total_run_cpu_s': sum(v['cpu_s'] for v in all_runs),
                           'validation_and_io_cpu_s': CPU()-t0-preflight_cpu-sum(v['cpu_s'] for v in all_runs),
                           'earlier_local_cpu_s': opts.earlier_cpu_s, 'previous_cpu_upper_s': REG['previous_cpu_upper_s'],
                           'combined_upper_s': REG['previous_cpu_upper_s']+opts.earlier_cpu_s+CPU()-t0,
                           'frozen_inputs': fingerprints, 'local_preregistration': local, 'lower_bound_duals': lower})
    assert CPU()-t0 < max_cpu


if __name__ == '__main__':
    main()
