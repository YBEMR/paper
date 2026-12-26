"""Frozen inputs and balanced order of the five main calls. No solver imports."""
import os,sys,hashlib,random,json
from pathlib import Path
P=Path(__file__).resolve().parent
F=Path(os.environ.get('FAIR',P.parent/'x1_ch3_yao_fair_20261225')).resolve()
def check(p,h):
    assert hashlib.sha256(p.read_bytes()).hexdigest()==h,p
check(F/'SHA256SUMS','c4d898159b8748b49e09e74eb2d62bbac701a525b4a3956c6bf097a9b53a8bdd')
for line in (F/'SHA256SUMS').read_text().splitlines():
    h,p=line.split('  ')
    if p.endswith(('.py','.json','.sha256')) or p in ('tables/feasibility.csv','tables/calls.csv.xz','env.sh'):
        check(F/p,h)
sys.path.insert(0,str(F))
import design450 as y
from design450 import d,v,W,cases,kdim,key,L,groups
v.T=P/'tables'
methods=['Bridge','Zhou','Li','CAuWS','GE']
def jobs(t):
    return [(n,0)for n in orders[t]]+[('GE',r)for r in range(1,5)]
def datafile(t,n,r):
    return d.filename(t,r,n) if n=='Bridge' else v.path(n,t,r)
def result(t,n,r):
    return d.load(t,r,n) if n=='Bridge' else v.load(n,t,r)
def sequence():
    rng=random.Random(2026122601)
    work={2:[],4:[]}
    perm={}
    # Start long streams early. Shuffle inputs in each stratum. Every five
    # inputs occupy each main call position once per method.
    for g in ['L8','N2_120_35','N2_160_35','F2_160_35','N2_120_19','F2_120_19',
              'N4_160_35','N4_120_35','N4_120_19']:
        tags=sorted(t for t in cases if d.series(t)==g)
        assert len(tags)==50
        rng.shuffle(tags)
        for i,t in enumerate(tags):
            if i%5==0:order=rng.sample(methods,5)
            perm[t]=order[i%5:]+order[:i%5]
            work[kdim(t)].append(t)
    assert set(perm)==set(cases) and [len(x) for x in work.values()]==[300,150]
    return perm,work
orders,work=sequence()
if __name__=='__main__':
    d.preflight()
    v.dump(P/'order.json',{str(k):[[t,orders[t]] for t in a]for k,a in work.items()})
