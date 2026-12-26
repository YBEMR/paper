"""Fixed evaluation inputs and role definitions. No solver imports."""
import os,sys,json,csv,itertools,hashlib,random,collections
from pathlib import Path
P=Path(__file__).resolve().parent
Z=Path(os.environ['SIX']); S=Path(os.environ['S_WORK']);state=Path(os.environ['STATE'])
T=Path(os.getenv('EF_TABLES',P/'tables'));raw=Path(os.getenv('EF_RAW',P/'raw'))
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def canon(x):return json.dumps(x,sort_keys=True,separators=(',',':'),allow_nan=False)
def rank(x):return hashlib.sha256(canon(x).encode()).hexdigest()
def key(c):return rank({k:v for k,v in c.items()if k!='id'})
def read(p):
    with open(p)as f:return list(csv.DictReader(f))
def write(p,a):
    a=list(a)
    with p.open('w',newline='')as f:
        w=csv.DictWriter(f,list(a[0]),lineterminator='\n');w.writeheader();w.writerows(a)
assert sha(Z/'SHA256SUMS')=='989614ecb8502db4a0a9100ee9f9e4bc0d640d7a06f320e3211bb231ffe9ba0d'
assert sha(state/'SHA256SUMS')=='85d8a24ab397e3e183f5c9b0323edff74332bc888f30eb876fe865dd93b562aa'
prev=json.loads((Z/'manifest.json').read_bytes())
cases={t:prev['cases'][t]for t in prev['main']}
main=set(cases)
layout=[r for r in prev['layout']if r['experiment']<=3]
scenes=[r['tag'] for r in layout if r['experiment']==3]
thermal=[]
for rate,amb,i in itertools.product([128,144,160],[25,30,35,40],range(1,51)):
    base=next(r['tag']for r in layout if r['experiment']==1 and r['classes']==2 and r['level']==rate and r['pair']==i)
    t=base if amb==35 else f'H{rate}_{amb}_{i:02d}'
    if amb!=35:cases[t]=dict(cases[base],ambient_C=amb,id=t)
    thermal.append(dict(tag=t,rate=rate,ambient=amb,pair=i))
assert len(main)==1400 and len(cases)==1850 and len(set(map(key,cases.values())))==1850
# New random paired panels. Draw only on task composition, never on outcomes.
rng=random.Random(20261226282)
def grid(k):
    if k==2:return [(i,128-i)for i in range(39,90)]
    return [(*x,128-sum(x))for x in itertools.product(range(13,52),repeat=3) if 13<=128-sum(x)<=51]
def project(x,r):
    lo,hi=(3,7)if len(x)==2 else(1,4)
    out=[(lo*r+9)//10]*len(x)
    for _ in range(r-sum(out)):
        i=min((i for i,v in enumerate(out)if v<hi*r//10),key=lambda i:(128*out[i]-r*x[i],-i))
        out[i]+=1
    return out
seen=set(map(key,prev['cases'].values()))|set(map(key,cases.values()))|{x['key']for x in json.loads((state/'manifest.json').read_bytes()).values()}
fresh=[]
for k in [2,4]:
    pool=grid(k)
    base=next(c for c in cases.values()if len(c['counts'][0])==k and len(c['counts'])==2)
    for i in range(1,51):
        while True:
            v=[]
            while len(v)<8:
                a=rng.choice(pool)
                if not v or a!=v[-1]:v.append(a)
            groups=[('load',160,35,2,35),('tight',128,19,2,35)]
            if k==2:groups += [('long',128,35,8,35),('warm',144,35,2,40)]
            todo={}
            for label,r,d,n,a in groups:
                t=f'F{k}_{label}_{i:02d}'
                todo[t]=dict(base,id=t,ambient_C=a,counts=[project(z,r)for z in v[:n]],deadline_ms=d)
            if any(key(c)in seen or c['counts'][0]==c['counts'][1]for c in todo.values()):continue
            break
        seen.update(map(key,todo.values()));fresh+=list(todo);cases.update(todo)
assert len(cases)==len(set(map(key,cases.values())))==2150
def dim(t):return len(cases[t]['counts'][0])
def arms(t):
    a=['Exact']
    if t in scenes:a.append('Independent')
    if t in hset:a.append('Reference')
    return sorted(a,key=lambda m:rank([t,m]))
hset={x['tag']for x in thermal}
tags=sorted(cases,key=lambda t:(t in fresh,rank(t)))
def manifest():
    return canon(dict(cases=cases,fresh=fresh,layout=layout,thermal=thermal,order={t:arms(t)for t in cases}))+'\n'
if __name__=='__main__':
    f=P/'manifest.json'
    if f.exists():assert f.read_text()==manifest()
    else:f.write_text(manifest())
    print(len(cases),collections.Counter(a for t in tags for a in arms(t)))
