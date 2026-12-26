"""Optional isolated cost of the supplement, conditional on an empty menu.
Measured after the main experiment. No calibration or solver output changes.
"""
import sys,time,csv,os,json,types,statistics
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from protocol_menu import ROOT,THREE,SLIM,d
from archive_menu import write
def process():
    with (ROOT/'tables/local_menus.csv').open() as f:menus=list(csv.DictReader(f))
    with (ROOT/'raw/local_cpu.csv').open() as f:samples=list(csv.DictReader(f))
    result=[]
    for m in menus:
        times=[int(r['cpu_ns'])/1000/int(r['reps']) for r in samples if all(
               r[k]==m[k] for k in ('counts','deadline_ms','tail_ms'))]
        assert len(times)==5 and min(times)>0
        result.append(dict(counts=m['counts'],deadline_ms=m['deadline_ms'],tail_ms=m['tail_ms'],
                           calls=m['calls'],depth=m['depth'],accepted=m['accepted'],
                           median_us=statistics.median(times),min_us=min(times),max_us=max(times)))
    assert len(samples)==5*len(menus)
    write('timing_split.csv',result)
    print('PASS microbenchmark',len(result))
def measure():
    os.sched_setaffinity(0,{min(os.sched_getaffinity(0))})
    sys.path.insert(0,str(d.F))
    import run
    sys.path[:0]=[str(ROOT),str(THREE),str(SLIM)]
    import timed,three,unified
    timed.e.config(2)
    # Feed the fixed empty return value into the actual generator. This
    # removes the pre-existing quota scan, retaining the exact extra code.
    fn=unified.generate
    supplement=types.FunctionType(fn.__code__,dict(fn.__globals__,build_menu=lambda *args:()))
    with (ROOT/'tables/local_menus.csv').open() as f:menus=list(csv.DictReader(f))
    rows=[]
    for z in range(5):
        for m in (menus if z%2==0 else reversed(menus)):
            n=tuple(json.loads(m['counts']))
            assert len(n)==2
            dl=int(m['deadline_ms'])*10
            tail=int(m['tail_ms'])*10
            assert not three.build_menu(n,dl,tail)
            log=[];seq=supplement(n,dl,tail,{},log)
            assert len(seq)==int(m['accepted']) and log[0]['edges']==int(m['edges'])
            reps=300
            start=time.process_time_ns()
            for _ in range(reps):supplement(n,dl,tail,{},[])
            elapsed=time.process_time_ns()-start
            rows.append(dict(counts=m['counts'],deadline_ms=m['deadline_ms'],tail_ms=m['tail_ms'],
                             trial=z+1,reps=reps,cpu_ns=elapsed))
    with (ROOT/'raw/local_cpu.csv').open('w',newline='') as f:
        w=csv.DictWriter(f,list(rows[0]),lineterminator='\n')
        w.writeheader();w.writerows(rows)
if __name__=='__main__':
    if '--measure' in sys.argv:measure()
    process()
