"""Launch 8 two-class workers and 1 four-class worker. Reuse CPU after four-class completion."""
from pathlib import Path
import sys,os,time,subprocess,fcntl
sys.path.insert(0,str(Path(__file__).resolve().parent))
from core import d,P,v,W,work,orders,jobs,dest
d.preflight()
subprocess.run(['sha256sum','-c','design.sha256'],check=True,cwd=P)
W.mkdir(exist_ok=True,parents=True)
lock=(W/'launch.lock').open('a')
fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
expected={dest(t,*j)for t in orders for j in jobs(t)}
assert len(expected)==2750
if '--resume' in sys.argv:
    assert (W/'design.sha256').read_bytes()==(P/'design.sha256').read_bytes()
    for t in orders:
        if not all(dest(t,*j).exists()for j in jobs(t)):
            (W/('owner-'+t)).unlink(missing_ok=True)
else:
    assert not list(W.rglob('*.gz')) and not list(W.glob('owner-*'))
    (W/'design.sha256').write_bytes((P/'design.sha256').read_bytes())
for i in range(3):(W/f'rep{i}').mkdir(exist_ok=True)
cpus=sorted(os.sched_getaffinity(0))
assert len(cpus)>=9
def spawn(k,cpu):
    with (W/f'worker-{cpu}-{k}.log').open('a')as log:
        return subprocess.Popen([sys.executable,'-ISB',P/'worker.py',str(k),str(cpu)],
            stdout=log,stderr=subprocess.STDOUT,pass_fds=(lock.fileno(),))
children=[spawn(2 if i<8 else 4,c) for i,c in enumerate(cpus[:9])]
start=time.monotonic()
while any(p.poll()is None for p in children):
    if len(children)==9 and children[-1].poll()==0 and any(not (W/('owner-'+t)).exists()for t in work[2]):
        children.append(spawn(2,cpus[8]))
    print(round(time.monotonic()-start),sum(q.exists()for q in expected),[p.poll()for p in children],flush=True)
    time.sleep(10)
assert all(p.returncode==0 for p in children)
assert set(W.rglob('*.gz'))==expected
d.preflight()
print('PASS 2750',flush=True)

