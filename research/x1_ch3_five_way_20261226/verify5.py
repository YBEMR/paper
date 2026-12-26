"""Rebuild each calendar and audit each distinct returned schedule independently."""
from pathlib import Path
import sys,time,collections,math
sys.path.insert(0,str(Path(__file__).resolve().parent))
from protocol5 import v,d,F,L,orders,key,kdim,cases,jobs,methods
from archive5 import parts,read
import verify450 as ga
from verify450 import base,rv,np,summary
assert not {'solver','standalone','factorial','yao','joiner','cauws'}.intersection(sys.modules)

def normalize(a):
    if a['arm']!='Bridge':return a
    b=a['row']
    return dict(a,**{k:b[k]for k in ['jobs','status','winner','inlet','cpu','wall']},proof=b.get('proof'))

def audit(t,batch,cache):
    runs=[normalize(x) for x in batch['runs']]
    assert [(a['arm'],a['trial'])for a in runs]==jobs(t)
    assert len(set(a['jobs'] for a in runs))==1
    proof=next(x['proof'] for x in runs if x['arm']=='GE')
    assert all(a['proof']==proof for a in runs if a['arm']!='Bridge')
    reasons=set()
    solved=False
    for a in runs:
        n=a['arm']
        r=a['trial']
        reason,win=base.check(t,a,cache)
        if reason:reasons.add(reason)
        if n=='GE' and not proof:
            pop=ga.random_pop(key(t,r),len(base.data(t)[2]))
            initial=ga.digest(pop)
            p=ga.earliest(t)
            if p is not None:pop[0]=p[:,0]
            seen=ga.check_ga(t,r,n,a,initial,ga.digest(pop),cache)
            assert win==bool(seen)
            if seen:assert abs(cache[t,seen]['J']-a['cert'][a['winner']]['J'])<1e-6
        solved=solved or win
    c,k,j,H,pk,up,inlet,cl,ini=base.data(t)
    lo,last=summary.relaxed(c)if kdim(t)==2 else(None,None)
    assert not (solved and (reasons or lo==0))
    label='feasible'if solved else 'infeasible_relaxed'if lo==0 else 'proven_infeasible'if reasons else 'unknown'
    return dict(tag=t,series=d.series(t),jobs=rv.digest(j),requests=len(j),
        horizon_ticks=H,history_peak_C=pk,history_upper_C=up,inlet_C=inlet,
        relaxed=lo,last_step=last,proofs='|'.join(sorted(reasons)),classification=label)

def run(watch):
    pending=dict(parts())
    cache={}
    check={}
    while pending:
        ready=[p for p in pending if p.is_file()]
        if not ready:
            if not watch:raise ValueError(list(pending))
            time.sleep(12)
        for p in ready:
            for t,b in read(p,pending.pop(p)):
                assert t not in check
                check[t]=audit(t,b,cache)
            print('verified',p.name,len(check),len(cache),flush=True)
    assert set(check)==set(cases)==set(orders)
    for src in (F,L):
        prev={r['tag']:r for r in v.csvread(src/'tables/feasibility.csv')}
        for t,a in check.items():
            assert all(str(a[f])==prev[t][f] for f in ('jobs','requests','classification'))
    print('PASS',len(check),len(cache),max(x['error_J']for x in cache.values()),
          collections.Counter(a['classification'] for a in check.values()))
    for a in cache.values():a['methods']='|'.join(sorted(a['methods']))
    v.write('certificates.csv.xz',[cache[k] for k in sorted(cache)])
    v.write('feasibility.csv',[check[t]for t in sorted(check)])

if __name__=='__main__':run('--watch'in sys.argv)
