"""Generate a disjoint set of ordered scene pairs from the pinned paired experiment."""
import itertools, random, json, hashlib, sys
from pathlib import Path
R = Path(__file__).resolve().parent
def generate(path):
    raw=Path(path).read_bytes()
    assert hashlib.sha256(raw).hexdigest()=='81959c31ab1eeee7a7d31817de415a508b18e0350b5c938c259aac6938d6afee'
    source=json.loads(raw)
    C=source.copy()
    for k in (2,4):
        grid=[(i,20-i) for i in range(6,15)] if k==2 else [tuple(2*v for v in a) for a in itertools.product(range(1,5),repeat=4) if sum(a)==10]
        old={tuple(tuple(a//6 for a in row) for row in source[f'L{k}_120_{i:02d}']['counts']) for i in range(1,31)}
        rest=[p for p in itertools.permutations(grid,2) if p not in old]
        assert len(old)==30 and len(rest)==len(grid)*(len(grid)-1)-30
        rng=random.Random(2026122500+k)
        pairs=rng.sample(rest,30)
        for i,pp in enumerate(pairs,1):
            def add(tag,ps,n):
                t='U'+tag
                C[t]=dict(source[tag],id=t,counts=[[a*n//20 for a in row] for row in ps])
            for n in (80,120,160):
                add(f'L{k}_{n}_{i:02d}',pp,n)
            for d in (19,25):
                add(f'D{k}_{d}_{i:02d}',pp,120)
            if k==2:
                seq=list(pp)
                for s in range(3,9):
                    seq.append(rng.choice([p for p in grid if p!=seq[-1]]))
                    if s>=7:add(f'S{s}_{i:02d}',seq,120)
    assert len(C)==len({json.dumps(dict(v,id=None),sort_keys=True) for v in C.values()})==862
    return C
def timed(t):
    tag=t.removeprefix('U')
    return (tag.startswith(('L','D','S7_','S8_')) and int(tag[-2:])<=3) or tag in ['A0_35','A2600_35','A2600_40','H10_80']
if __name__=='__main__':
    C=generate(sys.argv[1])
    tags=sorted(filter(timed,C))
    assert len(tags)==76
    for fn,data in [('cases.json',C),('timed.json',tags)]:
        b=(json.dumps(data,sort_keys=True,separators=(',',':'))+'\n').encode()
        (R/fn).write_bytes(b)
        print(fn,len(data),hashlib.sha256(b).hexdigest())
