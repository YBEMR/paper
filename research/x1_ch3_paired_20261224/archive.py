"""Small round-trippable archives, one UTF-8 JSON record per line. No pickle."""
import sys,itertools,lzma,json,gzip,hashlib
from pathlib import Path
R=Path(__file__).resolve().parent
sys.path.insert(0,str(R))
from data import *
raw=R/'raw'
expected=list(itertools.chain(targets(),devtests()))
def encode():
    raw.mkdir(exist_ok=True)
    def pack(a,items,part):
        data=b''.join(gzip.decompress(path(a,t).read_bytes())+b'\n' for t in items)
        b=lzma.compress(data,preset=4)
        assert lzma.decompress(b)==data
        if len(b)>475000:
            mid=len(items)//2
            assert mid
            pack(a,items[:mid],part+'0');pack(a,items[mid:],part+'1')
        else:
            (raw/(a+part+'.jsonl.xz')).write_bytes(b)
    for a in sorted(set(a for a,t in expected)):
        pack(a,sorted(t for b,t in expected if a==b),'')
def verify(extract):
    keys=set()
    for p in sorted(raw.glob('*.jsonl.xz')):
        for data in lzma.decompress(p.read_bytes()).splitlines():
            row=json.loads(data)
            k=row['arm'],row['tag']
            assert k not in keys and k in expected,k
            keys.add(k)
            fp=path(*k)
            if extract and not fp.exists():
                fp.parent.mkdir(parents=True,exist_ok=True)
                fp.write_bytes(gzip.compress(data,mtime=0))
            assert gzip.decompress(fp.read_bytes())==data,fp
    assert keys==set(expected)
    print('validated',len(keys),'raw records:',len(list(raw.glob('*.jsonl.xz'))),'files')
if __name__=='__main__':
    locked()
    mode,=sys.argv[1:]
    assert mode in ('pack','unpack','check')
    if mode=='pack':encode()
    verify(mode=='unpack')
