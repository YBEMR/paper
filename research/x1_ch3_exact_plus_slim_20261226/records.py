"""Content-addressed schedule archive. Compare the regenerated D284 anchors before sharing storage."""
from pathlib import Path
import os,sys,gzip,lzma,time,multiprocessing as mp
sys.path.insert(0,str(Path(__file__).resolve().parent))
from spec import *
import archive as prior
from anchors import token
assert prior.saved==X/'raw'
assert (root/'grid.json').read_text()==dispatch()

def batches():
    for old,ts in prior.batches():
        yield saved/old.name,(old,ts)

def anchors(base):
    p={};c={}
    for r in base['data'].values():
        for h,x in r['cert'].items():c[h]=x;p[h]=base['plans'][h]
    return p,c

def encode(t,base,d):
    plans,cert=anchors(base)
    ids=list(plans);idx={h:i for i,h in enumerate(ids)};delta=[]
    calls={}
    for a,o in d.items():
        assert o['tag']==t and o['arm']==a
        r=o['row']
        assert set(o['plans'])==set(o['cert'])==set(r['initial']+r['after'])
        if a=='ExactPlus' and a in base['data']:assert token(o)==token(base['data'][a]),(t,'drift')
        for h,p in o['plans'].items():
            v=list(map(list,zip(*p)))
            if h in plans:
                assert plans[h]==v and cert[h]==o['cert'][h],(t,a,h)
            else:
                x=o['cert'][h];plans[h]=v;cert[h]=x
                idx[h]=len(ids);ids.append(h)
                # Absolute clocks repeat little. Use differences to the previous job for storage.
                f,s,e=v
                ds=[s[0]]+[b-a for a,b in zip(s,s[1:])]
                delta.append([h,x,f,ds,[b-a for a,b in zip(s,e)]])
        row={k:v for k,v in r.items() if k not in ['initial','picks','after','winner']}
        for k in ('initial','picks','after'):row[k]=[idx[h]for h in r[k]]
        row['winner']=idx.get(r['winner'])
        if 'receipt'in o:
            b=o['receipt']
            assert (b['status']=='safe')==bool(r['winner'])
            assert b['certs']==len(o['cert'])and b['tag']=='EF_'+t+'_'+a
            for x,y in [('winner','winner'),('seeds','initial'),('picks','picks'),('tuned','after'),('jobs_hash','jobs'),('local_hash','menu_hash')]:
                assert b[x]==r[y]
            assert not r['winner'] or b['J']==o['cert'][r['winner']]['J']
        calls[a]=[o['core'],row,o.get('receipt',{}).get('wall_s'),rank([r,o['cert']])]
    z=dict(tag=t,key=base['key'],plans=delta,calls=calls)
    test,_,_=decode(t,base,z)
    for a,o in d.items():assert o['row']==test[a]['row'] and o['cert']==test[a]['cert']
    return z

def decode(t,base,z):
    assert t==z['tag'] and z['key']==key(cases[t])==base['key']
    assert set(z['calls'])==set(paired(t))
    plans,cert=anchors(base);data={};used=set()
    for h,x,f,ds,dur in z['plans']:
        assert h not in plans
        s=list(itertools.accumulate(ds))
        assert len(s)==len(f)==len(dur)
        plans[h]=[f,s,[a+b for a,b in zip(s,dur)]];cert[h]=x
    ids=list(plans)
    for a in paired(t):
        core,row,receipt_wall,digest=z['calls'][a]
        r=dict(row)
        for k in ('initial','picks','after'):r[k]=[ids[i]for i in row[k]]
        r['winner']=None if row['winner'] is None else ids[row['winner']]
        local={h:cert[h]for h in r['initial']+r['after']}
        used.update(local)
        assert rank([r,local])==digest and ((receipt_wall is None)==(r['status']=='proof'))
        data[a]=dict(row=r,core=core,cert=local)
    assert all(h in used for h,*rest in z['plans'])
    assert len({o['core']for o in data.values()})==1
    return data,{h:plans[h]for h in used},{h:cert[h]for h in used}

def pack(batch):
    path,old=batch
    tmp=path.with_suffix('.part')
    with lzma.open(tmp,'wb',preset=4)as dest:
        for t,base in prior.expand(old):
            d={}
            for a in paired(t):
                f=S/'obs'/(t+'-'+a+'.gz')
                if '--watch'in sys.argv:
                    while not f.exists():time.sleep(1)
                d[a]=json.loads(gzip.decompress(f.read_bytes()))
            rec=encode(t,base,d)
            dest.write((canon(rec)+'\n').encode())
    tmp.replace(path)
    print(path.name,path.stat().st_size,flush=True)
if __name__=='__main__':
    saved.mkdir(exist_ok=True,parents=True)
    with mp.Pool(2)as w:w.map(pack,list(batches()),chunksize=1)
