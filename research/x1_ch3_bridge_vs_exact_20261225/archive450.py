"""Two repeats must agree on every non-time field. Store all distinct plans."""
import sys,json,lzma,csv,math
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import pairdata as d
names=('Exact','Bridge')
clocks=('cpu','wall','core_cpu','stage_s','extra_ns')
order={(t,i):(part,first) for part,jobs in enumerate(d.schedule())for t,i,first in jobs}
assert len(order)==900

def parts():
    for s in sorted({d.series(t)for t in d.cases}):
        tags=sorted(t for t in d.cases if d.series(t)==s)
        for offset in [0,25]:
            yield d.P/'raw'/f'{s}_{1+offset//25}.jsonl.xz',tags[offset:offset+25]

def parse(path,tags):
    with lzma.open(path,'rt')as stream:
        for t,line in zip(tags,stream,strict=True):
            rec=json.loads(line)
            assert rec['tag']==t and rec['limit']==80
            yield rec

def read(path):
    with (lzma.open if path.suffix=='.xz' else open)(path,'rt',encoding='utf8',newline='') as f:
        return list(csv.DictReader(f))

def write(name,rows):
    d.T.mkdir(exist_ok=True)
    path=d.T/name
    with (lzma.open if path.suffix=='.xz' else open)(path,'wt',encoding='utf8',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]),lineterminator='\n')
        w.writeheader()
        w.writerows(rows)

def stable(row):
    return {k:v for k,v in row.items() if k not in clocks}

def single(t,i):
    lane,first=order[t,i]
    arms={};plans={};cert={};time={'first':first,'lane':lane}
    for name in names:
        v=d.load(t,i,name)
        r=v['row']
        arms[name]=stable(r)
        time[name]={k:r[k]for k in clocks if k in r}
        assert set(v['plans'])==set(v['cert'])==set(r['initial']+r['after'])
        for h,z in v['cert'].items():
            if name=='Exact':
                z['ref']=z.pop('reference_J')
                z['sw']=z.pop('switches')
            if h in cert:
                assert plans[h]==v['plans'][h]
                for f in ['J','peak','upper','ref']:
                    assert abs(cert[h][f]-z[f])<1e-7 or cert[h][f]==z[f],(t,h,f)
                for f in ['mapping','sw','safe','unc']:assert z[f]==cert[h][f]
            else:
                plans[h]=v['plans'][h]
                cert[h]=z
    return dict(tag=t,limit=80,arms=arms,plans=plans,cert=cert),time

def bundle(t):
    a,one=single(t,1)
    b,two=single(t,2)
    assert a==b and one['lane']==two['lane'] and one['first']!=two['first'],t
    return dict(a,times=[one,two])

def pack():
    (d.P/'raw').mkdir(exist_ok=True)
    assert len(list(d.W.glob('*.gz')))==1800
    for i,jobs in enumerate(d.schedule()):
        assert (d.W/f'lane-{i}.log').read_text().strip().endswith(f'PASS {i} {len(jobs)}')
    for path,tags in parts():
        assert not path.exists()
        temp=path.with_suffix('.tmp')
        with lzma.open(temp,'wt',preset=4)as stream:
            for t in tags:
                stream.write(json.dumps(bundle(t),allow_nan=False,separators=(',',':'))+'\n')
        temp.replace(path)
        for rec in parse(path,tags):assert rec==bundle(rec['tag'])
        print(path.name,path.stat().st_size,flush=True)

if __name__=='__main__':pack()
