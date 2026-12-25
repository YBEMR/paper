"""Generate all test cases before scheduling. Nothing is discarded after solving."""
from pathlib import Path
from fractions import Fraction
from itertools import permutations,product
import json,random,os,hashlib,csv
P=Path(__file__).resolve().parent
UP=Path(os.environ.get('FRESH50',P.parent/'x1_ch3_fresh50_20261225')).resolve()
F=UP/'fresh50'
S=UP/'support'
def digest(f):return hashlib.sha256(f.read_bytes()).hexdigest()
def check():
    for row in (P/'upstream.sha256').read_text().splitlines():
        h,f=row.split('  ')
        assert digest(UP/f)==h,f
def read(f):return json.loads(f.read_bytes())
def write(path,x):
    content=json.dumps(x,sort_keys=True,separators=(',',':'),ensure_ascii=False)+'\n'
    if path.exists():assert path.read_text()==content,path
    else:path.write_text(content)
def generate():
    check()
    base=read(F/'study/cases.json')
    old=read(F/'meta/prior_counts.json')+[c['counts'] for c in (base|read(F/'meta/scale.json')|read(F/'meta/heat.json')).values()]
    def unit(n):return tuple(Fraction(i,sum(n)) for i in n)
    prior={(unit(a),unit(b)) for seq in old for a,b in zip(seq,seq[1:])}
    out={k:v for k,v in base.items() if k.startswith(('F2_120_19_','F2_160_35_'))}
    rng=random.Random(251225734)
    for k,rates in [(2,[120]),(2,[160]),(4,[120,160])]:
        r=rates[0]
        if k==2: grid=[(i,r-i) for i in range(3*r//10,7*r//10+1)]
        else:grid=[tuple(z*r//10 for z in n)for n in product(range(1,5),repeat=4)if sum(n)==10]
        xs={n:unit(n)for n in grid}
        pool=[(a,b)for a,b in permutations(grid,2)if (xs[a],xs[b])not in prior]
        print(k,r,len(pool),'available')
        pairs=rng.sample(pool,50)
        prior.update((xs[a],xs[b])for a,b in pairs)
        for i,(a,b) in enumerate(pairs,1):
            proto=base[f'F{k}_120_35_01']
            for rate in rates:
                for dl in ([19,35] if rate==120 else [35]):
                    name=f'N{k}_{rate}_{dl}_{i:02d}'
                    counts=[[i*rate//r for i in n]for n in (a,b)]
                    assert all(sum(n)==rate for n in counts)
                    out[name]=dict(proto,id=name,counts=counts,deadline_ms=dl)
            if k==2 and r==120:
                seq=[a,b]
                for _ in range(6):
                    seq.append(rng.choice([n for n in grid if seq[-1]!=n and (xs[seq[-1]],xs[n])not in prior]))
                name=f'L8_{i:02d}'
                out[name]=dict(proto,id=name,counts=list(map(list,seq)),deadline_ms=35)
    assert len(out)==450
    write(P/'inputs.json',out)
def tasks():
    cases=read(P/'inputs.json')
    jobs=[]
    for t,c in sorted(cases.items()):
        k=len(c['counts'][0])
        if t.startswith('F'):
            arms='Both NoCount NoTail Regular Keep2 Flat Simple Simple2 Two DP2 NoLocal'
            jobs.append((k,'rules',t,80,arms.split()))
        if t.startswith('F2_160'):
            for cap in [74,76,78,80]:
                jobs.append((k,'heat',t,cap,'Both Two ColdRank ColdDP Cold'.split()))
        if not t.startswith('F'):
            arms='Both Two DP2'
            if t.startswith('N2_120_19'):arms+=' Regular Keep2 Simple Simple2 NoTail NoCount'
            if t.startswith(('N4_120_35','N2_120_35')):arms+=' ColdRank ColdDP Cold'
            jobs.append((k,'new',t,80,arms.split()))
    rng=random.Random(251225735)
    rng.shuffle(jobs)
    for j in jobs:rng.shuffle(j[-1])
    return jobs
if __name__=='__main__':
    generate()
    jobs=tasks()
    write(P/'order.json',jobs)
    print(len(jobs),sum(len(j[-1])for j in jobs),digest(P/'inputs.json'))
