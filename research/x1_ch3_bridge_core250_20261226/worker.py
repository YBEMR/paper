"""All five main calls, seed checks and timing repeats share one logical CPU per input."""
from pathlib import Path
import sys,os,subprocess,time,collections
sys.path.insert(0,str(Path(__file__).resolve().parent))
from core import v,d,W,kdim,work,orders,dest,jobs,cases,P
k,cpu=map(int,sys.argv[1:])
os.sched_setaffinity(0,{cpu})
child=subprocess.Popen([sys.executable,'-ISB',P/'bridge.py',str(k)],stdin=subprocess.PIPE,
                       stdout=subprocess.PIPE,bufsize=1,text=True)
try:
    import factorial as ga
    import zl_run as zl
    import cauws as ca
    assert ca.solve is zl.solve is ga.solve
    assert ca.ind.fit_block is ca.m.orig_fit
    ga.prepare(k)
    zl.compare(k)
    ca.stats=collections.Counter()
    ca.ind.fit_block(ca.np.array([[0,0,350,0,3]]),ca.px.dur,ca.px.inc,ca.np.array([0,0]),
                     ca.np.array([6,11]),(),None,time.perf_counter()+5)
    assert child.stdout.readline().strip()==f'warm {k}'
    assert child.stdout.readline().strip()=='ready'
    v.cases.update(cases)
    print('ready',k,cpu,flush=True)
    for t in work[k]:
        lock=W/('owner-'+t)
        try:
            with lock.open('x')as out:print(cpu,file=out)
        except FileExistsError:
            continue
        assert kdim(t)==k
        print('begin',t,flush=True)
        for a,r,rep in jobs(t):
            path=dest(t,a,r,rep)
            if path.exists():continue
            start=time.monotonic()
            if a=='Bridge':
                child.stdin.write(f'{t} {rep}\n')
                child.stdin.flush()
                assert child.stdout.readline().strip()=='ok '+t
            else:
                v.W=W/f'rep{rep}'
                if a in ('Zhou','Li'):
                    zl.arm=a
                    gen=zl.generate
                elif a=='CAuWS':
                    gen=ca.generate
                else:
                    assert a=='GE'
                    gen=ga.variant(a)
                ga.solve(t,a,gen,r)
            assert path.is_file()
            print('done',t,a,r,rep,round(time.monotonic()-start,6),flush=True)
        print('complete',t,flush=True)
finally:
    child.stdin.close()
    rc=child.wait()
assert rc==0
print('PASS',k,cpu,flush=True)

