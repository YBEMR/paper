"""Paired, deterministic first-retiming diagnostic. Run after batch.py full.

    python -I -S -B ch4study/src/equalwork.py

Fix the number of certified construction seeds and allow exactly one retiming.
Checkpoints are separate counterfactuals, not cumulative retimings. Waiting vs
early triggers cannot be tested with this design. n is the cap, actual_n the
number available. Receipt data are used for seed certificates, never to pick a
seed on its future retimed performance. All nominated seeds, retimings, and
winners are rechecked with the solver's validation and electrothermal model.
This diagnostic is not an independent physical audit or a wall-clock trial.
"""
from dataclasses import replace
from pathlib import Path
import csv
import gzip
import json
import os
import subprocess
import sys
from time import perf_counter

R = Path(__file__).resolve().parents[1]
ARMS = ('legacy_early', 'order_only', 'slot_only', 'protected_current', 'zero_price')
CAPS = (2, 4, 8, 12, 20)
TAGS = json.loads((R/'check/frozen_profile.json').read_text())['confirmation']['holdout']


def diagnostic(tag, case, prepare, index, w):
    b, x, np = w.budget4, w.x, w.np
    path = R / os.environ.get('OUT4', 'out') / f'full--{tag}--0--1.json.gz'
    with gzip.open(path, 'rt') as f:
        receipt = json.load(f)
    s, d, certs = (receipt[k] for k in ('summary', 'delivery', 'certificates'))
    assert (s['arm'], s['tag'], s['budget_ms'], s['rep']) == ('full', tag, 0, 1)
    assert s['status'] == d['status'] == 'safe' and case == d['case']
    assert s['winner'] == d['winner'] == x.schedule_hash(np.asarray(d['plan']))
    assert certs[s['winner']]['safe'] and s['J'] == d['certificate']['J']
    x.cm.limit = float(case['limit_C'])
    plant, entry, ini, history, jobs, horizon = prepare(case)
    assert history['safe'] and history['entry_peak'] <= x.cm.limit + 1e-8
    assert np.array_equal(entry, d['entry']) and np.allclose(ini, d['initial_rise_K'], atol=1e-9, rtol=0)
    assert horizon == d['H_ticks'] and x.schedule_hash(jobs) == d['jobs_hash'] == s['jobs_hash']
    trace = b.Trace(perf_counter())
    gen, pool, policy = b.generate(case, index, jobs, horizon, entry, plant, ini,
                                   b.ARMS['full'], float('inf'), trace)
    assert s['local_hash'] == trace.stats['local_hash'] and gen.used_checks == s['checks']
    assert s['seeds'] == [p.key for p in pool] == d['search']['pool_keys']
    assert pool and all(certs[p.key]['mapping'] == p.mapping for p in pool)
    thermal = plant.beta * np.repeat(ini[1:3], [8, 4])
    score = {p.key: certs[p.key]['J'] - policy.potential(
        jobs, p.plan, gen.width, len(gen.rates), thermal, x.px) for p in pool}
    pricing = b.MappingCost(case, plant, ini, jobs, x.px)
    from simple_score import SimpleScore
    simple = SimpleScore(case, plant, ini, jobs, x.px)
    comparisons = [(simple.score(p.plan[:, 0] >= 8),
                    pricing.score(p.plan[:, 0] >= 8,price_capacity=False)) for p in pool]
    worst = max(abs(v-u) for v,u in comparisons)
    assert worst < 1e-9
    assert sorted(range(len(pool)),key=lambda i:comparisons[i][0]) == \
           sorted(range(len(pool)),key=lambda i:comparisons[i][1])
    orders = {}
    for arm in ARMS:
        o = b.ARMS[arm]
        candidates = [replace(p, forecast=pricing.score(p.plan[:, 0] >= 8,
                              price_capacity=o.price_capacity)) for p in pool]
        orders[arm] = b.priority(candidates, ()) if o.order == 'complementary' else candidates

    replayed, retimed = {}, {}
    by_key = {p.key: p for p in pool}

    def replay(plan):
        key = x.schedule_hash(plan)
        if key not in replayed:
            x.cm.validate(jobs, plan, horizon, entry)
            L = x.cm.ledger(jobs, plan, horizon, entry)
            value, trajectory = x.cm.evaluate(case['plant'], L, ini)
            if key in certs:
                assert certs[key]['safe'] == value['safe']
                for k in ('J', 'peak', 'upper'):
                    assert abs(certs[key][k] - value[k]) <= 1e-7, (tag, key, k)
            if value['safe']:
                assert value['unc'] == 0 and value['upper'] <= x.cm.limit
            replayed[key] = (value, L, trajectory)
        return replayed[key]

    def retime(p):
        if p.key not in retimed:
            _, L, trajectory = replay(p.plan)
            y = b.compact(jobs, p.plan, horizon, entry, L, trajectory * plant.beta)
            assert np.array_equal(y[:, 0] >= 8, p.plan[:, 0] >= 8)
            k = x.schedule_hash(y)
            v = replay(y)[0]
            if p.key in s['picks']:
                assert k == s['tuned'][s['picks'].index(p.key)]
            retimed[p.key] = (k, v)
        return retimed[p.key]

    rows = []
    for n in CAPS:
        for arm in ARMS:
            o = b.ARMS[arm]
            seeds = orders[arm][:n]
            safe = [p for p in seeds if certs[p.key]['safe']]
            # First retiming only. There is no already-tuned seed or mapping.
            if not safe:
                pick = min(seeds, key=lambda p: (certs[p.key]['peak'], certs[p.key]['J'], p.key))
            elif o.priced_slots:
                pick = min(safe, key=lambda p: (p.forecast, certs[p.key]['J'], p.key))
            else:
                pick = min(safe, key=lambda p: (score[p.key], p.key))
            if arm == 'legacy_early' and len(seeds) == len(pool):
                assert pick.key == s['picks'][0]
            k, v = retime(pick)
            eligible = [(certs[p.key]['J'], p.key) for p in safe]
            seed_best, seed_id = min(eligible, default=(None, None))
            if v['safe']:
                eligible.append((v['J'], k))
            J, winner = min(eligible, default=(None, None))
            upper = None
            if winner:
                value = v if winner == k else replay(by_key[winner].plan)[0]
                assert value['safe'] and abs(value['J'] - J) <= 1e-7
                upper = value['upper']
            rows.append(dict(arm=arm, tag=tag, n=n, actual_n=len(seeds), safe_seeds=len(safe),
                             zero_checks=len(comparisons), zero_max_err=worst,
                             status='safe' if winner else 'no_safe_schedule_found',
                             J=J, ref_J=s['J'], gap_pct=None if J is None else 100*(J/s['J'] - 1),
                             seed_best_J=seed_best, seed_best_id=seed_id, pick=pick.key,
                             retimed_id=k, retimed_J=v['J'] if v['safe'] else None,
                             winner=winner, upper_C=upper, limit_C=case['limit_C'],
                             order=o.order, first_slot='priced' if o.priced_slots else 'legacy',
                             price_capacity=int(o.price_capacity) if arm != 'legacy_early' else None))
    return rows


