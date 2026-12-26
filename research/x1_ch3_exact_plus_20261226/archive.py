"""Read every new native receipt. Factor out equal D283 fields only after a byte-content check."""
import sys,time,gzip,lzma,multiprocessing as mp
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from study import *
from anchors import token
def batches():
    for k in (2,4):
        ids=[t for t in queue if dim(t)==k]
        for i in range(0,len(ids),25):
            yield saved/f'p{k}_{i//25:02d}.jsonl.xz',ids[i:i+25]
def baseline(filename,ids):
    with lzma.open(H/'raw'/filename.name) as src:
        for t,b in zip(ids,src,strict=True):
            a=json.loads(b)
            assert a['tag']==t and a['key']==key(cases[t])
            yield t,a
def encode(t,base):
    data={};plans={};digests={};diff={}
    for a in paired(t):
        f=S/'obs'/f'{t}-{a}.gz'
        if '--watch'in sys.argv:
            while not f.exists():time.sleep(1)
        rec=json.loads(gzip.decompress(f.read_bytes()))
        assert rec.pop('tag')==t and rec.pop('arm')==a
        assert set(rec['plans'])==set(rec['cert'])
        for h,p in rec.pop('plans').items():
            v=[list(col) for col in zip(*p)]
            if h in base['plans']:assert v==base['plans'][h]
            else:assert plans.setdefault(h,v)==v
        ref=base['data'][a if a in base['data']else role[a]]
        if a in base['data']:assert token(rec)==token(ref),(t,a,'baseline drift')
        # Keep every changed field and all observed times. Compare reconstruction
        # with the actual new solve before discarding identical fields.
        d={'core':rec['core']}
        for name in ('row','receipt','cert'):
            if name not in rec:continue
            fields=rec[name];b=ref.get(name,{})
            if sorted(fields)!=sorted(b) and name!='row':d[name]=[1,fields]
            else:
                assert set(b)<=set(fields)
                d[name]=[0,{k:v for k,v in fields.items()if k not in b or b[k]!=v or k in ('cpu','wall','wall_s','stage_s')}]
        digests[a]=rank(rec);diff[a]=d;data[a]=rec
    item=dict(tag=t,key=base['key'],patch=diff,plans=plans,observed=digests)
    assert decode(item,base)['data']==data
    return item
def decode(item,base):
    t=item['tag']
    assert base['tag']==t and item['key']==base['key']
    assert set(item['patch'])==set(paired(t))==set(item['observed'])
    data={}
    for a in paired(t):
        old=base['data'][a if a in base['data']else role[a]]
        d=item['patch'][a]
        rec={'core':d['core']}
        for name in ('row','receipt','cert'):
            if name in d:
                full,v=d[name]
                rec[name]=v if full else {**old.get(name,{}),**v}
        assert rank(rec)==item['observed'][a]
        if a in base['data']:assert token(rec)==token(old)
        data[a]=rec
    assert len({rec['core']for rec in data.values()})==1
    assert not set(item['plans']).intersection(base['plans'])
    return dict(tag=t,key=item['key'],data=data,plans={**base['plans'],**item['plans']})
def pack(batch):
    f,ids=batch
    temp=f.with_suffix('.part')
    with lzma.open(temp,'wb',preset=3)as fo:
        for t,b in baseline(f,ids):
            fo.write((canon(encode(t,b))+'\n').encode())
    temp.replace(f)
    print(f.name,f.stat().st_size,flush=True)
def expand(batch):
    f,ids=batch
    if '--watch'in sys.argv:
        while not f.exists():time.sleep(1)
    with lzma.open(f)as fi:
        for (t,b),v in zip(baseline(f,ids),fi,strict=True):
            yield t,decode(json.loads(v),b)
if __name__=='__main__':
    saved.mkdir(exist_ok=True,parents=True)
    with mp.Pool(2)as workers:workers.map(pack,list(batches()),chunksize=1)
