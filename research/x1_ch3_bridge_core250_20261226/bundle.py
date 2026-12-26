"""Write ordered lossless archives and compare their contents with worker records."""
import json,sys,time,lzma,collections
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from core import P,W,v,d,groups,work,orders,kdim,dest,get,jobs
def parts():
    for g in groups:
        tags=[t for tasks in work.values()for t in tasks if d.series(t)==g]
        assert len(tags)==50
        step=5 if g.startswith('L8')else 10
        for i in range(0,50,step):
            yield P/'raw'/f'{g}_{1+i//step:02d}.jsonl.xz',tags[i:i+step]

def read(path,tags):
    with lzma.open(path,'rt',encoding='utf8') as stream:
        for t,line in zip(tags,stream,strict=True):
            batch=json.loads(line)
            assert t==batch['tag'] and batch['cpu']>=0
            assert [(a['tag'],a['arm'],a['trial'],a['repeat'])for a in batch['runs']]==[
                (t,n,p if n=='Bridge' else r,p)for n,r,p in jobs(t)]
            yield t,batch

def assemble(t):
    return dict(tag=t,cpu=int((W/('owner-'+t)).read_text()),runs=[get(t,*job)for job in jobs(t)])
def pack(path,tags):
    if not path.exists():
        tmp=path.with_suffix('.tmp')
        with lzma.open(tmp,'wt',encoding='utf8',preset=4)as stream:
            for t in tags:
                stream.write(json.dumps(assemble(t),allow_nan=False,separators=(',',':'))+'\n')
        tmp.replace(path)
    for t,b in read(path,tags):
        assert b==assemble(t)
    print(path.name,path.stat().st_size,flush=True)

def evidence():
    records=collections.defaultdict(list)
    lanes={}
    for p in sorted(W.glob('worker-*.log')):
        _,cpu,k=p.stem.split('-')
        lines=p.read_text().splitlines()
        assert f'ready {k} {cpu}' in lines and lines[-1]==f'PASS {k} {cpu}'
        for line in lines:
            if line.startswith('done '):
                _,t,a,r,rep,elapsed=line.split()
                assert int(k)==kdim(t) and float(elapsed)>=0
                records[t].append((a,int(r),int(rep)))
                assert lanes.setdefault(t,cpu)==cpu
    assert set(records)==set(orders)
    for t in orders:
        assert records[t]==jobs(t)
        assert (W/('owner-'+t)).read_text().strip()==lanes[t]
    print('Order checked',len(records),sum(map(len,records.values())))

def main(watch):
    (P/'raw').mkdir(exist_ok=True)
    pending=dict(parts())
    while pending:
        ready=[path for path,tags in pending.items() if all(
            dest(t,*job).exists() for t in tags for job in jobs(t))]
        for path in ready:
            pack(path,pending.pop(path))
        if not ready:
            if not watch:raise ValueError(list(pending))
            time.sleep(8)
    if not watch:evidence()

if __name__=='__main__':main('--watch'in sys.argv)
