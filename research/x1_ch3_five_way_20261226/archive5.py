"""Ordered per-input JSONL archives, each including all five Yao seeds."""
import json,sys,time,lzma,collections
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from protocol5 import P, W, v, d, groups, work, orders, kdim, datafile, result, jobs

def parts():
    for group in groups:
        tags=[t for batch in work.values() for t in batch if d.series(t)==group]
        step=5 if group=='L8' else 10
        assert len(tags)==50
        for i in range(0,50,step):
            yield P/'raw'/f'{group}_{1+i//step:02d}.jsonl.xz',tags[i:i+step]

def read(path,tags):
    with lzma.open(path,'rt',encoding='utf8') as stream:
        for t,line in zip(tags,stream,strict=True):
            b=json.loads(line)
            assert t==b['tag'] and b['cpu']>=0
            assert [(a['tag'],a['arm'],a['trial'])for a in b['runs']]==[(t,n,r)for n,r in jobs(t)]
            yield t,b

def get(t):
    return dict(tag=t,cpu=int((W/('owner-'+t)).read_text()),
        runs=[result(t,n,r)for n,r in jobs(t)])

def pack(path,tags):
    if not path.exists():
        tmp=path.with_suffix('.tmp')
        with lzma.open(tmp,'wt',encoding='utf8',preset=4)as stream:
            for t in tags:
                stream.write(json.dumps(get(t),allow_nan=False,separators=(',',':'))+'\n')
        tmp.replace(path)
    for t,b in read(path,tags):
        assert b==get(t)
    print(path.name,path.stat().st_size,flush=True)

def evidence():
    records=collections.defaultdict(list)
    lanes={}
    for p in sorted(W.glob('worker-*.log')):
        cpu=int(p.stem.split('-')[1])
        lines=p.read_text().splitlines()
        headers=[s for s in lines if s.startswith('ready ')]
        assert headers
        _,k,c=headers[0].split()
        assert int(c)==cpu and lines[-1]==f'PASS {k} {cpu}'
        for line in lines:
            if line.startswith('done '):
                _,t,a,r,elapsed=line.split()
                assert int(k)==kdim(t) and float(elapsed)>=0
                records[t].append((a,int(r)))
                assert lanes.setdefault(t,cpu)==cpu
    assert set(records)==set(orders)
    for t in orders:
        assert records[t]==jobs(t)
        assert int((W/('owner-'+t)).read_text())==lanes[t]
    print('Order checked',len(records),sum(map(len,records.values())))

def main(watch):
    (P/'raw').mkdir(exist_ok=True)
    pending=dict(parts())
    while pending:
        ready=[path for path,tags in pending.items() if all(
            datafile(t,a,r).exists() for t in tags for a,r in jobs(t))]
        for path in ready:
            pack(path,pending.pop(path))
        if not ready:
            if not watch:raise ValueError(list(pending))
            time.sleep(12)
    if not watch:evidence()

if __name__=='__main__':main('--watch'in sys.argv)
