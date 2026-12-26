"""Second-pass pack layout. Only share previous observations for matching case keys."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import records as rec
from follow import *
import lzma,gzip,time,multiprocessing as mp
assert (root/'follow.json').read_text()==dispatch()
def batches():
    for f,old in rec.batches():
        yield f.with_name('b'+f.name[1:]),old,False
    keys=[t for t in queue if t in new]
    for i in range(0,len(keys),25):
        yield saved/f'n_{i//25:02d}.jsonl.xz',keys[i:i+25],True
def expand(spec):
    f,old,novel=spec
    if not novel:yield from rec.prior.expand(old)
    else:
        for t in old:yield t,dict(tag=t,key=key(cases[t]),plans={},data={})
def pack(batch):
    path=batch[0];tmp=path.with_suffix('.part')
    rec.paired=paired;rec.cases=cases
    with lzma.open(tmp,'wb',preset=4)as dest:
        for t,base in expand(batch):
            d={}
            for a in paired(t):
                f=S/'obs'/(t+'-'+a+'.gz')
                if '--watch'in sys.argv:
                    while not f.exists():time.sleep(1)
                d[a]=json.loads(gzip.decompress(f.read_bytes()))
            z=rec.encode(t,base,d)
            dest.write((canon(z)+'\n').encode())
    tmp.replace(path)
    print(path.name,path.stat().st_size,flush=True)
if __name__=='__main__':
    saved.mkdir(exist_ok=True,parents=True)
    with mp.Pool(2)as w:w.map(pack,list(batches()),chunksize=1)
