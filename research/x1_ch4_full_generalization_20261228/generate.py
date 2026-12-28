"""Fresh paired design, adapted from x1_ch4_lean_holdout_20261227/generate.py. No solver inputs other than the original design."""
import random,lzma
from pathlib import Path
import os,sys,json,hashlib,collections,itertools
sys.path.insert(0,os.environ['X1_LIBS'])
import numpy as np
assert np.__version__=='1.26.4'
root=Path(__file__).resolve().parent
research=Path(os.environ['LEAN_ROOT'])/'research'
seed=2026122881
hot_seed=2026122882
C=Path(os.environ.get('C_DIR',root.parent/'x1_ch4_fixed2_20261228'))
rates=(80,96,112,128,144,160)
def canon(x):return json.dumps(x,separators=(',',':'),sort_keys=True,allow_nan=False)
def digest(x):return hashlib.sha256(x).hexdigest()
def key(c):return digest(canon({k:v for k,v in c.items() if k!='id'}).encode())
def project(v,r):
    lo,hi=(3,7)if len(v)==2 else (1,4)
    out=[(lo*r+9)//10]*len(v)
    for _ in range(r-sum(out)):
        i=min((i for i,n in enumerate(out) if n<hi*r//10),key=lambda i:(128*out[i]-r*v[i],-i))
        out[i]+=1
    return tuple(out)
def generate():
    sources={}
    def read(d,f='manifest.json'):
        name='x1_ch3_'+d+'_20261226/'+f
        data=(research/name).read_bytes()
        sources[name]=digest(data)
        return json.loads(data)
    prev=read('exact_five')
    assert next(iter(sources.values()))=='cab0973ab81b977b5011860040b907109b8f1665f181abdcb3a9a40d48d12bc6'
    old=list(prev['cases'].values())+list(read('exact_five','focus.json').values())
    old+=list(read('exact_plus_slim','follow.json')['validation'].values())
    old+=list(read('unified_six')['cases'].values())+[x['case']for x in read('state_beam').values()]
    raw=lzma.open(C/"manifest.json.xz","rb").read()
    assert digest(raw)=="143d319f39957461ae48496150bc61d81a0e3dcdb80682cda6bcb4dd5bfe2777"
    former=json.loads(raw)
    assert len(former["cases"])==4450
    old+=list(former["cases"].values())
    pins=Path(os.environ["FAST_ROOT"])/"research/x1_ch4_lean_holdout_20261227/manifest.json"
    assert digest(pins.read_bytes())=="250a6d619f708d0307e917e5af36b2d6a4a258f5df90e485657c3595700a12a8"
    assert json.loads(pins.read_bytes())["sources"]==sources
    prior={key(x)for x in old}
    oldpairs={(tuple(a),tuple(b))for x in old for a,b in zip(x['counts'],x['counts'][1:])}
    anchors={((i,128-i),(j,128-j)) for i,j in former["blocks128_first_class"]}
    oldpairs.update(anchors)
    rng=[np.random.Generator(np.random.PCG64(s))for s in np.random.SeedSequence(seed).spawn(3)]
    blocks={};rejections={};seen=set()
    for k,s in zip((2,4),rng):
        pop=([(i,128-i)for i in range(39,90)]if k==2 else
             [(*x,128-sum(x))for x in itertools.product(range(13,52),repeat=3)if 13<=128-sum(x)<=51])
        def choose(g):return pop[int(g.integers(len(pop)))]
        rejected=collections.Counter()
        i=0
        while i<50:
            a,b=choose(s),choose(s)
            ps={r:(project(a,r),project(b,r))for r in rates}
            if any(x==y for x,y in ps.values()):rejected['constant']+=1;continue
            if seen.intersection(ps.values()):rejected['duplicate']+=1;continue
            if oldpairs.intersection(ps.values()):rejected['historical']+=1;continue
            seen.update(ps.values());i+=1
            seq=[a,b]
            if k==2:
                while len(seq)<8:
                    x=choose(rng[2])
                    if seq[-1]!=x:seq.append(x)
            blocks[k,i]=seq
        rejections[k]=dict(rejected)
    # Reconstruct the published experimental cells, including all shared cells.
    cases={};layout=[];thermal=[];rename={}
    def materialize(t,k,i):
        base=prev['cases'][t]
        r=sum(base['counts'][0]);n=len(base['counts'])
        assert len(base['counts'][0])==k
        new='G'+str(k)+'_'+str(r)+'_'+str(base['deadline_ms'])+'_'+str(base['ambient_C'])+'_'+str(n)+'_%02d'%i
        c=dict(base,id=new,counts=[list(project(v,r)) for v in blocks[k,i][:n]])
        assert len(c['counts'])==n and key(c)not in prior
        assert rename.setdefault(t,new)==new and cases.setdefault(new,c)==c
        return new
    for row in prev['layout']:
        tag=materialize(row['tag'],row['classes'],row['pair'])
        layout.append(dict(row,tag=tag,input_key=key(cases[tag])))
    assert len(cases)==1400
    for row in prev['thermal']:
        tag=materialize(row['tag'],2,row['pair'])
        thermal.append(dict(row,tag=tag))
    assert len(rename)==len(cases)==len(set(map(key,cases.values())))==1850
    assert len(seen)==600 and not seen.intersection(oldpairs)
    assert all(c['counts'][i]!=c['counts'][i-1]for c in cases.values()for i in range(1,len(c['counts'])))
    assert len(layout)==1550 and len(thermal)==600
    meta={}
    for row in layout+thermal:
        t=row["tag"]
        info=meta.setdefault(t,dict(group="fresh",pair=row["pair"],panels=[]))
        assert info["pair"]==row["pair"]
        info["panels"].append(row.get("axis","thermal"))
    assert len(meta)==1850
    freshpairs={(tuple(a),tuple(b)) for c in cases.values() for a,b in zip(c["counts"],c["counts"][1:])}
    base=next(c for c in cases.values() if c['ambient_C']==40)
    assert base["deadline_ms"]==35 and base["plant"]=="P0-S-E0" and base["history_period"]==2600
    # Keep the previous hot design's integer projection, including its tie rule.
    def hot(i,r):
        n=max((3*r+9)//10,min((i*r+64)//128,7*r//10))
        return n,r-n
    hot_rates=(144,152,160);temps=(39,39.5,40,40.5,41)
    rgen=random.Random(hot_seed)
    extra=[];drop=collections.Counter()
    while len(extra)<50:
        a,b=rgen.randrange(39,90),rgen.randrange(39,90)
        ps={r:(hot(a,r),hot(b,r)) for r in (128,)+hot_rates}
        if a==b or any(x==y for x,y in ps.values()):drop['constant']+=1;continue
        if oldpairs.intersection(ps.values()):drop['historical']+=1;continue
        if seen.intersection(ps.values()) or freshpairs.intersection(ps.values()):drop['duplicate']+=1;continue
        seen.update(ps.values());extra.append([a,b]);i=len(extra)
        for r,temp in itertools.product(hot_rates,temps):
            x,y=ps[r]
            tag=f"T{r}_{int(10*temp):03d}_{i:02d}"
            cases[tag]=dict(base,id=tag,counts=[list(x),list(y)],ambient_C=temp)
            meta[tag]=dict(group="hot",pair=i,panels=["hot"])
    keys=set(map(key,cases.values()))
    assert len(cases)==len(keys)==2600 and not keys.intersection(prior)
    assert not set(cases).intersection(former['cases'])
    assert len(seen)==800 and not seen.intersection(oldpairs)
    assert all(c['limit_C']==80 and c['scene_s']==1 and c['plant']=='P0-S-E0' for c in cases.values())
    for c in cases.values():
        r=sum(c['counts'][0])
        lo,hi=((3,7) if len(c['counts'][0])==2 else (1,4))
        assert all(sum(v)==r and all(lo*r<=10*b<=hi*r for b in v) for v in c['counts'])
    return dict(cases=cases,meta=meta,layout=layout,thermal=thermal,seed=seed,hot_seed=hot_seed,
                blocks={f"{k}_{i:02d}":seq for (k,i),seq in blocks.items()},hot_base=extra,
                arms=['QLDP','Full'],rates=rates,hot_rates=hot_rates,hot_temps=temps,
                sources=sources,prior_4450=digest(raw),prior_unique=len(prior),
                banned_pairs=len(oldpairs),rejections=rejections,hot_rejections=dict(drop),
                overlap_inputs=len(keys.intersection(prior)),overlap_projected=len(oldpairs.intersection(seen)))
if __name__=='__main__':
    m=generate()
    raw=(canon(m)+'\n').encode()
    fp=root/'manifest.json.xz'
    if fp.exists():assert lzma.open(fp,'rb').read()==raw
    else:fp.write_bytes(lzma.compress(raw))
    print(digest(raw),len(m["cases"]),m["prior_unique"],m["banned_pairs"],m["rejections"],m["hot_rejections"])
