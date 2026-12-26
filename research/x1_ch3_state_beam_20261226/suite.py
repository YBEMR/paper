"""Two-class X1 cases. Input generation has no solver dependency."""
import sys, os, json, hashlib, random, csv
from pathlib import Path
ROOT=Path(__file__).resolve().parent
P=Path(os.environ['PROBE'])
sys.path.insert(0,str(P))
from inputs_probe import S,Z,sha,read,write,cross,project,orig,m,tp
assert sha(P/'SHA256SUMS')=='df1c92db5140baea91c919ea41800ce0a9ace98450bfb3a39ca7928cfc7b1273'
def digest(x):
    return hashlib.sha256(json.dumps(x,sort_keys=True,separators=(',',':')).encode()).hexdigest()
def key(c):
    return digest({k:v for k,v in c.items() if k!='id'})
widths=(1,2,4,8,16)
arms=['Independent','Sequential','Unified']+[a+str(w) for w in widths for a in ('Fixed','State')]
cases=dict(cross)
for row in m['layout']:
    if row['experiment']==4:
        k=row['axis']+row['level']
        if k!='order128AB':
            cases[f"{k}_{row['pair']:02d}"]=orig[row['tag']]
for i in range(1,51):
    z=f'{i:02d}'
    cases['hot160_'+z]=tp['T_ambient_40_'+z]
    for src,group in [('n8','hot128'),('dense','hot144')]:
        t=group+'_'+z
        cases[t]=dict(cross[src+'_'+z],ambient_C=40,id=t)
assert len(cases)==850
# New paired base sequences, independent of all published 8-scene traces.
rng=random.Random(20261226281)
seen={key(c) for c in [*cases.values(),*orig.values()]}
for i in range(1,51):
    while True:
        a=[]
        while len(a)<8:
            x=rng.randint(39,89)
            if not a or a[-1][0]!=x:a.append([x,128-x])
        fresh=[]
        for g,r,d,temp in [('newTight',128,23,35),('newHot',144,35,40)]:
            t=f'{g}_{i:02d}'
            c=dict(cases['n8_01'],id=t,counts=[project(v,r) for v in a],deadline_ms=d,ambient_C=temp)
            fresh.append((t,c))
        if not any(key(c) in seen for _,c in fresh):break
    for t,c in fresh:
        seen.add(key(c));cases[t]=c
def group(t):return t.rsplit('_',1)[0]
def family(t):
    g=group(t)
    if g.startswith('new'):return 'fresh'
    if g.startswith('hot'):return 'hot'
    if g.startswith('order'):return 'order'
    return 'standard' if g.startswith('n') else 'stress'
def order(t):return sorted(arms,key=lambda a:digest(['arm',t,a]))
def queue():return sorted(cases,key=lambda t:(family(t)=='fresh',digest(['case',t])))
assert len(cases)==950 and len(arms)==13
assert all(c['scene_s']==1 and c['limit_C']==80 and c['history_period']==2600 for c in cases.values())
raw=Path(os.getenv('BEAM_RAW',ROOT/'raw'))
tab=Path(os.getenv('BEAM_TABLES',ROOT/'tables'))
def manifest():
    data={t:dict(case=c,order=order(t),family=family(t),key=key(c))for t,c in cases.items()}
    return json.dumps(data,sort_keys=True,separators=(',',':'))+'\n'
if __name__=='__main__':
    from collections import Counter
    s=manifest();path=ROOT/'manifest.json'
    if path.exists():assert path.read_text()==s
    else:path.write_text(s)
    print(Counter(map(family,cases)),len(set(map(key,cases.values()))),len(cases)*len(arms))
