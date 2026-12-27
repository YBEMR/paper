"""Paired holdout. Input generation has no scheduling or outcome dependencies."""
from pathlib import Path
import os,sys,json,hashlib,collections,itertools
sys.path.insert(0,os.environ['X1_LIBS'])
import numpy as np
assert np.__version__=='1.26.4'
root=Path(__file__).resolve().parent
research=Path(os.environ['LEAN_ROOT'])/'research'
seed=2026122704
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
    prior={key(x)for x in old}
    oldpairs={(tuple(a),tuple(b))for x in old for a,b in zip(x['counts'],x['counts'][1:])}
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
        new='V'+str(k)+'_'+str(r)+'_'+str(base['deadline_ms'])+'_'+str(base['ambient_C'])+'_'+str(n)+'_%02d'%i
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
    return dict(cases=cases,layout=layout,thermal=thermal,seed=seed,sources=sources,
                prior_unique=len(prior),historical_pairs=len(oldpairs),rejections=rejections,
                arms=['F4','AS2','Freq2'],tight_ms=[19,21,23,25],hot_C=40)
if __name__=='__main__':
    m=generate()
    raw=(canon(m)+'\n').encode()
    p=root/'manifest.json'
    if p.exists():assert p.read_bytes()==raw
    else:p.write_bytes(raw)
    print(digest(raw),m['prior_unique'],m['historical_pairs'],m['rejections'])
