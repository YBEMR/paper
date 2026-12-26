"""Start a new run, or resume the same one after a technical interruption."""
from pathlib import Path
import sys,os,time,subprocess,fcntl
sys.path.insert(0,str(Path(__file__).resolve().parent))
from protocol5 import d,P,v,W,work,orders,jobs,datafile
assert v.read(P/'order.json')=={str(k):[[t,orders[t]]for t in a]for k,a in work.items()}
d.preflight()
subprocess.run(['sha256sum','-c','design.sha256'],check=True,cwd=P)
W.mkdir(exist_ok=True,parents=True)
lock=(W/'launch.lock').open('a')
fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
expected={datafile(t,n,r)for t in orders for n,r in jobs(t)}
assert len(expected)==4050
if '--resume' in sys.argv:
    assert (W/'design.sha256').read_bytes()==(P/'design.sha256').read_bytes()
    for t in orders:
        if not all(datafile(t,n,r).exists()for n,r in jobs(t)):
            (W/('owner-'+t)).unlink(missing_ok=True)
else:
    assert not list(W.glob('*.gz'))and not list(W.glob('owner-*'))
    (W/'design.sha256').write_bytes((P/'design.sha256').read_bytes())
cpus=sorted(os.sched_getaffinity(0))
assert len(cpus)>=9
children=[]
for i,cpu in enumerate(cpus[:9]):
    k=2 if i<7 else 4
    with (W/f'worker-{cpu}.log').open('a') as log:
        children.append(subprocess.Popen([sys.executable,'-ISB',P/'worker5.py',str(k),str(cpu)],
             stdout=log,stderr=subprocess.STDOUT,pass_fds=(lock.fileno(),)))
start=time.monotonic()
while any(p.poll()is None for p in children):
    print(round(time.monotonic()-start),len(list(W.glob('*.gz'))),[p.poll()for p in children],flush=True)
    time.sleep(10)
assert all(p.returncode==0 for p in children)
assert set(W.glob('*.gz'))==expected
d.preflight()
print('PASS 4050',flush=True)
