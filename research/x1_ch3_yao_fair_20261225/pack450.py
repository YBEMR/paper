"""Keep all calls, GA traces, returned plans and intermediate best modes."""
import sys,json,time,lzma
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from design450 import P,W,lanes,loc,raw,filename,load,arms,v,d

def parts():
    for i,lane in enumerate(lanes):
        for a in range(0,len(lane),50):
            yield raw/f'lane{i}_{a//50:02d}.jsonl.xz',lane[a:a+50]

def read(path,jobs):
    with lzma.open(path,'rt',encoding='utf-8') as f:
        for (t,r,order),line in zip(jobs,f,strict=True):
            batch=json.loads(line)
            assert list(batch)==order and sorted(order)==sorted(arms)
            assert all((b['arm'],b['tag'],b['trial'])==(n,t,r) for n,b in batch.items())
            yield t,r,batch

def get(t,r,order):return {n:load(t,r,n)for n in order}
def pack(path,jobs):
    if not path.exists():
        temp=path.with_suffix('.tmp')
        with lzma.open(temp,'wt',encoding='utf-8',preset=4) as f:
            for t,r,order in jobs:f.write(json.dumps(get(t,r,order),allow_nan=False,separators=(',',':'))+'\n')
        temp.replace(path)
    for t,r,b in read(path,jobs):assert b==get(t,r,loc[t,r][2])
    print(path.name,len(jobs),path.stat().st_size,flush=True)

if __name__=='__main__':
    raw.mkdir(exist_ok=True)
    todo=dict(parts())
    while todo:
        ready=[p for p,jobs in todo.items() if all(filename(t,r,n).exists()for t,r,order in jobs for n in order)]
        if not ready:
            if '--watch' not in sys.argv:raise RuntimeError(list(todo))
            time.sleep(3)
        for path in ready:pack(path,todo.pop(path))
    assert {filename(t,r,n)for t,r in loc for n in arms}==set(W.glob('*.gz'))
    for i,lane in enumerate(lanes):
        lines=[s.split() for s in (W/f'lane-{i}.log').read_text().splitlines()if s and s[0].isdigit()]
        assert all((t,int(r),order.split(','))==tuple(lane[int(j)-1])for j,t,r,order,_ in lines)
        assert {int(s[0])for s in lines}==set(range(1,len(lane)+1))
    print('Archive PASS',len(loc)*5,flush=True)
