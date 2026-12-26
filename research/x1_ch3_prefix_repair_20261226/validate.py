"""Independent ledger and continuous-temperature check of every distinct schedule."""
from pathlib import Path
import sys, json, csv, lzma, collections
sys.path.insert(0, str(Path(__file__).resolve().parent))
from pack import records
from study import P, C, d, cases, kdim, indexed, write, ARMS, REPS
from audit250 import auditor as check
from verify5 import summary, base, np
assert not set(('joiner', 'worker', 'repair', 'solver', 'standalone')).intersection(sys.modules)
assert check.base.v.cases.items() >= cases.items()

def run():
    ref = indexed('feasibility.csv')
    with lzma.open(C/'tables'/'calls.csv.xz', 'rt') as f:
        old = {q['tag']:q for q in csv.DictReader(f) if q['arm']=='Bridge' and q['main']=='1'}
    assert set(old) == set(cases)
    cache, stamps, labels = {}, collections.defaultdict(set), []
    count = 0
    for t, runs in records():
        c, key, j, H, pk, up, inlet, cl, ini = base.data(t)
        seen = {}
        for z in runs:
            arm, r, row = z['arm'], z['trial'], z['row']
            # apply the same Bridge independent interface to both sets of outputs
            normalized = check.normalize(dict(z, arm='Bridge'))
            reason, ok = base.check(t, normalized, cache)
            assert row['jobs'] == ref[t]['jobs'] == old[t]['jobs']
            assert row['cpu'] > 0 and row['wall'] > 0
            static = {k:v for k,v in row.items()
                      if k not in ('cpu', 'wall', 'position', 'extra_ns', 'retry_ns')}
            stable = (static, z['plans'], z['cert'])
            assert seen.setdefault(arm, stable) == stable
            for h in z['cert']:
                stamps[t,h].add(arm)
            if arm == 'Bridge':
                assert row['status'] == old[t]['status'] and (row['winner'] or '') == old[t]['winner']
                assert row['checks'] == int(old[t]['checks'])
                if ok:
                    assert abs(z['cert'][row['winner']]['J'] - float(old[t]['J'])) < 1e-8
            if 'retry' in row:
                u = row['retry']
                assert arm == 'Retry' and u['before'] <= 382 and row['retry_ns'] > 0
                assert row['checks'] == u['before'] + (not u['reused']) + (u['miss'] is not None)
                assert len(row['initial']) == int(u['timed'])
            count += 1
        a, b = (seen[v][0] for v in ARMS)
        if 'retry' not in b:
            assert seen['Retry'] == seen['Bridge']
        else:
            assert a['status'] == 'timing' and a['menu_hash'] == b['menu_hash']
        lo, step = summary.relaxed(c) if kdim(t)==2 else ('', '')
        assert str(lo) == ref[t]['relaxed'] and str(step) == ref[t]['last_step']
        win = b['winner']
        assert not (win and lo == 0)
        new = 'feasible' if win else 'infeasible_relaxed' if lo==0 else 'unknown'
        labels.append(dict(tag=t, jobs=b['jobs'], requests=len(j), previous=ref[t]['classification'],
                           relaxed=lo, last_step=step, Bridge=a['status'], Retry=b['status'],
                           evidence=new, winner=win, J=cache[t,win]['J'] if win else '',
                           upper_C=cache[t,win]['upper_C'] if win else ''))
        if len(labels)%50 == 0:
            print('checked', len(labels), len(cache), flush=True)
    assert set(r['tag'] for r in labels) == set(cases)
    assert count == len(cases)*len(ARMS)*len(REPS)
    for k, q in cache.items():
        q['methods'] = '|'.join(sorted(stamps[k]))
    write('certificates.csv', [cache[k] for k in sorted(cache)])
    write('feasibility.csv', sorted(labels, key=lambda r:r['tag']))
    print('PASS', count, len(cache), max(q['error_J'] for q in cache.values()),
          collections.Counter(r['evidence'] for r in labels))

if __name__=='__main__':
    run()
