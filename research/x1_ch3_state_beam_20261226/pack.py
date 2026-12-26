"""Group 10 adjacent dispatch tags per archive, sharing repeated paths among all methods."""
import sys,json,lzma,gzip,time
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from suite import S,raw,queue,cases,order,arms,key
def batches():
    tags=queue()
    for i in range(0,len(tags),10):
        yield raw/f'b{i//10:03d}.jsonl.xz',tags[i:i+10]
def pack(path,tags):
    tmp=path.with_suffix('.part')
    with lzma.open(tmp,'wb',preset=3) as out:
        for t in tags:
            b=gzip.decompress((S/'obs'/(t+'.gz')).read_bytes())
            r=json.loads(b)
            assert r['tag']==t and list(r['rows'])==order(t) and r['key']==key(cases[t])
            assert set(r['plans'])==set(r['cert'])
            out.write(b+b'\n')
    tmp.replace(path)
if __name__=='__main__':
    raw.mkdir(exist_ok=True,parents=True)
    for f,tags in batches():
        if '--watch' in sys.argv:
            while not all((S/'obs'/(t+'.gz')).exists()for t in tags):time.sleep(3)
        pack(f,tags)
        print(f.name, f.stat().st_size,flush=True)
