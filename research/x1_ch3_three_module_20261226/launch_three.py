"""Same logical CPU per input, one native and one candidate interpreter per lane."""
import os,sys,subprocess,time,fcntl
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from protocol_three import ROOT,W,ARMS,lane,cases,jobs,path,preflight
preflight()
W.mkdir(parents=True,exist_ok=True)
lock=(W/'experiment.lock').open('a')
fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
cpus=sorted(os.sched_getaffinity(0))[:9]
assert len(cpus)==9
frozen=(ROOT/'design.sha256').read_bytes()
if '--resume' in sys.argv:
    assert (W/'started.sha256').read_bytes()==frozen
    for t in cases:
        if not (W/(t+'.done')).exists():
            for a in ARMS:path(t,a).unlink(missing_ok=True)
else:
    assert not list(W.glob('*.done')) and not list(W.glob('*.gz'))
    with (W/'started.sha256').open('xb') as f:f.write(frozen)

def begin(i,k):
    with (W/f'w{i}-{k}.log').open('a') as log:
        return subprocess.Popen([sys.executable,'-ISB',ROOT/'exact_worker.py',str(i),str(k),str(cpus[i])],
                                stdout=log,stderr=subprocess.STDOUT,pass_fds=(lock.fileno(),))
start=time.monotonic()
active={i:(2,begin(i,2)) for i in range(9)}
fail=[]
while active:
    for i,(k,p) in list(active.items()):
        code=p.poll()
        if code is None:continue
        active.pop(i)
        if code:fail.append((i,k,code))
        elif k==2:active[i]=(4,begin(i,4))
    print(round(time.monotonic()-start),len(list(W.glob('*.done'))),'completed',len(active),'active',fail,flush=True)
    if active:time.sleep(8)
assert not fail and {f.stem for f in W.glob('*.done')}==set(cases)
for t in cases:
    assert int((W/(t+'.done')).read_text())==cpus[lane[t]]
    assert all(path(t,a).exists() for a in ARMS)
preflight()
print('PASS 30159 calls',flush=True)
