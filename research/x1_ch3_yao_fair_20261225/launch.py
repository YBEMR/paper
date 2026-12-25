"""Use nine Linux CPU slots. Only completed, atomic records can be resumed."""
import sys,os,time,subprocess
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from design450 import P,W,v,d,lanes
assert v.read(P/'order.json')==lanes
d.preflight()
subprocess.run(['sha256sum','-c','design.sha256'],check=True,cwd=P)
W.mkdir(exist_ok=True,parents=True)
if '--resume'not in sys.argv:assert not list(W.glob('*.gz'))
cpus=sorted(os.sched_getaffinity(0))
assert len(cpus)>=9
jobs=[]
for i in range(len(lanes)):
    with (W/f'lane-{i}.log').open('a')as stream:
        jobs.append(subprocess.Popen([sys.executable,'-ISB',P/'lane.py',str(i),str(cpus[i])],
            stdout=stream,stderr=subprocess.STDOUT))
start=time.monotonic()
while any(p.poll() is None for p in jobs):
    print(round(time.monotonic()-start),sum(p.suffix=='.gz'for p in W.iterdir()),[p.poll()for p in jobs],flush=True)
    time.sleep(10)
assert all(p.returncode==0 for p in jobs)
assert len(list(W.glob('*.gz')))==11250
for i,items in enumerate(lanes):
    assert (W/f'lane-{i}.log').read_text().strip().endswith(f'PASS {i} {len(items)}')
d.preflight()
print('PASS',flush=True)
