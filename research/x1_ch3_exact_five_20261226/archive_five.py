"""Full event plans [mode, start, end] in 0.1 ms ticks. No reconstruction from winner-only data."""
import sys,gzip,lzma,time,os
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from protocol import *
def batches():
    for k in (2,4):
        tasks=[t for t in tags if dim(t)==k]
        for i in range(0,len(tasks),25):
            yield raw/f'k{k}_{i//25:02d}.jsonl.xz',tasks[i:i+25]
def files(t):
    for a in arms(t)+['Unified','End1']:
        yield a,S/('comp' if a in ['Unified','End1']else 'obs')/(t+'-'+a+'.gz')
def unpack(x):
    return {h:list(zip(*v))for h,v in x.items()}
def pack(batch):
    f,ts=batch
    tmp=f.with_suffix('.part')
    with lzma.open(tmp,'wb',preset=3)as fo:
        for t in ts:
            plans={};data={}
            for a,name in files(t):
                if '--watch'in sys.argv:
                    while not name.exists():time.sleep(1)
                d=json.loads(gzip.decompress(name.read_bytes()))
                assert d.pop('tag')==t and d.pop('arm')==a
                for h,plan in d.pop('plans').items():
                    tr=list(zip(*plan))
                    assert plans.setdefault(h,tr)==tr
                data[a]=d
            fo.write((canon(dict(tag=t,key=key(cases[t]),data=data,plans=plans))+'\n').encode())
    tmp.replace(f)
    print(f.name,f.stat().st_size,flush=True)
if __name__=='__main__':
    from multiprocessing import Pool
    raw.mkdir(exist_ok=True,parents=True)
    with Pool(2) as workers:workers.map(pack,list(batches()),chunksize=1)
