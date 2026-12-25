"""Additional within-case path limits. No cross-arm solution or timing reuse."""
from pathlib import Path
import sys
P=Path(__file__).resolve().parent
sys.path.insert(0,str(P))
from monitor import D,load
import mpf as mp
from mpf import *
import itertools
def once(c,q):
    local.modes=recommended.assignment;st.menu=experiment.menu
    v=mp.lean(c,f'R8x{q}',True)
    assert v.get('tuned',0)<=q and v.get('local',0)<=8*len(c['counts']) and v.get('checks',0)<=384
    return v
def pathrun(k,i,stride):
    launch(k)
    warm=json.load(open(ROOT/'cases.json'))[f'L{k}_120_01']
    for q in range(1,5):once(warm,q)
    rng=random.Random(2227612+k)
    orders=list(itertools.permutations([1,2,3,4]));rng.shuffle(orders)
    tags=[]
    for group in [main,scales,heat]:
        g=sorted(t for t,c in group.items()if len(c['counts'][0])==k)
        rng.shuffle(g);tags.extend(g)
    jobs=list(enumerate(tags))[i::stride]
    t0=time.perf_counter()
    for z,(u,t)in enumerate(jobs):
        if output('Paths',t).exists():continue
        rows={};plans={}
        for j,q in enumerate(orders[u%len(orders)]):
            name=f'Limit{q}'
            v=once(test[t],q);v.update(tag=t,arm=name,order=j)
            if v['winner']:
                plan=v.pop('plan');plans[v['winner']]=plan
            rows[name]=v
        r=load(output('Scale' if t in scales else 'Both',t))
        assert (rows['Limit4']['winner'],rows['Limit4']['status'])==(r['winner'],r['status']),t
        if t in ablate:
            assert rows['Limit1']['winner']==load(output('Ablation',t))['First']['winner']
        write('Paths',t,dict(results=rows,plans=plans))
        if z%5==4 or z+1==len(jobs):print(z+1,len(jobs),t,round(time.perf_counter()-t0,2),flush=True)
if __name__=='__main__':pathrun(*map(int,sys.argv[1:]))
