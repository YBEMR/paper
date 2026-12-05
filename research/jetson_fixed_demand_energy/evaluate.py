"""Audit fixed-demand Xavier candidates with the frozen timing and RC code."""

import argparse
import csv
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
import sys
import time

import numpy as np
from scipy.optimize import linprog


HERE = Path(__file__).resolve().parent
RATES = (454, 470, 480, 490, 500)
SECONDS = 600
LIMIT_TOL = 1e-8
METHODS = ('Fixed', 'Mixed-Ref', 'Mixed-Energy', 'Mixed-Thermal')


def save(name, rows):
    path = HERE / name
    if path.suffix == '.csv':
        fields = list(dict.fromkeys(k for row in rows for k in row))
        with path.open('w', encoding='utf-8', newline='') as output:
            writer = csv.DictWriter(output, fieldnames=fields, lineterminator='\n')
            writer.writeheader()
            writer.writerows(rows)
    else:
        with path.open('w', encoding='utf-8', newline='\n') as output:
            json.dump(rows, output, indent=2, allow_nan=False, default=lambda x: x.item())
            output.write('\n')


def load_frozen(B):
    def normalized_sha(path):
        return sha256(path.read_bytes().replace(b'\r\n', b'\n')).hexdigest()

    expected = B.read('frozen_inputs.json')
    for name, digest in expected.items():
        if name.startswith('previous/'):
            path = B.PRIOR / name.split('/', 1)[1]
        elif name == 'histories.json':
            path = B.H.HERE / name
        else:
            path = B.H.SOURCE / name
        assert normalized_sha(path) == digest, name
    payloads = B.H.read('five_family_models.json', B.H.SOURCE)['main']
    physics = {name: B.R.Physics(payloads[name]) for name in B.MODELS}
    support = {f'mixed/{name}': normalized_sha(B.HERE / name) for name in ('base.py', 'verify.py', 'REGISTRATION.json')}
    support['history/common.py'] = normalized_sha(B.H.HERE / 'common.py')
    for name in ('thermal.py', 'five_family.py'):
        support[f'reference/{name}'] = normalized_sha(B.H.SOURCE / name)
    return physics, B.H.read('histories.json'), expected | support


def archive(B):
    names = ('scored_pool.json.gz', 'mixed_witnesses.json.gz',
             'fixed_exact_witnesses.json.gz', 'fragments.json.gz', 'budget.json',
             'verification.json', 'execution_qc.json', 'excluded.csv')
    def snapshot():
        return {name: sha256((B.HERE / name).read_bytes()).hexdigest() for name in names}
    before = snapshot()
    with (B.HERE / 'excluded.csv').open(encoding='utf-8', newline='') as input_file:
        excluded = list(csv.DictReader(input_file))
    data = [B.read(name) for name in names[:-1]] + [excluded]
    assert before == snapshot(), 'Previous archive changed during import'
    return data, before


