"""Run five paired, sequential calls on this CPU, with isolated imports for Bridge."""
import os,sys,time,subprocess
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from design450 import P,W,v,lanes,filename,kdim
lane,cpu=map(int,sys.argv[1:3])
os.sched_setaffinity(0,{cpu})
k=kdim(lanes[lane][0][0])
worker=subprocess.Popen([sys.executable,'-ISB',v.PR/'candidate.py',str(k)],
    stdin=subprocess.PIPE,stdout=subprocess.PIPE,bufsize=1,text=True)
try:
    from factorial import prepare,variant,solve
    prepare(k)
    assert worker.stdout.readline().strip()==f'warm {k}'
    assert worker.stdout.readline().strip()=='ready'
    print('ready',lane,cpu,k,flush=True)
    start=time.perf_counter()
    for j,(t,r,order)in enumerate(lanes[lane],1):
        assert kdim(t)==k
        for a in order:
            if filename(t,r,a).is_file():continue
            if a=='Bridge':
                worker.stdin.write(f'{t} {r}\n')
                worker.stdin.flush()
                assert worker.stdout.readline().strip()=='ok '+t
            else:
                solve(t,a,variant(a),r)
            assert filename(t,r,a).is_file()
        print(j,t,r,','.join(order),round(time.perf_counter()-start,2),flush=True)
finally:
    worker.stdin.close()
    status=worker.wait()
assert status==0
print('PASS',lane,len(lanes[lane]),flush=True)
