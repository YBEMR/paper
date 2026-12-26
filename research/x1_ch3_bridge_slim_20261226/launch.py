"""Single-thread workers on nine logical CPUs. Keep each input on one CPU."""
import os,sys,subprocess,time,fcntl
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from design_slim import check,P,W,d,work,file,cases
check()
W.mkdir(exist_ok=True,parents=True)
lock=(W/'launch.lock').open('a')
fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
if '--resume' in sys.argv:
    assert (W/'run.sha256').read_bytes()==(P/'design.sha256').read_bytes()
    for t in cases:
        if not file(t).exists():(W/('owner-'+t)).unlink(missing_ok=True)
else:
    assert not list(W.glob('*.gz')) and not list(W.glob('owner-*'))
    with (W/'run.sha256').open('xb') as f:f.write((P/'design.sha256').read_bytes())
cpus=sorted(os.sched_getaffinity(0))
assert len(cpus)>=9
def spawn(cpu,k):
    with (W/f'w{cpu}-{k}.log').open('a') as log:
        return subprocess.Popen([sys.executable,'-ISB',P/'timed.py',str(k),str(cpu)],
            stdout=log,stderr=subprocess.STDOUT,pass_fds=(lock.fileno(),))
start=time.monotonic()
active={cpu:(k,spawn(cpu,k))for cpu,k in zip(cpus[:9],[2]*7+[4]*2)}
failed=[]
while active:
    for cpu,(k,p) in list(active.items()):
        rc=p.poll()
        if rc is None:continue
        active.pop(cpu)
        if rc:failed.append((cpu,k,rc))
        elif sum(1 for t in work[6-k] if not (W/('owner-'+t)).exists())>45:
            active[cpu]=(6-k,spawn(cpu,6-k))
    print(round(time.monotonic()-start),len(list(W.glob('*.gz'))),'complete, CPUs',len(active),'errors',failed,flush=True)
    if active:time.sleep(6)
assert not failed and set(W.glob('*.gz'))=={file(t)for t in cases}
d.preflight()
print('PASS 30159',flush=True)