def child(dim):
    sys.path.insert(0, str(R/'src'))
    import worker as w
    import four
    cases = w.registered_cases()
    tags = [t for t in TAGS if len(cases[t]['counts'][0]) == dim]
    batch = [cases[t] for t in tags]
    assert len({c.get('profile', c['plant'].split('-')[-1]) for c in batch}) == 1
    if dim == 2:
        blocks = [diagnostic(t, cases[t], w.formal.setup, w.x.release_index, w) for t in tags]
    else:
        names = {id(c): t for c, t in zip(batch, tags)}
        def probe(case, methods, builder, **kw):
            return diagnostic(names[id(case)], case, kw['prepare'], kw['index'], w)
        w.formal.solve_case = probe
        blocks = list(four.solve_records(batch[0]['profile'], batch))
    print(json.dumps([row for block in blocks for row in block], allow_nan=False))


def main():
    rows = []
    for dim in (2, 4):
        result = subprocess.check_output([sys.executable, '-I', '-S', '-B', __file__, str(dim)], text=True)
        rows.extend(json.loads(result))
    assert len(rows) == len(TAGS) * len(CAPS) * len(ARMS)
    for t in TAGS:
        for n in CAPS:
            block = [r for r in rows if (r['tag'], r['n']) == (t, n)]
            assert {r['arm'] for r in block} == set(ARMS)
            assert len({r['actual_n'] for r in block}) == 1
            if n == 20:
                assert len({r['seed_best_id'] for r in block}) == 1
    out = R/'tables/equalwork.csv'
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open('w', encoding='utf-8-sig', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    print(f'{out} ({len(rows)} rows)')


if __name__ == '__main__':
    if len(sys.argv) == 1:
        main()
    else:
        child(int(sys.argv[1]))
