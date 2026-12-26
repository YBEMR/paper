"""Seeded paired inputs and run manifest. No scheduling code is imported here."""
import hashlib, sys, os, json, collections, itertools, gzip
from pathlib import Path
P=Path(__file__).resolve().parent
V=Path(os.getenv("FIVE",P.parent/"x1_ch3_five_way_20261226")).resolve()
def pin(p,h):
    assert hashlib.sha256(p.read_bytes()).hexdigest()==h,p
pin(V/'SHA256SUMS','f22d815ef8c2c30465297664065e249434848d5e63e7e4e8e4c6a2ae845e568e')
for line in (V/'SHA256SUMS').read_text().splitlines():
    h,f=line.split('  ')
    if f.endswith(('.py','.sh')):pin(V/f,h)
sys.path[:0]=[str(V),os.environ['X1_LIBS']]
from protocol5 import d,v,W,key,methods
v.T=P/'tables'
groups=['C2_128_35','C2_160_35','C2_128_19','C4_128_19','L8_128_35']
rates=(80,96,112,128,144,160)
def number(t):return int(t.rsplit('_',1)[1])
def kdim(t):return 4 if t.startswith('C4_') else 2
def jobs(t):
    seq=[(n,0,0) for n in orders[t]]+[('GE',r,0)for r in range(1,5)]
    if number(t)<=10:
        for rep in (1,2):
            seq.extend((n,0,rep)for n in orders[t])
    return seq
def dest(t,n,r,rep):
    if n=='Bridge':return d.filename(t,rep,n)
    return W/f'rep{rep}'/f'{n}_{r}_{t}.gz'
def get(t,n,r,rep):
    row=json.loads(gzip.decompress(dest(t,n,r,rep).read_bytes()))
    assert (row['arm'],row['tag'],row['trial'])==(n,t,rep if n=='Bridge' else r)
    return dict(row,repeat=rep)

def history():
    F=v.F
    seq=v.read(F/'meta/prior_counts.json')
    for obj in [v.cases,v.read(F/'study/cases.json'),v.read(F/'meta/heat.json'),
                v.read(F/'meta/scale.json'),v.read(d.S/'support/cases.json')]:
        seq.extend(c['counts'] for c in obj.values() if 'counts'in c)
    # Conservative: include any consecutive pair in the archived traces.
    return {(tuple(a),tuple(b))for x in seq for a,b in zip(x,x[1:])}
def project(vec,rate):
    # Minimum squared rounding error with exact sum and lexicographic tie break.
    k=len(vec)
    low,high=(3,7)if k==2 else(1,4)
    lower,upper=(low*rate+9)//10,high*rate//10
    z=[lower]*k
    for _ in range(rate-k*lower):
        i=min((i for i in range(k)if z[i]<upper),key=lambda i:(128*z[i]-rate*vec[i],-i))
        z[i]+=1
    return tuple(z)
def generate():
    import numpy as np
    assert np.__version__=='1.26.4'
    rand=[np.random.Generator(np.random.PCG64(s))for s in np.random.SeedSequence(20261226).spawn(5)]
    prior=history()
    data={};meta={};orders={};work={2:[],4:[]}
    for k,rng in [(2,rand[0]),(4,rand[1])]:
        grid=([(x,128-x) for x in range(39,90)] if k==2 else
            [(*x,128-sum(x)) for x in itertools.product(range(13,52),repeat=3) if 13<=128-sum(x)<=51])
        def choose(r):return grid[int(r.integers(len(grid)))]
        seen=set(); kept=[];reject=collections.Counter()
        while len(kept)<50:
            a,b=choose(rng),choose(rng)
            ps={r:(project(a,r),project(b,r))for r in rates}
            if any(x==y for x,y in ps.values()):reject['constant']+=1;continue
            if any(p in seen for p in ps.values()):reject['duplicate']+=1;continue
            if any(ps[r]in prior for r in [128,160]):reject['prior']+=1;continue
            seen.update(ps.values());kept.append(ps)
            i=len(kept)
            for g in groups:
                if kdim(g+'_01')!=k:continue
                _,rate,dl=g.split('_')
                seq=list(ps[int(rate)])
                if g.startswith('L8'):
                    while len(seq)<8:
                        n=choose(rand[2])
                        if seq[-1]!=n:seq.append(n)
                t=f'{g}_{i:02d}'
                data[t]=dict(v.cases[f'N{k}_120_35_01'],counts=seq,id=t,deadline_ms=int(dl))
        meta[k]=dict(pool=len(grid),reject=dict(reject),pairs=kept,
                     old={r:sum(p[r] in prior for p in kept) for r in rates})
    rng=rand[3]
    for g in ['L8_128_35','C2_128_35','C2_160_35','C2_128_19','C4_128_19']:
        tags=sorted(t for t in data if d.series(t)==g)
        rng.shuffle(tags)
        for i,t in enumerate(tags):
            if not i%5:cycle=rng.permutation(methods).tolist()
            orders[t]=cycle[i%5:]+cycle[:i%5]
        # Submit the heaviest cases with two repeated timings early.
        work[kdim(t)].extend(sorted(tags,key=lambda t:number(t)>10))
    for f,obj in [('cases.json',data),('sampling.json',meta),('sequence.json',dict(work=work,orders=orders))]:
        v.dump(P/f,obj)
    print('Generated',len(data),[(k,m['reject'],m['old'])for k,m in meta.items()])

if __name__=='__main__':generate()
cases=v.read(P/'cases.json')
seq=v.read(P/'sequence.json')
orders=seq['orders']
work={int(k):a for k,a in seq['work'].items()}
assert not set(cases)&set(v.cases)
assert len(cases)==250 and set(cases)==set(orders)==set(work[2]+work[4])
assert len({key(t,r)for t in cases for r in range(5)})==1250
assert len({dest(t,*job)for t in cases for job in jobs(t)})==2750
for g in groups:
    subset=[t for t in cases if d.series(t)==g]
    assert len(subset)==50
    for j in range(5):assert collections.Counter(orders[t][j]for t in subset)==dict.fromkeys(methods,10)
if __name__=='__main__':d.preflight()

