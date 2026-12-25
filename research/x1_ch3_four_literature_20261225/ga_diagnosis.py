"""Bound the probability of one independently initialized, timing-feasible chromosome.
Drop all switches and all post conflicts. Reset both devices between disjoint triples.
The bound is only for the initial independent sampling, never the descendants.
"""
from pathlib import Path
import sys,math,collections,statistics
from functools import lru_cache
sys.path.insert(0,str(Path(__file__).resolve().parent))
from audit_lit import data,v,np,rv
from archive import parts,records,core

@lru_cache(None)
def choices(n):
    f=np.indices((12,)*n).reshape(n,-1)
    mass=np.prod(1+(f>=8).astype(np.int64),axis=0)
    assert mass.sum()==16**n
    return f,mass

@lru_cache(None)
def block(key,chunk):
    dur=rv.physics(key)[4]
    modes,weight=choices(len(chunk))
    a=b=0
    valid=True
    for (kind,start,due),f in zip(chunk,modes):
        u=f>=8
        t=np.maximum(start,np.where(u,b,a))+dur[kind,f]
        valid=valid&(t+2<=due)
        a=np.where(u,a,t)
        b=np.where(u,t,b)
    return int(weight[valid].sum())/16**len(chunk)

def bound(t):
    _,key,j,H,*_=data(t)
    terms=[]
    for i in range(0,len(j),3):
        start=int(j[i,4])
        triple=tuple((int(k),int(ready)-start,int(d)-start)for _,k,d,_,ready in j[i:i+3])
        p=block(key,triple)
        if p==0:return float('-inf')
        terms.append(math.log10(p))
    return math.fsum(terms)

def main():
    output=[]
    for path,tags,arms in parts():
        if arms!=core:continue
        for t,runs in records(path,tags,arms):
            reps=[r for r in runs if r['arm']=='Yao']
            assert len(reps)==5 and len(set(bool(r['proof']) for r in reps))==1
            proof=bool(reps[0]['proof'])
            by_run=[r['attempts'][0]for r in reps if r['attempts']]
            assert len({q['seed'] for q in by_run})==(0 if proof else 5)
            traces=[q['trace']for q in by_run]
            n=len(data(t)[2])
            log=bound(t)
            output.append(dict(tag=t,series=v.d.series(t),requests=n,prescreen=int(proof),
                initial_log10_upper=log,initial_100_any_log10_upper=min(0,log+2),
                replicas=len(traces),tested=sum(100*len(trace) for trace in traces),
                timed=sum(step[1]for trace in traces for step in trace),
                safe=sum(step[2]for trace in traces for step in trace),
                longest_prefix=max((step[0]for trace in traces for step in trace),default=''),
                solved_runs=sum(bool(r['winner']) for r in reps)))
    assert len(output)==550
    output.sort(key=lambda r:r['tag'])
    for h in (False,True):
        rows=[r for r in output if r['tag'].startswith('H')==h and r['replicas']]
        logs=[r['initial_log10_upper']for r in rows]
        print(h,len(rows),'trials',sum(r['tested'] for r in rows),'timed',sum(r['timed']for r in rows),
              'max prefix pct',max(100*r['longest_prefix']/r['requests'] for r in rows),
              'log10 median/max',statistics.median(logs),max(logs),
              'at most 1e-6',sum(l<=-6 for l in logs))
    v.write('random_init.csv',output)

if __name__=='__main__':main()
