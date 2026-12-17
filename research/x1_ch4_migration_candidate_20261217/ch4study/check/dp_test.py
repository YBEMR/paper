"""Compare exact DP outputs with and without fixed-order time bounds.
Run python -I -S -B ch4study/check/dp_test.py from the workspace root.
"""
from pathlib import Path
import sys

R = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(p) for p in (R / 'src', R.parent / 'localstudy/src',
                                 R.parent / 'pilot', R.parent / '.pythonlibs')]
from algorithm.algorithm import _worker
_worker()
import numpy as np
from compact import solve as unpruned
from compact4 import solve as pruned


def main():
    rng = np.random.default_rng(20261217)
    cells = kept = comparisons = 0
    for trial in range(512):
        n = int(rng.integers(1, 21))
        lo, hi = ((0, 8), (8, 12))[trial % 2]
        kinds = rng.integers(0, 4, n)
        dur = rng.integers(2, 25, (4, 12))
        idle = rng.uniform(0.05, 2., size=12)
        act = rng.uniform(0., 1.25, size=(4, 12))
        ib = rng.uniform(0., 0.01, size=12)
        bs = rng.uniform(0., 0.02, size=(4, 12))
        if (trial // 2) % 5 == 0:
            # Exact ties in power, durations and most optimal start times.
            dur[:] = 12
            idle[:] = act[:] = ib[:] = bs[:] = 0.
        # A witness supplies a valid completion tick for every job.
        entry = int(rng.integers(lo, hi))
        freq = rng.integers(lo, hi, n)
        t = np.cumsum(dur[kinds, freq] + rng.integers(0, 6, n)
                      + 5 * (np.diff(np.r_[entry, freq]) != 0))
        ready = np.maximum.accumulate(np.maximum(
            0, t - dur[kinds, freq] - rng.integers(0, 70, n)))
        H = int(t[-1] + rng.integers(2, 50))
        dead = t + 2 + rng.integers(0, 70, n)
        forbidden = rng.random(H+1) < .2
        forbidden[t] = False
        minimum = dur[kinds, lo:hi].min(axis=1)
        first = ready + minimum
        last = np.minimum(dead, H) - 2
        cells += int((last - first + 1).sum()) * (hi - lo)
        for i in range(1, n):
            first[i] = max(first[i], first[i-1] + minimum[i])
        for i in range(n-2, -1, -1):
            last[i] = min(last[i], last[i+1] - minimum[i+1])
        assert ((first <= t) & (t <= last)).all()
        kept += int((last - first + 1).sum()) * (hi - lo)
        for I in (np.empty(0), np.r_[0., np.cumsum(rng.uniform(0., .01, size=H))]):
            args = (kinds, ready, dead, entry, H, lo, hi, forbidden, I,
                    dur, idle, act, ib, bs)
            x, a = unpruned(*args)
            y, b = pruned(*args)
            assert np.array_equal(x, y) and a.hex() == b.hex(), trial
            comparisons += 1
    print(f'{comparisons} exact matches, {cells} cells before, {kept} after')


if __name__ == '__main__':
    main()
