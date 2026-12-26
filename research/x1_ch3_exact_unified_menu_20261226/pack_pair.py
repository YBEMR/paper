"""One record per input. Store physical plans once across all arms."""
import sys,time,gzip,lzma,multiprocessing as mp
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from design import *
def batches():
    for k in (2,4):
        ids=[t for t in queue if dim(t)==k]
        for i in range(0,len(ids),25):
            yield saved/f'p{k}_{i//25:02d}.jsonl.xz',ids[i:i+25]
def pack(batch):
    f,ids=batch
    tmp=f.with_suffix('.part')
    with lzma.open(tmp,'wb',preset=3)as fo:
        for t in ids:
            plans={};data={}
            for a in paired(t):
                name=S/'obs'/(t+'-'+a+'.gz')
                if '--watch'in sys.argv:
                    while not name.exists():time.sleep(1)
                d=json.loads(gzip.decompress(name.read_bytes()))
                assert d.pop('tag')==t and d.pop('arm')==a
                for h,plan in d.pop('plans').items():
                    cols=list(zip(*plan))
                    assert plans.setdefault(h,cols)==cols
                data[a]=d
            assert len(set(o['core']for o in data.values()))==1
            fo.write((canon(dict(tag=t,key=key(cases[t]),data=data,plans=plans))+'\n').encode())
    tmp.replace(f)
    print(f.name,f.stat().st_size,flush=True)
if __name__=='__main__':
    saved.mkdir(exist_ok=True,parents=True)
    with mp.Pool(2)as workers:workers.map(pack,list(batches()),chunksize=1)
