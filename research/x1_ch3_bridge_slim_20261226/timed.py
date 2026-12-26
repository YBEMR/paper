"""Paired fresh solves, no memoization of decisions between calls."""
import gzip, json, sys, os
from pathlib import Path
P=Path(__file__).resolve().parent
sys.path.insert(0,str(P))
from design_slim import d, R, cases, dim, order, work, W, REPS, file
sys.path[:0]=[str(d.B),str(d.F),str(R)]
import batch as b, joiner, run, repair, slim
from method import s,e,cm,px,np
assert Path(joiner.__file__)==d.B/'joiner.py' and Path(repair.__file__)==R/'repair.py'
assert Path(slim.__file__)==P/'slim.py'
assert Path(s.__file__)==d.O/'solver.py' and Path(e.__file__)==d.S/'support/engine.py'
assert b.OLD==d.O and b.origin.UP==d.S and joiner.cm is repair.cm is slim.cm is cm
assert slim.NORMAL==383 and repair.NORMAL==382
solvers=dict(Bridge=joiner.solve,Retry=repair.solve,Slim=slim.solve)

def warm(k):
    run.warm(k)
    assert e.K==k
    assert np.all(px.dur[:,7]==px.dur[:,:8].min(axis=1)) and np.all(px.dur[:,11]==px.dur[:,8:].min(axis=1))

def serial(a):
    return json.dumps(a,default=cm.serial,separators=(',',':'),allow_nan=False)

def one(t,cpu):
    # Keep the complete solver payload once per arm. Compare every byte of
    # non-timing results on repeats, including failures and every candidate.
    static={}
    calls=[]
    for r in REPS:
        for pos,arm in enumerate(order(t,r),1):
            row,plans,cert=solvers[arm](cases[t],'Guard')
            assert row['checks']<=384 and len(row['after'])<=4 and len(cert)<=8
            times={k:row.pop(k) for k in ('cpu','wall','extra_ns','retry_ns') if k in row}
            calls.append(dict(arm=arm,trial=r+1,position=pos,**times))
            payload=serial(dict(row=row,plans=plans,cert=cert))
            assert static.setdefault(arm,payload)==payload,(t,r,arm)
    data=dict(tag=t,cpu=cpu,calls=calls,outputs={k:json.loads(z) for k,z in static.items()})
    dst=file(t)
    assert not dst.exists()
    tmp=dst.with_suffix('.tmp')
    tmp.write_bytes(gzip.compress(serial(data).encode(),compresslevel=1,mtime=0))
    tmp.replace(dst)

def worker(k,cpu):
    os.sched_setaffinity(0,{cpu})
    warm(k)
    for t in work[k]:
        try:
            with (W/('owner-'+t)).open('x') as out:print(cpu,file=out)
        except FileExistsError:continue
        assert dim(t)==k
        one(t,cpu)
        print('done',t,flush=True)
    print('PASS',k,cpu,flush=True)

if __name__=='__main__':worker(*map(int,sys.argv[1:]))