def library(B, rate, fixed, source, witnesses, fragments, clock):
    """Build one common pool independent of the per-method energy rankings."""
    R, C = B.R, B.C
    all_candidates = {}

    def add(quota, route, label, expected=None):
        key = (tuple(quota), tuple(map(tuple, B.runs(route))))
        previous = all_candidates.get(key)
        if previous is None:
            all_candidates[key] = (label, expected)
        elif expected and previous[1]:
            assert expected == previous[1]

    demand = B.demand(rate)
    for freq in (0, 1):
        quota, _, reference, _, delays, tail = C.candidates(demand, {}, freq)
        legal = np.flatnonzero((delays <= R.DEADLINE) & (tail <= R.W))
        order = legal[np.argsort(reference[legal], kind='stable')]
        if not len(order):
            continue
        indices = list(order[:12]) + [order[len(order) * i // 8] for i in range(1, 8)]
        for i in indices:
            add(quota[i], np.full(rate - sum(quota[i]), freq), 'fixed_reference_or_spread')
    for entry in fixed:
        if entry['rate'] == rate:
            freq, *quota = entry['action']
            prior_plan, _ = C.plan(demand, tuple(entry['action']), freq)
            assert prior_plan and prior_plan.digest == entry['plan_sha']
            add(quota, np.full(rate - sum(quota), freq), 'archived_fixed')

    retained = {r['digest']: r for pool in source if (pool['rate'], pool['seconds'], pool['seed']) ==
                (rate, 1, 0) for r in pool['evaluated']}
    ranked = sorted(retained.values(), key=lambda r: (r['reference_J'], r['digest']))
    spread = sorted(retained.values(), key=lambda r: r['digest'])
    chosen = ranked[:24] + spread[:12]
    chosen += [r for r in witnesses if (r['rate'], r['seconds']) == (rate, 1)]
    for row in chosen:
        add(row['quota'][0], B.expand(row['routes'][0]), 'archived_mixed', row['digest'])

    found = next((r for r in fragments['inputs'] if r['rate'] == rate), None)
    if found:
        quota, route = found['quota'], B.expand(found['base_runs'])
        start = found['left_index']
        assert found['right_index'] - start == 8
    elif ranked:
        first = ranked[0]
        quota, route = first['quota'][0], B.expand(first['routes'][0])
        start = len(route) // 2 - 4
    else:
        # 454 was registered only as a fixed-frequency anchor in the prior round.
        prior = next((r for r in fixed if r['model'] == 'gpu_hot_B' and r['rate'] == rate
                      and r['category'] == 'safe' and r['action'][0] == 0), None)
        if prior:
            freq, *quota = prior['action']
        else:
            (quota, code) = next(iter(all_candidates))
            freq = code[0][0]
        route = np.full(rate - sum(quota), freq)
        start = len(route) // 2 - 4

    for bits in product((0, 1), repeat=8):
        trial = route.copy()
        trial[start:start + 8] = bits
        add(quota, trial, 'exact_8')

    fragment_quota = list(map(int, quota))
    results = []
    for (quota, coded), (label, expected) in all_candidates.items():
        route = B.expand(coded)
        closed = B.build(rate, (quota,), (route,))
        if expected:
            assert closed and closed.digest == expected
        entry = B.build(rate, (quota,), (route,), clock)
        if entry:
            assert entry.timing[3] == int(route[-1])
            results.append((quota, coded, label, entry, closed))
    return results, {'attempted': len(all_candidates), 'entry_legal': len(results),
                     'periodic_legal': sum(p is not None for *_, p in results),
                     'fragment_quota': fragment_quota,
                     'fragment_start_gpu_index': start}


def energy_floor(B, rate):
    """Dual certificate for a relaxation dropping thermal and event constraints."""
    C, R = B.C, B.R
    target = C.Q.sum(axis=0)
    eq = np.array([C.DEMAND_A, C.TOTAL])
    demand = np.array([rate // 2, rate])
    result = linprog(target, A_ub=C.RESOURCE, b_ub=np.ones(4),
                     A_eq=eq, b_eq=demand, method='highs')
    assert result.success
    inequality = np.minimum(0, result.ineqlin.marginals)
    equality = result.eqlin.marginals.copy()
    # Every column serves exactly one request. Lower the total-demand dual
    # by a guard that makes every reduced cost strictly positive.
    slack = target - (inequality @ C.RESOURCE + equality @ eq)
    equality[1] += min(0., float(slack.min())) - 1e-12
    slack = target - (inequality @ C.RESOURCE + equality @ eq)
    assert min(slack) > 0
    lower = inequality.sum() + equality @ demand + C.BASE.sum() + R.E['external_W']
    return float(lower), {'resource_dual': inequality.tolist(), 'demand_dual': equality.tolist(),
                          'min_reduced_cost_J': float(min(slack))}


def certify(B, scores, start):
    """Certify one physical trajectory or a common-entry infinite periodic run."""
    entry, closed = scores['entry_item'], scores['closed_item']
    first = B.cert(entry, start)
    if closed is None or first['status'] != 'safe':
        return first['status'], first['peak_lo_C'], first['peak_hi_C']
    steady = B.cert(closed)
    if steady['status'] != 'safe':
        return steady['status'], max(first['peak_lo_C'], steady['peak_lo_C']), max(first['peak_hi_C'], steady['peak_hi_C'])

    arrival = entry.cycle.at(start, 1)[:8]
    a = closed.cycle.op[:8, :8]
    direction = np.linalg.solve(np.eye(8) - a, np.ones(8))
    assert direction.min() > 0
    scale = max(1e-11, float(np.max((arrival - closed.steady + 1e-9) / direction)))
    upper = closed.steady + scale * direction
    assert np.all(a @ upper + closed.cycle.op[:8, 9] <= upper + 1e-10)
    enclosure = B.cert(closed, upper)
    if enclosure['status'] == 'safe':
        return 'safe', max(first['peak_lo_C'], steady['peak_lo_C']), max(first['peak_hi_C'], enclosure['peak_hi_C'])

    # Tighten the invariant envelope after explicit progression from the entry.
    # A certified hot actual cycle is decisive, an inconclusive enclosure is not.
    from verify import replay
    result = replay(closed, entry, start, SECONDS)
    lower = max(result['peak_lo_C'], steady['peak_lo_C'])
    upper = max(result['peak_hi_C'], result['tail_enclosure']['peak_hi_C'])
    status = 'unresolved'
    if result['finite_status'] == 'hot':
        status = 'hot'
    elif result['finite_status'] == result['tail_status'] == 'safe':
        status = 'safe'
    return status, lower, upper


def score(B, physics, entry, closed, start, periodic):
    entry_item = B.period(physics, entry)
    closed_item = B.period(physics, closed) if periodic else None
    first = entry_item.cycle.at(start, 1)
    reference = B.ref_j(entry)
    full = float(first[8])
    if periodic:
        reference += (SECONDS - 1) * B.ref_j(closed)
        full = (np.linalg.matrix_power(closed_item.cycle.op, SECONDS - 1) @ first)[8]
    assert full + 1e-7 >= reference
    started = time.process_time()
    lower = float(np.max(first[B.NODES]) + B.R.TEMP)
    if periodic:
        lower = max(lower, B.ongoing(physics, closed))
    screened = lower > 80 + LIMIT_TOL
    screen_s = time.process_time() - started
    return {'sha': entry.digest, 'reference_J': float(reference), 'full_J': float(full),
            'screen_lower_C': lower, 'screened': screened, 'screen_s': screen_s,
            'entry_item': entry_item, 'closed_item': closed_item}


def evaluate(B, catalog, p, x, ident, floor, prepare_s, allowance, started):
    evaluated = []
    for quota, route, label, entry, closed in catalog:
        if time.process_time() - started > allowance:
            raise TimeoutError('Shared CPU budget exhausted before completing the registered cells')
        if ident['case'] == 'periodic' and closed is None:
            continue
        begin = time.process_time()
        row = score(B, p, entry, closed, x, ident['case'] == 'periodic')
        row['score_s'] = max(0, time.process_time() - begin - row['screen_s'])
        begin = time.process_time()
        status, low, high = certify(B, row, x)
        row['cert_s'] = time.process_time() - begin
        assert not row['screened'] or status != 'safe'
        assert row['full_J'] + 1e-7 >= floor
        fixed = len(route) == 1
        evaluated.append(row | {'status': status, 'proof_low_C': low, 'proof_high_C': high,
                                'quota': list(map(int, quota)), 'route': route, 'label': label,
                                'fixed': fixed, 'entry_switches': int(sum(B.per_second_switches(entry))),
                                'period_switches': int(sum(B.per_second_switches(closed))) if closed else None,
                                'deadline_slack_ms': entry.slack * B.R.TICK * 1000})

    rows, trace = [], []
    for name in METHODS:
        objective = 'reference_J' if name == 'Mixed-Ref' else 'full_J'
        domain = [r for r in evaluated if name != 'Fixed' or r['fixed']]
        order = sorted(domain, key=lambda r: (r[objective], r['sha']))
        elapsed = prepare_s + sum(r['score_s'] for r in order)
        ordinary = order[0] if order else None
        picked, calls, excluded, hot, unresolved = None, 0, 0, 0, 0
        for row in order:
            if name == 'Mixed-Thermal':
                elapsed += row['screen_s']
                if row['screened']:
                    excluded += 1
                    continue
            elapsed += row['cert_s']
            calls += 1
            if row['status'] == 'safe':
                picked = row
                trace.append(ident | {'method': name, 'cpu_s_from_common_start': elapsed,
                                      'incumbent_J': row['full_J'], 'cert_calls': calls, 'sha': row['sha']})
                break
            hot += row['status'] == 'hot'
            unresolved += row['status'] == 'unresolved'
        if name == 'Mixed-Ref' and picked:
            incumbent = picked['full_J']
            for row in order[calls:]:
                elapsed += row['cert_s']
                calls += 1
                if row['status'] == 'safe' and row['full_J'] < incumbent - 1e-9:
                    incumbent = row['full_J']
                    trace.append(ident | {'method': name, 'cpu_s_from_common_start': elapsed,
                                          'incumbent_J': row['full_J'], 'cert_calls': calls, 'sha': row['sha']})
        first = next((t for t in trace if t['method'] == name), None)
        best = min((r['full_J'] for r in domain if r['status'] == 'safe'), default=None)
        rows.append(ident | {'method': name, 'candidates': len(domain),
                            'ordinary_full_J': ordinary['full_J'] if ordinary else None,
                            'ordinary_status': ordinary['status'] if ordinary else None,
                            'ordinary_sha': ordinary['sha'] if ordinary else None,
                            'ordinary_peak_lower_C': ordinary['proof_low_C'] if ordinary else None,
                            'ordinary_peak_upper_C': ordinary['proof_high_C'] if ordinary else None,
                            'safe_J': picked['full_J'] if picked else None, 'safe_sha': picked['sha'] if picked else None,
                            'safe_peak_upper_C': picked['proof_high_C'] if picked else None,
                            'best_known_safe_J': best, 'lower_bound_J': floor,
                            'gap_lower_pct': 100 * (picked['full_J'] / floor - 1) if picked else None,
                            'first_safe_cpu_s': first['cpu_s_from_common_start'] if first else None,
                            'cert_calls_until_safe_or_exhausted': first['cert_calls'] if first else calls,
                            'sound_screens_until_safe_or_exhausted': excluded,
                            'hot_cert_before_safe': hot, 'unresolved_cert_before_safe': unresolved,
                            'pool_hot': sum(r['status'] == 'hot' for r in domain),
                            'pool_unresolved': sum(r['status'] == 'unresolved' for r in domain),
                            'pool_safe': sum(r['status'] == 'safe' for r in domain)})
    paired = {r['method']: r for r in rows}
    for row in rows:
        for baseline in ('Fixed', 'Mixed-Energy'):
            other = paired[baseline]['safe_J']
            row['saving_vs_' + baseline + '_pct'] = 100 * (1 - row['safe_J'] / other) if row['safe_J'] and other else None
    assert paired['Mixed-Energy']['safe_sha'] == paired['Mixed-Thermal']['safe_sha']
    selections = {r[k] for r in rows for k in ('ordinary_sha', 'safe_sha')} - {None}
    proof_keys = ('sha', 'quota', 'route', 'status', 'label', 'full_J', 'reference_J', 'proof_low_C',
                  'proof_high_C', 'entry_switches', 'period_switches', 'deadline_slack_ms')
    proofs = [ident | {key: row[key] for key in proof_keys} for row in evaluated if row['sha'] in selections]
    return rows, trace, proofs


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('research_root', type=Path)
    parser.add_argument('--cpu-s', required=True, type=float)
    parser.add_argument('--earlier-local-cpu-upper-s', type=float, default=0.)
    args = parser.parse_args()
    started = time.process_time()
    sys.path.insert(0, str(args.research_root.resolve() / 'jetson_mixed_frequency_capacity'))
    import base as B

    physics, histories, hashes = load_frozen(B)
    (source, witnesses, fixed, fragments, prior_budget, prior_verify, prior_qc, excluded), archive_sha = archive(B)
    integer_upper = {(r['model'], int(r['rate'])): float(r['strong_integer_upper'])
                     for r in excluded if r['seconds'] == '1'}
    previous_upper = (prior_budget['attributed_single_core_s'] + max(
        prior_verify['interrupted_validation_upper_s'], 2 * prior_qc['interrupted_empirical_upper_wall_s']))
    assert args.earlier_local_cpu_upper_s >= 0
    assert 0 < args.cpu_s <= 7200 - previous_upper - args.earlier_local_cpu_upper_s
    table, trace, proofs, domains, relaxed = [], [], [], [], []
    for rate in RATES:
        begin = time.process_time()
        clock = histories['gpu_hot_B']['H600L']['clock']
        assert all(histories[m]['H600L']['clock'] == clock for m in B.MODELS)
        catalog, stats = library(B, rate, fixed, source, witnesses, fragments, clock)
        prepare_s = time.process_time() - begin
        lower, dual = energy_floor(B, rate)
        relaxed.append({'rate': rate, 'one_second_lower_J': lower, **dual})
        domains.append({'rate': rate, 'initial_clock': clock, 'build_cpu_s': prepare_s, **stats})
        for model, case in product(B.MODELS, ('finite', 'periodic')):
            period = case == 'periodic'
            sustained_upper = B.C.upper(.5, physics[model])
            prior_upper = min(sustained_upper, integer_upper.get((model, rate), float('inf')))
            horizon = SECONDS if period else 1
            ident = {'model': model, 'rate': rate, 'case': case, 'history': 'H600L',
                     'eval_seconds': horizon, 'jobs': rate * horizon}
            if period and rate > prior_upper + LIMIT_TOL:
                table += [ident | {'method': name, 'analysis_exclusion_rps': prior_upper,
                                   'bound_scope': 'one_second_closed' if prior_upper < sustained_upper else 'long_run'}
                          for name in METHODS]
                continue
            h = histories[model]['H600L']
            assert h['admitted'] and h['drained']
            start = np.array(h['temperature_C']) - B.R.TEMP
            a, b, c = evaluate(B, catalog, physics[model], start, ident, lower * horizon, prepare_s,
                               args.cpu_s, started)
            table.extend(a)
            trace.extend(b)
            proofs.extend(c)
        print(rate, len(catalog), round(time.process_time() - started, 2), flush=True)

    save('comparison.csv', table)
    save('incumbents.csv', trace)
    save('witnesses.json', proofs)
    duration = time.process_time() - started
    assert duration <= args.cpu_s
    save('audit.json', {'runtime_process_cpu_s': duration, 'cpu_s_limit': args.cpu_s,
                        'prior_accounted_upper_s': previous_upper,
                        'earlier_local_cpu_upper_s': args.earlier_local_cpu_upper_s,
                        'combined_cpu_upper_s': previous_upper + args.earlier_local_cpu_upper_s + duration,
                        'frozen_sha256': hashes, 'archived_input_sha256': archive_sha,
                        'domains': domains, 'energy_floor_duals': relaxed})


if __name__ == '__main__':
    main()
