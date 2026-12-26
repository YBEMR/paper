"""Same CPU and process for all calls of a case. Both implementations use Guard."""
import sys, os
from pathlib import Path
P = Path(__file__).resolve().parent
sys.path.insert(0, str(P))
from study import R, d, cases, W, kdim, work, order, ARMS, REPS
sys.path[:0] = [str(d.B), str(d.F), str(R)]
import batch as b, joiner, run, repair
from method import s, e, cm, px, np
assert Path(joiner.__file__) == d.B/'joiner.py' and Path(repair.__file__) == R/'repair.py'
assert Path(s.__file__) == d.O/'solver.py' and Path(e.__file__) == d.S/'support/engine.py'
assert b.OLD == d.O and b.origin.UP == d.S and joiner.cm is repair.cm is cm
solvers = dict(Bridge=joiner.solve, Retry=repair.solve)

def warm(k):
    run.warm(k)
    assert e.K == k
    assert np.all(px.dur[:, 7] == px.dur[:, :8].min(axis=1))
    assert np.all(px.dur[:, 11] == px.dur[:, 8:].min(axis=1))

def worker(k, cpu):
    os.sched_setaffinity(0, {cpu})
    warm(k)
    for t in work[k]:
        owner = W/('cpu-' + t)
        try:
            with owner.open('x') as f:
                print(cpu, file=f)
        except FileExistsError:
            continue
        assert kdim(t) == k
        for r in REPS:
            for pos, arm in enumerate(order(t, r), 1):
                row, plans, cert = solvers[arm](cases[t], 'Guard')
                assert row['checks'] <= 384 and len(row['after']) <= 4 and len(cert) <= 8
                row.update(cpu_id=cpu, position=pos)
                d.save(t, r, arm, row, plans, cert, cm.serial)
        print('done', t, flush=True)

if __name__ == '__main__':
    worker(*map(int, sys.argv[1:]))
