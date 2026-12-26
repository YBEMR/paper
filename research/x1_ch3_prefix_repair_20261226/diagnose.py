"""Untimed replay of every failed path. First misses use a separate FIFO simulator."""
from pathlib import Path
import sys, json
P = Path(__file__).resolve().parent
sys.path.insert(0, str(P))
from study import cases, indexed, write, d
sys.path.insert(0, str(P))
from worker import warm, cm, joiner, np, px

def get_context(t):
    # Inspect the unmodified reference only in this offline diagnostic.
    ctx = {}
    def capture(frame, event, arg):
        if frame.f_code is joiner.solve.__code__ and event == 'return':
            ctx.update(frame.f_locals)
    sys.setprofile(capture)
    try:
        row, plans, cert = joiner.solve(cases[t], 'Guard')
    finally:
        sys.setprofile(None)
    assert row['status'] == 'timing' and not plans and not cert
    return ctx

def failure(jobs, modes, initial, times):
    free, clocks, post = [0, 0], list(initial), set()
    for i, ((r, k, due, _, ready), f) in enumerate(zip(jobs, modes, strict=True)):
        dev = int(f >= 8)
        end = max(ready, free[dev] + 5 * (f != clocks[dev])) + times[k][f]
        while end in post or end+1 in post:
            end += 1
        if end + 2 > due:
            return i, end + 2 - due
        post.update((end, end+1))
        free[dev], clocks[dev] = end, f
    return len(jobs), 0

def diagnose(t, rows, top):
    ctx = get_context(t)
    j, H, cl, ms, md, beam, row = (ctx[k] for k in ('j', 'H', 'cl', 'ms', 'md', 'beam', 'row'))
    jobs, init, times = j.tolist(), cl.tolist(), px.dur.tolist()
    rate = sum(cases[t]['counts'][0])
    def path_modes(path):
        return np.concatenate([dct[m[i]] for i, m, dct in zip(path, ms, md)])
    u = path_modes(beam[0][1])
    def probes():
        for _, path, _, _, _ in beam:
            yield 'beam', path_modes(path)
        if 'join' in row:
            yield from joiner.variants(j, u, rate)
    tested = list(probes())
    assert len(tested) == row['checks']
    def run(v):
        pos, late = failure(jobs, v.tolist(), init, times)
        p, ok = cm.replay(j, v, H, cl)
        assert ok == (pos == len(j)) and pos == np.count_nonzero(p[:, 2])
        return pos, late, p
    for rank, (op, q) in enumerate(tested, 1):
        i, late, p = run(q)
        assert i < len(j)
        rows.append(dict(tag=t, check=rank, op=op, request=i+1, scene=i//rate+1,
                         within=i%rate+1, kind='AB'[j[i,1]], device='DLA' if q[i]>=8 else 'GPU',
                         mode=q[i], late_ms=late/10, due_ms=j[i,2]/10))
    i, late, p = run(u)
    cut = i//rate * rate
    part = slice(cut, cut+rate)
    iso = j[part].copy()
    iso[:, [0, 2, 3, 4]] -= (i//rate)*10000
    # Clear prior occupancy, keep the original CPU readiness, and start with
    # the two device clocks inherited at the cut. No crossing post work.
    inherited = cl.copy()
    for dev in range(2):
        prev = np.flatnonzero((u[:cut]>=8) == bool(dev))
        if len(prev):
            inherited[dev] = u[prev[-1]]
    assert cm.replay(iso, u[part], 10400, inherited)[1]
    dev = u[i] >= 8
    prev = np.flatnonzero((u[:cut]>=8) == dev)[-1]
    first = cut + np.flatnonzero((u[cut:]>=8) == dev)[0]
    alt = u.copy()
    alt[i] = 7 if dev else 11
    fast = np.where(u<8, 7, 11)
    miss, gap, _ = run(fast)
    v = fast.copy()
    if miss < len(j):
        v[miss] = 7 if fast[miss] >= 8 else 11
    n, _, sched = run(v)
    assert n == len(j)
    cm.validate(j, sched, H, cl)
    top[t] = dict(path=beam[0][1], modes=u, jobs=row['jobs'],
                  initial=joiner.x.schedule_hash(sched), repaired_modes=v)
    return dict(tag=t, menu='|'.join(map(str, row['menu'])), beam=len(beam), checks=row['checks'],
                first_miss=i+1, scene=i//rate+1, within=i%rate+1, kind='AB'[j[i,1]],
                device='DLA' if dev else 'GPU', mode=u[i], late_ms=late/10,
                previous_mode=u[prev], carry_ms=(p[prev,2]-(cut//rate)*10000)/10,
                entry_ready_ms=(j[first,4]-(cut//rate)*10000)/10,
                entry_start_ms=(p[first,1]-(cut//rate)*10000)/10,
                entry_wait_ms=(p[first,1]-j[first,4])/10, isolated_timed=1,
                original_prefix=i, move_only_prefix=run(alt)[0],
                GPU_only_prefix=run(np.where(u<8,7,u))[0],
                DLA_only_prefix=run(np.where(u>=8,11,u))[0],
                fast_prefix=miss, fast_late_ms=gap/10,
                migrated_request=miss+1 if miss<n else '', repaired_prefix=n,
                repaired_slack_at_i_ms=(j[i,2]-sched[i,2]-2)/10)

if __name__ == '__main__':
    ref = indexed('paired.csv')
    tags = sorted(t for t in ref if ref[t]['Bridge'] == 'timing')
    assert len(tags) == 6 and all(len(cases[t]['counts'][0]) == 2 for t in tags)
    warm(2)
    rows, top = [], {}
    write('diagnosis.csv', [diagnose(t, rows, top) for t in tags])
    write('misses.csv', rows)
    (P/'raw').mkdir(exist_ok=True)
    (P/'raw'/'first_paths.json').write_text(json.dumps(top, default=cm.serial, separators=(',', ':')) + '\n')
    print('PASS', len(tags), 'inputs,', len(rows), 'first misses')
