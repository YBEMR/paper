"""Warm exact-search timings on fresh per-flow menu caches with reversed order."""
from pathlib import Path
import csv,gzip,sys,json,subprocess,time,gc
from functools import partial
R=Path(__file__).resolve().parents[1]
TABLE=R/'tables'
PANEL=json.loads((R/'check/frozen_profile.json').read_text())['confirmation']['holdout']

def run(dim):
    sys.path.insert(0,str(R/'src'))
    from worker import e,formal,registered_cases,budget4
    import standalone as third
    cases=registered_cases()
    ref=json.loads(gzip.decompress((R/'refs/third.json.gz').read_bytes()))
    tags=[t for t in PANEL if len(cases[t]['counts'][0])==dim]
    anchor='PLLI' if dim==2 else 'steady'
    order=['ch3','unaccelerated','ch4']
    items=[(0,anchor,a) for a in order]
    for rep,step in [(1,1),(2,-1)]:
        for t in tags[::step]:
            i=tags.index(t)
            for a in (order[i:]+order[:i])[::step]:
                items.append((rep,t,a))
    if dim==4:stream=e.records([cases[t] for rep,t,a in items])
    third.routing.select=third.select
    third.x.retime=third.compact
    original=budget4.ARMS['full']
    pruned=budget4.compact
    rows=[]
    for rep,t,a in items:
        if dim==2:stream=e.records([cases[t]])
        third.menu.cache_clear()
        budget4.ARMS['full']=budget4.replace(original,reuse=a!='unaccelerated')
        budget4.compact=third.compact if a=='unaccelerated' else pruned
        gc.collect()
        st=time.perf_counter()
        formal.solve_case=(third.solve if a=='ch3' else
                           partial(budget4.solve,arm='full',budget_ms=0,started=st))
        rec=next(stream)
        d=e.delivery(rec)
        sec=time.perf_counter()-st
        s=d['search']; r=ref[t]
        seeds=[v['id'] for v in s['events'] if v['stage'] in ('construct','complete_seed')]
        assert d['winner']==r['winner'] and d['jobs_hash']==r['jobs_hash']
        assert seeds==r['seeds'] and s['seeds_for_joint']==r['picks'] and s['joint_results']==r['tuned']
        assert s['local_hash']==r['local_hash'] and abs(d['certificate']['J']-r['J'])<1e-7
        print(rep,t,a,round(sec,4),flush=True)
        rows.append(dict(rep=rep,tag=t,algorithm=a,elapsed_s=sec,complete_match=1,winner=d['winner'],J=d['certificate']['J']))
        del d,rec,s
    with (TABLE/f'timing{dim}.csv').open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=rows[0]);w.writeheader();w.writerows(rows)
if __name__=='__main__':
    TABLE.mkdir(parents=True,exist_ok=True)
    if len(sys.argv)>1:run(int(sys.argv[1]))
    else:
        for d in [2,4]:
            subprocess.run([sys.executable,'-I','-S','-B',__file__,str(d)],check=True)
