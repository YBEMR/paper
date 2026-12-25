"""Pre-outcome sample. Each stratum shares a normalized pair across rates and deadlines."""
from fractions import Fraction as F
from itertools import product,permutations
import csv,json,hashlib,random
from pathlib import Path
P=Path(__file__).resolve().parent;R=P.parent
load=lambda path:json.loads(path.read_bytes())
def write(p,s):
    f=P/p
    if f.exists():assert f.read_bytes()==s.encode('utf-8'),str(f)
    else:f.write_text(s,encoding='utf-8')
def save(p,v):write(p,json.dumps(v,ensure_ascii=False,sort_keys=True,indent=1)+'\n')
def design():
    old=load(R/'cases.json')
    path=P/'meta'/'prior_counts.json'
    if not path.exists():
        base=[v['c'] for v in load(R/'simplify/inputs_s.json').values()]+list(load(R/'simplify/checkcases.json').values())+list(old.values())+list(load(R/'exact/pilot/algorithm/cases.json').values())
        save('meta/prior_counts.json',[v['counts']for v in base if 'counts'in v])
    oldflows=load(path);oldpair=set()
    for a in oldflows:
        xs=[tuple(F(i,sum(n))for i in n)for n in a]
        oldpair.update(zip(xs,xs[1:]))
    main={};scale={};pairs={};heat={t:c for t,c in old.items()if t[0]in'ABH'};assert len(heat)==22
    for k,den in [(2,40),(4,10)]:
        proto=old[f'L{k}_120_01']
        grid=[v for v in product(range(12,29) if k==2 else range(1,5),repeat=k)if sum(v)==den]
        def used(p):return tuple(tuple(F(x,den)for x in v)for v in p)in oldpair
        pool=[p for p in permutations(grid,2)if not used(p)]
        seed=2026122510+k
        pick=random.Random(seed).sample(pool,50)
        print(k,len(grid),len(pool),len(pick))
        pairs[str(k)]=dict(grid=grid,den=den,seed=seed,pool=pool,pick=pick)
        sr=random.Random(2026122530+k)
        for i,(a,b)in enumerate(pick,1):
            for l,dl in [(80,35),(120,35),(160,35),(120,19),(120,25)]:
                t=f'F{k}_{l}_{dl}_{i:02d}'
                counts=[[x*l//den for x in n]for n in (a,b)]
                assert all(sum(v)==l for v in counts) and not used((a,b))
                main[t]=dict(proto,id=t,counts=counts,deadline_ms=dl)
            if k==2:
                v=[a,b]
                for n in range(3,9):
                    v.append(sr.choice([a for a in grid if a!=v[-1]]))
                    t=f'Q{n}_{i:02d}'
                    scale[t]=dict(proto,id=t,counts=[[3*x for x in o]for o in v])
    assert len(main)==500 and len(scale)==300
    assert len({json.dumps({k:v for k,v in c.items()if k!='id'},sort_keys=True)for c in (main|scale).values()})==800
    save('study/cases.json',main);save('meta/sampling.json',pairs);save('meta/scale.json',scale);save('meta/heat.json',heat)
    save('meta/mechanism.json',sorted(t for t in main if t.startswith(('F2_120_35_','F2_160_35_','F4_120_35_'))))
if __name__=='__main__':design()
