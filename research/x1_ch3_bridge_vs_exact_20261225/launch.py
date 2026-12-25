"""Two independent interpreters per lane; only one is solving a test at a time."""
import os,sys,subprocess,time,json
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import pairdata as d
d.preflight()
d.W.mkdir(exist_ok=True,parents=True)
assert not list(d.W.glob('*.gz')) and not list(d.W.glob('native-*'))
cpus=sorted(os.sched_getaffinity(0))
assert len(cpus)>=8
assert json.loads((d.P/'order.json').read_bytes())==json.loads(json.dumps(d.schedule()))
subprocess.run(['sha256sum','-c','design.sha256'],check=True,cwd=d.P)
start=time.monotonic()
workers=[]
for i in range(8):
    with (d.W/f'lane-{i}.log').open('w') as out:
        workers.append(subprocess.Popen([sys.executable,'-ISB',d.P/'official.py',str(i),str(cpus[i])],
                                        stdout=out,stderr=subprocess.STDOUT))
while any(p.poll() is None for p in workers):
    print(round(time.monotonic()-start),'s',len(list(d.W.glob('Exact-*.gz'))),
          len(list(d.W.glob('Bridge-*.gz'))),[p.poll() for p in workers],flush=True)
    time.sleep(10)
assert all(p.returncode==0 for p in workers)
assert len(list(d.W.glob('*.gz')))==1800
d.preflight()
print('PASS 1800',flush=True)
