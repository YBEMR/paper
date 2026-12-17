"""Read-only audit of pilot winners. Example: python -B review.py --out audit.csv
Dependencies are the bundled Core physical profiles, NumPy and SciPy. No solver,
DP, replay, event builder, transition routine or certificate routine is called.
Inputs without a safe winner are listed but no infeasibility claim is checked.
"""
import argparse
import csv
import gzip
import hashlib
import json
import os
import sys
from functools import lru_cache
from pathlib import Path

for lib in ('OPENBLAS', 'MKL', 'OMP', 'NUMEXPR', 'NUMBA', 'BLIS'):
    os.environ[lib + '_NUM_THREADS'] = '1'
ROOT = Path(__file__).resolve().parent
ENG = ROOT / 'algorithm' / 'engine'
sys.path[:0] = [str(ROOT.parent / '.pythonlibs'), str(ENG)]
import numpy as np
from scipy.linalg import expm
import profile_x1 as px
import platform_four as pf
from joint_plant import JointPlant, set_electrical

TOL = 1e-6
OBS = [0, 1, 2, 3, 4, 6]
OLD = json.loads((ENG / 'prior_history.json').read_text())
VAR = {x['name']:x for x in json.loads((ENG / 'variants.json').read_text())}


def require(test, why):
    if not test:
        raise ValueError(why)


def digest(a):
    return hashlib.sha256(np.asarray(a, dtype='<i8').tobytes()).hexdigest()


def calendar(c):
    rates = np.asarray(c['counts'], dtype=np.int64)
    scenes, kinds = rates.shape
    sec = c['scene_s']
    events = []
    for (i, k), r in np.ndenumerate(rates):
        if not r:
            continue
        denom = int(r) * kinds
        rel = i * sec * 10000 + ((np.arange(r * sec) * kinds + k) * 10000 + denom - 1) // denom
        events.append(np.column_stack((rel, np.full(len(rel), k))))
    rel, k = np.concatenate(events).T
    order = np.lexsort((k, rel))
    rel, k = rel[order], k[order]
    offset = np.arange(len(rel)) * 3
    start = np.maximum.accumulate(rel-offset) + offset
    return (np.column_stack((rel, k, rel + c['deadline_ms'] * 10, start, start + 3)),
            int(scenes * sec * 10000 + c['tail_ms'] * 10))


@lru_cache(None)
def physics(key):
    plant, ambient, profile = key
    v = VAR[plant]
    set_electrical(v)
    m = JointPlant(v)
    src = m.K @ np.full(8, ambient - 35.)
    if profile:
        require(plant == pf.CFG['plant'], 'unsupported four-class plant')
        dur, act, bs = pf.build(profile)
    else:
        dur, act, bs = px.dur.copy(), px.act.copy(), px.bs.copy()
    return m.K, m.C, m.beta, src, dur, act, bs


def ledger(j, plan, H, clocks, key):
    """Find component states by interval membership, not incremental power sums."""
    dur = physics(key)[4]
    require(plan.shape == (len(j), 3) and plan.dtype.kind in 'iu', 'non-integral or malformed plan')
    f, a, e = plan.T
    require(np.all((0 <= f) & (f < 12)), 'invalid mode')
    require(np.all(e-a == dur[j[:, 1], f]), 'wrong execution duration')
    require(np.all(a >= j[:, 4]) and np.all(e+2 <= np.minimum(H, j[:, 2])), 'release/deadline')
    require(np.all(np.diff(np.sort(e)) >= 2), 'postprocessing collision')
    by_device = []
    boundaries = [np.array([0, H]), j[:, 3], j[:, 4], e, e+2, a]
    for u in range(2):
        ids = np.flatnonzero((f >= 8) == u)
        ids = ids[np.argsort(a[ids])]
        by_device.append(ids)
        if len(ids):
            changed = f[ids] != np.r_[clocks[u], f[ids[:-1]]]
            require(np.all(a[ids] - changed*5 >= np.r_[0, e[ids[:-1]]]), 'device or switch conflict')
            boundaries.append(a[ids[changed]]-5)
    ts = np.unique(np.concatenate(boundaries))
    require(ts[0] == 0 and ts[-1] == H, 'outside horizon')
    t = ts[:-1]
    def busy(starts, length):
        starts = np.sort(starts)
        return np.searchsorted(starts, t, side='right') - np.searchsorted(starts, t-length, side='right')
    code = busy(j[:, 3], 3) + 2*busy(e, 2)
    switches = 0
    for u, ids in enumerate(by_device):
        # Mode + 12 * state: 0 idle, 1 switching at the old clock, 2+k active.
        if len(ids):
            s = a[ids]
            count = np.searchsorted(s, t, side='right')
            mode = np.r_[clocks[u], f[ids]][count]
            active = t < np.r_[0, e[ids]][count]
            switched = f[ids] != np.r_[clocks[u], f[ids[:-1]]]
            starts = s[switched] - 5
            switches += len(starts)
            state = busy(starts, 5) + active * np.r_[0, 2+j[ids, 1]][count]
            spec = mode + 12*state
        else:
            spec = clocks[u]
        code += spec * (4 if u == 0 else 512)
    return np.diff(ts), code, switches


