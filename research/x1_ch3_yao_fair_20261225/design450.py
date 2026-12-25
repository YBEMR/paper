"""Inputs, pins and balanced timing orders. No solver imports."""
import sys,os,hashlib,json,random
from pathlib import Path
P=Path(__file__).resolve().parent
L=Path(os.environ.get('LIT',P.parent/'x1_ch3_four_literature_20261225')).resolve()
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
assert sha(L/'SHA256SUMS')=='46ef9a736c7de14cb2d8ce53d2c5988668342ca4c70bd40c61c566e99992a57f'
manifest={q:h for h,q in (s.split('  ') for s in (L/'SHA256SUMS').read_text().splitlines())}
for q,h in manifest.items():
    if q.endswith(('.py','.json','.sha256')) or q in ['tables/calls.csv','tables/feasibility.csv']:
        assert sha(L/q)==h,q
sys.path.insert(0,str(L))
import inputs as v
d=v.d
d.pin(v.PR/'candidate.py','a470a76b67fe2018f35e3413d976f28adf6221a9f80c0ecf9a47424a32a77f0b')
d.pin(v.PR/'identity.json','f2d8aee9659f0148519bdd3a993c2d142a155a081aea2d819b3b38b4404b1ea0')
cases=d.cases
assert len(cases)==450 and all(cases[t]==v.cases[t] for t in cases)
W=v.W
v.T=P/'tables'
raw=P/'raw'
arms=['R','E','G','GE','Bridge']
seeds=list(range(5))
groups=sorted({d.series(t)for t in cases})
def key(t,r):return int.from_bytes(hashlib.sha256(f'X1-Yao-251225:{t}:{r}'.encode()).digest()[:4],'big')
def kdim(t):return len(cases[t]['counts'][0])
def orders():
    rng=random.Random(202612250903)
    lanes=[[] for _ in range(9)]
    for group in groups:
        tags=sorted(t for t in cases if d.series(t)==group)
        assert len(tags)==50
        work=[]
        for t in tags:
            order=rng.sample(arms,len(arms))
            for r in seeds:
                work.append([t,r,order[r:]+order[:r]])
        rng.shuffle(work)
        pool=[0,1,2] if kdim(tags[0])==2 else [3,4,5,6,7,8]
        off=rng.randrange(len(pool))
        for i,x in enumerate(work):lanes[pool[(i+off)%len(pool)]].append(x)
    for a in lanes:rng.shuffle(a)
    return lanes
lanes=orders()
loc={(t,r):(i,j,order)for i,l in enumerate(lanes)for j,(t,r,order)in enumerate(l)}
assert len(loc)==len({key(t,r) for t,r in loc})==2250
def filename(t,r,n):return d.filename(t,r,n)if n=='Bridge'else v.path(n,t,r)
def load(t,r,n):return d.load(t,r,n)if n=='Bridge'else v.load(n,t,r)
if __name__=='__main__':
    v.dump(P/'order.json',lanes)
    d.preflight()
    print([len(q) for q in lanes])
