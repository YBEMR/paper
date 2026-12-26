"""One fresh directory per run. Eight workers for K=2 and one for K=4."""
import os, sys, time, subprocess
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from study import d, W, P, cases, REPS, ARMS
subprocess.run([sys.executable, '-ISB', P/'study.py'], check=True)
W.mkdir(parents=True, exist_ok=True)
with (W/'run.sha256').open('xb') as f:
    f.write((P/'design.sha256').read_bytes())
assert not list(W.glob('cpu-*')) and not list(W.glob('*.gz'))
cpus = sorted(os.sched_getaffinity(0))
assert len(cpus) >= 9
workers = []
for i, cpu in enumerate(cpus[:9]):
    with (W/f'worker-{cpu}.log').open('w') as log:
        workers.append(subprocess.Popen([sys.executable, '-ISB', P/'worker.py',
                       '2' if i < 8 else '4', str(cpu)], stdout=log, stderr=subprocess.STDOUT))
while any(w.poll() is None for w in workers):
    print(sum(1 for _ in W.glob('*.gz')), 'calls saved', flush=True)
    time.sleep(5)
assert all(w.wait() == 0 for w in workers)
assert set(W.glob('*.gz')) == {d.filename(t, r, arm) for t in cases for arm in ARMS for r in REPS}
d.preflight()
print('PASS 2000')
