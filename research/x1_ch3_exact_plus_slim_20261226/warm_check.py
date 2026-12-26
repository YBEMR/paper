"""Independent input, certificate and GE stream verification for the ambient extension."""
import os,sys,lzma,json,gzip,csv,time
from pathlib import Path
from functools import lru_cache
P=Path(__file__).resolve().parent
sys.path.insert(0,os.environ['SIX'])
import audit_six as q
M=json.loads((P/'warm.json').read_text())
source={t:x['case']for t,x in M.items()}
q.cases.update(source);q.v.cases.update(source)
T=Path(os.environ.get('SLIM_TABLES',P/'tables'))
raw=Path(os.environ.get('SLIM_RAW',P/'raw'))
assert q.ga.base is q.base
@lru_cache(None)
def data(t):
    c=source[t];k=(c['plant'],c['ambient_C'],c.get('profile'))
    j,H=q.rv.calendar(c)
    pk,up,inlet,cl,ini=q.history(k,c)
    assert up<=80 and c['entry_clock']=='history_pair'
    return c,k,j,H,pk,up,inlet,cl,ini
q.base.data=data
oldkey=q.ga.key
q.ga.key=lambda t,r:oldkey(M[t]['seed_from'],r)
def batches():
    import hashlib
    def priority(t):return hashlib.sha256(json.dumps([20261226291,t],separators=(',',':')).encode()).hexdigest()
    tags=sorted([t for t,m in M.items()if m['case']['ambient_C']!=35],key=priority)
    assert len(tags)==450
    for i in range(0,len(tags),25):yield raw/f'w_{i//25:02d}.jsonl.xz',tags[i:i+25]
def load(t):
    rec={}
    for a in q.LIT:
        f=q.v.path(a,t)
        if '--watch'in sys.argv:
            while not f.exists():time.sleep(3)
        rec[a]=q.v.load(a,t)
    return rec
def write(name,items):
    with open(T/name,'w',newline='')as f:
        w=csv.DictWriter(f,items[0].keys(),lineterminator='\n')
        w.writeheader();w.writerows(items)
def check(t,r):
    assert set(r)==set(q.LIT)
    for a,x in r.items():assert x['arm']==a and x['tag']==t and x['trial']==0
    rows,z,_=q.audit(t,r)
    assert z['input_key']==M[t]['input_key'] and len(rows)==4
    return rows,z
if __name__=='__main__':
    if '--test'in sys.argv:
        for t in ['C2_128_35_07','H128_25_07','H144_40_10']:
            rows,z=check(t,load(t))
            print(t,z['max_J_error'],[(r['arm'],r['status'])for r in rows])
    else:
        raw.mkdir(exist_ok=True,parents=True);T.mkdir(exist_ok=True,parents=True)
        calls=[];meta=[]
        for f,tags in batches():
            if '--pack'in sys.argv:
                tmp=f.with_suffix('.part')
                with lzma.open(tmp,'wt',preset=3)as dst:
                    for t in tags:dst.write(json.dumps(load(t),separators=(',',':'),allow_nan=False)+'\n')
                tmp.replace(f)
            with lzma.open(f)as lines:
                for t,line in zip(tags,lines,strict=True):
                    rows,z=check(t,json.loads(line));calls+=rows;meta.append(z)
            print('PASS',f.name,len(calls),flush=True)
        assert len(calls)==1800 and len(meta)==450
        write('lit_extra.csv',calls);write('lit_inputs.csv',meta)
        print('VERIFIED',len(calls),sum(r['plans']for r in meta),max(r['max_J_error']for r in meta))