@lru_cache(40000)
def transition(key, code, ticks):
    K, C, beta, ambient, _, act, slope = physics(key)
    p = np.array([.6+1.3*(code & 1)+.85*((code >> 1) & 1), 0., 0., .3, .85, 0., 0., 0.])
    b = np.array([.004, 0., 0., 0., 0., 0., 0., 0.])
    for u, pos in [(1, 2), (2, 9)]:
        state, f = divmod((code >> pos) & 127, 12)
        p[u], b[u] = px.idle[f], px.ib[f]
        if state == 1:
            p[u] += .75
        if state >= 2:
            p[u] += act[state-2, f]
            b[u] = slope[state-2, f]
    # Last two state coordinates are 1 and the accumulated energy in joules.
    A = np.zeros((10, 10))
    A[:8, :8] = (np.diag(beta*b) - K)/C[:, None]
    A[:8, 8] = (p + ambient)/C
    A[9, :8] = beta*b
    A[9, 8] = p.sum() + .3
    h = ticks / 10000.
    return expm(A*h), A[:8, :9], .5*h*np.exp(h*np.linalg.norm(A[:8, :8], np.inf)), A[9, 8]*h


@lru_cache(None)
def initial(plant, ambient, period, entry_clock):
    key = (plant, ambient, None)
    clocks = OLD['pair'] if period or entry_clock == 'history_pair' else [0, 8]
    idle_code = clocks[0]*4 + clocks[1]*512
    A = transition(key, idle_code, 1)[1]
    ini = np.linalg.solve(-A[:, :8], A[:, 8])
    if period:
        hp = np.asarray(sorted(OLD['history_plan'], key=lambda row:row[0]), dtype=object)[:, 2:5].astype(np.int64)
        dt, codes, _ = ledger(np.array(OLD['history_jobs']), hp, period, clocks, key)
        cycle = np.eye(9)
        for n, code in zip(dt, codes):
            cycle = transition(key, int(code), int(n))[0][:9, :9] @ cycle
        ini = (np.linalg.matrix_power(cycle, 6000000//period) @ np.r_[ini, 1.])[:8]
    return clocks, ini


def integrate(key, dt, codes, initial_rise, limit):
    pairs, order = np.unique(dt * 65536 + codes, return_inverse=True)
    mats, generators, factors, ref = map(np.asarray, zip(*[
        transition(key, int(k % 65536), int(k // 65536)) for k in pairs
    ]))
    order = order.ravel()
    z = np.empty((len(dt)+1, 10))
    z[0] = np.r_[initial_rise, 1., 0.]
    for i, op in enumerate(order):
        z[i+1] = mats[op] @ z[i]
    temps = z[:, OBS].max(axis=1) + 35.
    peak = temps.max()
    require(peak <= limit, 'temperature above limit')
    # A norm bound covers the gap to the closer endpoint, including interior peaks.
    upper = np.maximum(temps[:-1], temps[1:])
    for k in range(0, len(order), 4096):
        sl = slice(k, min(len(order), k+4096))
        der = np.einsum('ijk,ik->ij', generators[order[sl]], z[sl, :9])
        upper[sl] += factors[order[sl]] * np.abs(der).max(axis=1)
    halves = 0
    def verify(left, right, code, ticks):
        nonlocal peak, halves
        M, A, scale, _ = transition(key, code, ticks)
        bound = 35. + max(left[OBS].max(), right[OBS].max())
        peak = max(bound, peak)
        hi = bound + scale * np.abs(A @ left[:9]).max()
        if hi <= limit - 1e-7:
            return hi
        require(bound <= limit and ticks >= 1/1024, 'uncertified temperature')
        halves += 1
        mid = transition(key, code, ticks/2)[0] @ left
        return max(verify(left, mid, code, ticks/2), verify(mid, right, code, ticks/2))
    for i in np.flatnonzero(upper > limit - 1e-7):
        upper[i] = verify(z[i], z[i+1], int(codes[i]), int(dt[i]))
    return z[-1, 9], peak, upper.max(), ref[order].sum(), halves


def audit(file, cases, cache, out):
    with gzip.open(file, 'rt') as stream:
        r = json.load(stream)
    s, d = r['summary'], r['delivery']
    out.update({k:s[k] for k in ('arm', 'tag', 'winner', 'status')})
    c = cases[s['tag']]
    require(c == d['case'] and c['limit_C'] == s['limit_C'], 'registered case mismatch')
    require(s['status'] == d['status'] and s['winner'] == d['winner'], 'summary mismatch')
    require(file.name == f"{s['arm']}--{s['tag']}.json.gz", 'arm or tag mismatch')
    j, H = calendar(c)
    require(H == d['H_ticks'] and digest(j) == d['jobs_hash'] == s['jobs_hash'], 'calendar hash')
    if s['status'] != 'safe':
        require(d['winner'] is None and d['plan'] is None and d['certificate'] is None, 'unexpected winner')
        out['result'] = 'no_winner'
        return
    winner, cert = d['winner'], d['certificate']
    require(cert == r['certificates'][winner] and cert['safe'] and cert['unc'] == 0, 'winner certificate')
    require(min((v['J'], k) for k,v in r['certificates'].items() if v['safe'])[1] == winner, 'other cheaper certificate')
    require(d['search']['winner'] == winner and d['history']['safe'], 'winner or history flag')
    require(cert['J'] == s['J'] and cert['upper'] == s['upper_C'], 'energy/upper mismatch')
    plan = np.asarray(d['plan'])
    require(plan.dtype.kind in 'iu' and digest(plan) == winner, 'plan hash')
    require(hashlib.sha256((plan[:, 0] >= 8).tobytes()).hexdigest() == cert['mapping'], 'mapping hash')
    key = (c['plant'], c.get('ambient_C', 35), c.get('profile'))
    clocks, ini = initial(*key[:2], c['history_period'], c['entry_clock'])
    err = np.max(np.abs(ini - d['initial_rise_K']))
    require(clocks == d['entry'] and err < TOL, 'initial state')
    limit = c['limit_C']
    token = (key, H, s['jobs_hash'], winner, tuple(clocks), tuple(ini), limit)
    out['reused'] = int(token in cache)
    if token not in cache:
        ticks, codes, sw = ledger(j, plan, H, clocks, key)
        cache[token] = (*integrate(key, ticks, codes, ini, limit), sw, len(ticks))
    energy, peak, bound, ref, halves, sw, n = cache[token]
    out.update(J=energy, peak_C=peak, upper_C=bound, margin_C=limit-bound, events=n, splits=halves,
               init_err=err, err_J=abs(energy-cert['J']), err_peak=abs(peak-cert['peak']),
               err_upper=abs(bound-cert['upper']), err_ref=abs(ref-cert['reference_J']))
    require(sw == cert['switches'], 'switch count')
    require(bound <= limit and cert['upper'] <= limit, 'unsafe thermal upper')
    require(all(out[k] < TOL for k in ('err_J','err_peak','err_upper','err_ref')), 'numerical discrepancy')
    out['result'] = 'verified'


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('files', nargs='*', type=Path, help='explicit receipt files, else all in --raw')
    ap.add_argument('--raw', type=Path, default=ROOT/'raw')
    ap.add_argument('--out', '-o', type=Path, help='output CSV, default stdout')
    args = ap.parse_args()
    files = args.files or sorted(args.raw.glob('*.json.gz'))
    if not files:
        ap.error('no receipts')
    cases = json.loads((ROOT/'algorithm/cases.json').read_text())
    if (ROOT/'extra.json').is_file():
        cases.update(json.loads((ROOT/'extra.json').read_text()))
    cache, rows = {}, []
    for path in files:
        row = {'file':path.name}
        try:
            audit(path, cases, cache, row)
        except Exception as exc:
            row.update(result='failed', error=f'{type(exc).__name__}: {exc}')
        rows.append(row)
    fields = 'file arm tag status winner result reused J peak_C upper_C margin_C events splits init_err err_J err_peak err_upper err_ref error'.split()
    dest = args.out.open('w', newline='', encoding='utf-8') if args.out else sys.stdout
    writer = csv.DictWriter(dest, fieldnames=fields)
    writer.writeheader()
    writer.writerows(rows)
    if args.out:
        dest.close()
    stats = {k:sum(r['result'] == k for r in rows) for k in ('verified', 'no_winner', 'failed')}
    print(dict(stats, unique_integrations=len(cache)), file=sys.stderr)
    return int(stats['failed'] > 0)


if __name__ == '__main__':
    sys.exit(main())
