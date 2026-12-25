"""Frozen 450-case regression and a disjoint two-scene check."""
from pathlib import Path
import os,sys,json,gzip,csv,lzma,random,hashlib
from fractions import Fraction
from itertools import permutations,product
P=Path(__file__).resolve().parent
PR=Path(os.getenv('PAIR',P.parent/'x1_ch3_bridge_vs_exact_20261225')).resolve()
assert hashlib.sha256((PR/'pairdata.py').read_bytes()).hexdigest()=='94f351a40ab959e76339f88f0c52dd96841fa833dfaf64ed07ef74b0c0b4765d'
sys.path.insert(0,str(PR))
import pairdata as d
W=d.W
T=P/'tables'
F=d.S/'fresh50'
for line in (P/'adapters.sha256').read_text().splitlines():
    h,n=line.split('  ')
    d.pin(d.S/n,h)
d.pin(PR/'tables/paired.csv','6ba57b717902b81476ea7b1c5eff96a7aeec7b775ecf0d1df4a978fda5839612')
names=('Bridge','Zhou','Li','CAuWS','Yao')
def read(f):return json.loads(f.read_bytes())
def code(n):return tuple(Fraction(x,sum(n)) for x in n)
def generate():
    cases=d.cases.copy()
    used=set()
    for counts in read(F/'meta/prior_counts.json')+[v['counts'] for v in
          (read(F/'study/cases.json')|read(F/'meta/scale.json')|read(F/'meta/heat.json')|cases).values()]:
        used.update((code(a),code(b)) for a,b in zip(counts,counts[1:]))
    used.update((code((a,120-a)),code((b,120-b)))for a in range(36,85)for b in range(36,85))
    rng=random.Random(2512251321)
    # Preserve ranges. Use integer counts between old grid points and sample
    # ordered pairs without replacement. No outcome or feasibility filters.
    for k,r,dl in [(2,160,35),(4,120,19)]:
        if k==2:
            grid=[(a,r-a)for a in range(48,113)]
        else:
            grid=[(*p,120-sum(p))for p in product(range(12,49,6),repeat=3) if 12<=120-sum(p)<=48]
        pool=[(a,b)for a,b in permutations(grid,2) if (code(a),code(b)) not in used]
        for i,(a,b) in enumerate(rng.sample(pool,50),1):
            t=f'H{k}_{r}_{dl}_{i:02d}'
            cases[t]=dict(cases[f'N{k}_{r}_{dl}_01'],id=t,counts=[list(a),list(b)])
            assert (code(a),code(b)) not in used
            used.add((code(a),code(b)))
    assert len(cases)==550
    return cases

def dump(p,o):
    tmp=p.with_suffix('.tmp')
    s=json.dumps(o,separators=(',',':'),allow_nan=False,sort_keys=True)+'\n'
    if p.exists():assert p.read_text()==s
    else:
        tmp.write_text(s)
        tmp.replace(p)
def path(n,t,trial=0):return W/f'{n}_{trial}_{t}.gz'
def save(n,t,rec,serializer,trial=0):
    f=path(n,t,trial)
    assert not f.exists()
    b=json.dumps(rec,default=serializer,separators=(',',':'),allow_nan=False).encode()
    temp=f.with_suffix('.tmp')
    temp.write_bytes(gzip.compress(b,compresslevel=1,mtime=0))
    temp.replace(f)
def load(n,t,trial=0):
    r=json.loads(gzip.decompress(path(n,t,trial).read_bytes()))
    assert (r['arm'],r['tag'],r['trial'])==(n,t,trial)
    return r
def write(file,rows):
    T.mkdir(exist_ok=True)
    f=T/file
    with (lzma.open if file.endswith('.xz')else open)(f,'wt',encoding='utf8',newline='')as out:
        writer=csv.DictWriter(out,fieldnames=list(rows[0]),lineterminator='\n')
        writer.writeheader()
        writer.writerows(rows)
def csvread(p):
    with (lzma.open if p.suffix=='.xz'else open)(p,'rt',encoding='utf8',newline='')as stream:
        return list(csv.DictReader(stream))
if __name__=='__main__':
    dump(P/'cases.json',generate())
    print('450 original + 100 additional')
else:
    cases=read(P/'cases.json')
    assert len(cases)==550 and all(cases[t]==c for t,c in d.cases.items())
