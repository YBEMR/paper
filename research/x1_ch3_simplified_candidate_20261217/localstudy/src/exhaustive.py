"""Single-process independent checks. Run python -I -S -B src/exhaustive.py from localstudy/."""
from collections import Counter
from itertools import product
import json
import math
from pathlib import Path
from random import Random
import sys
from types import SimpleNamespace

R = Path(__file__).resolve().parents[1]
P = R.parent / 'pilot'
sys.path[:0] = list(map(str, [R/'src', P, P.parent/'.pythonlibs']))
from algorithm.algorithm import _worker
_worker()  # load modules and set single-thread controls only, never call a solver
import numpy as np
import local

CAPS = (8500, 9000, 9500, 9800, 10000)
SEED = 231217
G, D = 3, 10
assert CAPS == local.CAPS
SUBSETS = [tuple(c for i, c in enumerate(CAPS[:-1]) if mask >> i & 1) + (CAPS[-1],)
           for mask in range(16)]


def problems(k, rng):
    # The last coordinate alone hits each ceiling and both adjacent ticks.
    for cap, delta, side in product(CAPS, (-1, 0, 1), (0, 1)):
        n = (0,) * (k - 1) + (1,)
        q = tuple(side * x for x in n)
        yield n, q, q, [(cap+delta, cap+delta)] * k, [(1, 1)] * k
    for i in range(1000):
        n = tuple(rng.randrange(6) for _ in range(k))
        lo = tuple(rng.randint(0, x) if i % 3 else 0 for x in n)
        hi = tuple(rng.randint(y, x) if i % 3 else x for x, y in zip(n, lo))
        if i % 4 == 0:
            dur = [(1000, 1000)] * k
            cost = [(1, 1)] * k  # equal primary and secondary keys
        else:
            dur = [(rng.randint(1, 3600), rng.randint(1, 3600)) for _ in n]
            cost = [(rng.randint(1, 16), rng.randint(1, 16)) for _ in n]
        yield n, lo, hi, dur, cost


def oracle(n, lo, hi, dur, cost, stats):
    # Enumerate the full unpruned Cartesian product. Dyadic costs allow exact ties.
    legal = []
    for q in product(*(range(x + 1) for x in n)):
        stats['unpruned_vectors'] += 1
        if any(not a <= b <= c for a, b, c in zip(lo, q, hi)):
            continue
        stats['inside_box'] += 1
        g = sum((x-y)*z[0] for x, y, z in zip(n, q, dur))
        d = sum(y*z[1] for y, z in zip(q, dur))
        if max(g, d) > CAPS[-1]:
            continue
        e = sum((x-y)*z[0]+y*z[1] for x, y, z in zip(n, q, cost)) / 64
        legal.append((e, max(g, d), q))
    stats['legal_vectors'] += len(legal)
    stats['empty_pools'] += int(not legal)
    stats['exact_boundary_vectors'] += sum(l in CAPS for _, l, _ in legal)
    stats['pools_with_double_ties'] += int(len({(e,l) for e,l,_ in legal}) < len(legal))
    return sorted(legal)


def quotas(k, rng):
    stats = Counter()
    for n, lo, hi, dur, cost in problems(k, rng):
        stats['instances'] += 1
        full = oracle(n, lo, hi, dur, cost, stats)
        local.px = SimpleNamespace(dur=np.ones((k, 12), dtype=np.int64),
                                   inc=np.zeros((k, 12), dtype=float))
        local.px.dur[:, [G, D]] = dur
        local.px.inc[:, [G, D]] = np.array(cost) / 64
        bands = [[v for v in full if a < v[1] <= b] for a, b in zip((-1, *CAPS), CAPS)]
        by_load = sorted((l, e, q) for e, l, q in full)
        # Overprovision the energy table once to reveal every accepted vector.
        for re, rl in ((max(1, len(full)), 0), (1, 1), (3, 0), (3, 2)):
            data = local.buckets(n, G, D, lo, hi, re, rl)
            bins, bal, counts, pref = data
            assert bins == [v[:re] for v in bands] and bal == by_load[:rl]
            assert list(counts) == list(map(len, bands))
            assert pref == math.prod(b-a+1 for a,b in zip(lo[:-1], hi[:-1]))
            stats['tables_checked'] += 1
        # Recompute *both* rankings at each cap from scratch, then union the answers.
        for re, rl in ((3, 2), (1, 1), (3, 0), (1, 0)):
            direct = {}
            for cap in CAPS:
                candidates = [v for v in full if v[1] <= cap]
                ranked = sorted(candidates, key=lambda z: (z[1], z[0], z[2]))
                direct[cap] = {q for _, _, q in candidates[:re]+ranked[:rl]}
            for subset in SUBSETS:
                want = sorted(set().union(*(direct[c] for c in subset)))
                assert local.selected(data, re, rl, subset) == want
                stats['representative_unions_checked'] += 1
    return dict(stats)


def interleave(k, rng):
    stats = Counter()
    assert sorted(local.PHASES) == list(product((0, 1), repeat=2))
    for n0 in range(33):
        for q0 in range(n0+1):
            # Sweep one class exhaustively. Also mix in odd, even and absent peers.
            n = (n0,) + tuple(rng.randrange(9) for _ in range(k-1))
            q = (q0,) + tuple(rng.randint(0, size) for size in n[1:])
            js = [i for i, size in enumerate(n) for _ in range(size)]
            rng.shuffle(js)
            jobs = np.zeros((len(js), 2), dtype=np.int64)
            jobs[:, 1] = js
            used = Counter()
            ix = []
            for i in js:
                ix.append(used[i])
                used[i] += 1
            for p in local.PHASES:
                recipe = local.recipe(q, n, G, D, p)
                got = local.modes(jobs, np.asarray(ix, dtype=np.int64), recipe).tolist()
                phase = [size//2 if p[i%2] else 0 for i, size in enumerate(n)]
                count = [0] * k
                residuals = [[0] for _ in n]
                for t, i in enumerate(js):
                    phase[i] += q[i]
                    if phase[i] >= n[i]:
                        phase[i] -= n[i]
                        count[i] += 1
                        assert got[t] == D
                    else:
                        assert got[t] == G
                    residuals[i].append(n[i]*count[i] - (ix[t]+1)*q[i])
                assert tuple(count) == q
                for size, values in zip(n, residuals):
                    if size:
                        # Every contiguous-block discrepancy is a difference of prefix residuals.
                        assert max(values) - min(values) < size
                        stats['contiguous_blocks_covered'] += size*(size+1)//2
                stats['phase_patterns_checked'] += 1
                stats['requests_checked'] += len(js)
    return dict(stats)


if __name__ == '__main__':
    rng = Random(SEED)
    result = dict(seed=SEED, caps=CAPS, cap_subsets=len(SUBSETS), max_swept_count=32)
    saved = local.px
    try:
        result['quotas'] = {k: quotas(k, rng) for k in (2,4)}
        result['interleaving'] = {k: interleave(k, rng) for k in (2,4)}
    finally:
        local.px = saved
    result['result'] = 'passed'
    out = R/'tables'/'exhaustive.json'
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(result, indent=2)+'\n', encoding='utf-8')
    print(json.dumps(result))
