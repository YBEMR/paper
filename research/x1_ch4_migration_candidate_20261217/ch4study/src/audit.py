"""Audit Chapter 4 receipts, and regress unlimited runs against Chapter 3 Exact.

Run from the containing project with python -I -S -B ch4study/src/audit.py.
The replay uses pilot/review.py, independently of the solver. Equal schedules
are replayed once per set of physical inputs. Non-deliveries have their input
and absence of a delivered plan checked, without proving infeasibility.
"""
import argparse
import csv
import gzip
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
import time

BASE = Path(__file__).resolve().parents[1]
REFERENCE = BASE / 'refs' / 'third.json.gz'
STRICT = ('jobs_hash', 'status', 'winner', 'local_hash', 'checks', 'certs', 'seeds', 'picks', 'tuned')
NUMERIC = ('J', 'upper_C', 'peak_C')
ATOL = 1e-7
N_REGISTERED = 109


def load_review(pilot):
    spec = importlib.util.spec_from_file_location('review', pilot / 'review.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def snapshot(receipt):
    s, d = receipt['summary'], receipt['delivery']
    return {**{k: s[k] for k in (*STRICT, 'J', 'upper_C')},
            'peak_C': (d.get('certificate') or {}).get('peak')}


def freeze(folder, dest):
    """Optional one-time extraction. Never overwrite an existing reference."""
    refs = {}
    for f in sorted(folder.glob('Exact--*.json.gz')):
        r = json.loads(gzip.decompress(f.read_bytes()))
        s = r['summary']
        if s['group'] in ('new', 'novel', 'probe'):
            continue
        tag = s['tag']
        if tag in refs or s['arm'] != 'Exact' or f.name != f'Exact--{tag}.json.gz':
            raise ValueError(f'inconsistent source {f}')
        refs[tag] = dict(snapshot(r), group=s['group'], limit_C=s['limit_C'], K=s['K'])
    if len(refs) != N_REGISTERED or sum(s['status'] == 'safe' for s in refs.values()) != 104:
        raise ValueError('unexpected Exact reference panel')
    dest.parent.mkdir(parents=True, exist_ok=True)
    with dest.open('xb') as fp:
        data = json.dumps(refs, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()
        fp.write(gzip.compress(data, mtime=0))
    print('Extracted', len(refs), 'reference records into', dest)


def compare(r, ref, row):
    s = snapshot(r)
    out = {k: row[k] for k in ('file', 'arm', 'tag', 'rep')}
    out.update(status=s['status'], ref_status=ref['status'], winner=s['winner'], ref_winner=ref['winner'],
               n_seeds=len(s['seeds']), n_picks=len(s['picks']), n_tuned=len(s['tuned']))
    for k in STRICT:
        out[k+'_match'] = int(s[k] == ref[k])
    for k in NUMERIC:
        v, w = s[k], ref[k]
        out[k], out['ref_'+k] = v, w
        delta = None if v is None or w is None else abs(v-w)
        out['abs_delta_'+k] = delta
        out[k+'_match'] = int(v == w if delta is None else delta <= ATOL)
    out['mismatches'] = ','.join(k for k in (*STRICT, *NUMERIC) if not out[k+'_match'])
    out['match'] = int(not out['mismatches'])
    return out


def verify(r, row, cases, cache, rv):
    np, require = rv.np, rv.require
    s, d = r['summary'], r['delivery']
    c = cases[s['tag']]
    limit = c['limit_C']
    require(d['case'] == c and s.get('limit_C', limit) == limit, 'registered case mismatch')
    require(d['status'] == s['status'] and d.get('winner') == s.get('winner'), 'status or winner mismatch')
    jobs, H = rv.calendar(c)
    h = rv.digest(jobs)
    require(d['H_ticks'] == H and d['jobs_hash'] == h == s['jobs_hash'], 'calendar or horizon')
    if 'certificates' in r:
        require(len(r['certificates']) == s['certs'], 'certificate count')
    if s['status'] != 'safe':
        require(d.get('winner') is None and d.get('plan') is None and d.get('certificate') is None,
                'unexpected winner')
        require(s.get('J') is None and s.get('upper_C') is None, 'non-delivery with energy or bound')
        row['result'] = 'no_winner'
        return
    winner, cert = d['winner'], d['certificate']
    require(d['history']['safe'] and cert['safe'] and cert.get('unc', 0) == 0, 'unsafe or unresolved')
    require(s['J'] == cert['J'] and s['upper_C'] == cert['upper'], 'summary energy or bound')
    if 'certificates' in r:
        archived = r['certificates'][winner]
        require(all(cert[k] == archived[k] for k in ('safe', 'J', 'upper', 'peak')), 'certificate mismatch')
    plan = np.asarray(d['plan'])
    require(plan.dtype.kind in 'iu' and rv.digest(plan) == winner, 'schedule hash')
    if 'mapping' in cert:
        digest = hashlib.sha256((plan[:, 0] >= 8).tobytes()).hexdigest()
        require(digest == cert['mapping'], 'mapping hash')
    key = (c['plant'], c.get('ambient_C', 35), c.get('profile'))
    clocks, initial = rv.initial(*key[:2], c['history_period'], c['entry_clock'])
    err = np.max(np.abs(initial - d['initial_rise_K']))
    require(d['entry'] == clocks and err < rv.TOL, 'initial state')
    token = (key, H, h, winner, tuple(clocks), tuple(initial), limit)
    row['reused'] = int(token in cache)
    if token not in cache:
        dt, codes, switches = rv.ledger(jobs, plan, H, clocks, key)
        cache[token] = (*rv.integrate(key, dt, codes, initial, limit), switches, len(dt))
    energy, peak, upper, reference, splits, switches, events = cache[token]
    row.update(J=energy, peak_C=peak, upper_C=upper, margin_C=limit-upper, init_err=err,
               events=events, splits=splits, switches=switches)
    require(upper <= limit and cert['upper'] <= limit, 'temperature limit')
    require(cert.get('switches', switches) == switches, 'switch count')
    for field, value, column in [('J', energy, 'err_J'), ('upper', upper, 'err_upper'),
                                 ('peak', peak, 'err_peak'), ('reference_J', reference, 'err_ref')]:
        if field in cert:
            row[column] = abs(cert[field] - value)
            require(row[column] < rv.TOL, column)
    row['result'] = 'verified'


def dump(path, rows, columns):
    with path.open('w', encoding='utf-8-sig', newline='') as fp:
        writer = csv.DictWriter(fp, fieldnames=columns)
        writer.writeheader()
        writer.writerows(rows)


def main():
    start = time.perf_counter()
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('inputs', type=Path, nargs='*', help='receipt files or directories, default ch4study/out')
    ap.add_argument('--pilot', type=Path, default=BASE.parent/'pilot')
    ap.add_argument('--tables', type=Path, default=BASE/'tables')
    ap.add_argument('--reference', type=Path, default=REFERENCE)
    ap.add_argument('--freeze-from', type=Path, help='only generate reference once from localstudy/out')
    ap.add_argument('--partial', action='store_true', help='allow an incomplete panel')
    args = ap.parse_args()
    if args.freeze_from:
        freeze(args.freeze_from, args.reference)
        return 0
    refs = json.loads(gzip.decompress(args.reference.read_bytes()))
    if len(refs) != N_REGISTERED:
        ap.error('wrong reference panel size')
    files = []
    for p in args.inputs or [BASE/'out']:
        if p.is_dir():
            files.extend(sorted(p.glob('*.json.gz')))
        elif p.is_file():
            files.append(p)
        else:
            ap.error(f'missing input {p}')
    if not files:
        ap.error('no receipts')
    rv = load_review(args.pilot)
    cases = json.loads((args.pilot/'algorithm'/'cases.json').read_text(encoding='utf-8'))
    rows, reg, seen, cache = [], [], set(), {}
    for f in files:
        row = {'file': f.name}
        try:
            r = json.loads(gzip.decompress(f.read_bytes()))
            s = r['summary']
            row.update({k: s.get(k) for k in ('arm', 'tag', 'status', 'winner')})
            arm, tag, budget, rep = f.name.removesuffix('.json.gz').split('--')
            budget, rep = int(budget), int(rep)
            row.update(budget_ms=budget, rep=rep)
            token = (arm, tag, budget, rep)
            rv.require(token not in seen, 'duplicate receipt')
            seen.add(token)
            rv.require(all(s.get(k, v) == v for k,v in zip(('arm','tag','budget_ms','rep'), token)),
                       'receipt name mismatch')
            rv.require(budget >= 0 and tag in refs, 'invalid budget or tag')
            if not budget:
                reg.append(compare(r, refs[tag], row))
            verify(r, row, cases, cache, rv)
        except Exception as ex:
            row.update(result='failed', error=f'{type(ex).__name__}: {ex}')
        rows.append(row)
    args.tables.mkdir(exist_ok=True, parents=True)
    columns = ('file arm tag budget_ms rep status winner result reused J peak_C upper_C margin_C events '
               'switches splits init_err err_J err_peak err_upper err_ref error').split()
    dump(args.tables/'audit.csv', rows, columns)
    dump(args.tables/'regression.csv', reg, list(reg[0]) if reg else ['file','arm','tag','rep','match'])
    stats = {k: sum(r['result'] == k for r in rows) for k in ('verified', 'no_winner', 'failed')}
    errs = [r['err_J'] for r in rows if r['result'] == 'verified']
    tags = {r['tag'] for r in reg}
    missing = sorted(refs.keys()-tags)
    diff = sum(1-r['match'] for r in reg)
    print(dict(stats, unique_integrations=len(cache), max_err_J=max(errs, default=None),
               complete_records=len(reg), regressed_tags=len(tags), differences=diff, missing=len(missing),
               seconds=round(time.perf_counter()-start, 2)), file=sys.stderr)
    if missing and not args.partial:
        print('Missing unlimited runs:', ', '.join(missing), file=sys.stderr)
    return int(bool(stats['failed'] or diff or (missing and not args.partial)))


if __name__ == '__main__':
    sys.exit(main())
