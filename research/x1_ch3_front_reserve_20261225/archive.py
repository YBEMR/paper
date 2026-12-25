"""Recoverable per-job unmodified JSONL. No overwrites of existing results."""
import sys,gzip,lzma,json
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import batch as b,split,confirm
def archive(mode,prefix):
    assert mode in ('pack','check','unpack')
    jobs=b.origin.read(b.P/'jobs.json')+split.jobs() if prefix=='set' else confirm.jobs()
    raw=b.P/'raw'
    if mode=='pack':raw.mkdir(exist_ok=True)
    if mode=='unpack':b.D.mkdir(parents=True,exist_ok=True)
    names=sorted(map(b.filename,jobs),key=lambda x:(x.name.split('-')[1],x.name))
    assert len(names)==len(set(names))==(1201 if prefix=='set' else 751)
    for i in range(0,len(names),51):
        group=names[i:i+51]
        f=raw/f'{prefix}_{1+i//51:02d}.jsonl.xz'
        if mode=='pack':
            assert not f.exists(),f
            with lzma.open(f,'wb',preset=5)as out:
                for n in group:
                    data=gzip.decompress(n.read_bytes())
                    assert b'\n' not in data
                    out.write(data+b'\n')
        with lzma.open(f,'rb')as inp:
            for n,line in zip(group,inp,strict=True):
                data=line.removesuffix(b'\n')
                v=json.loads(data)
                assert n.name==f"{v['group']}-{v['tag']}-{round(10*v['limit'])}.gz"
                if mode=='unpack' and not n.exists():
                    n.write_bytes(gzip.compress(data,mtime=0))
                assert gzip.decompress(n.read_bytes())==data,n
        print(f.name,f.stat().st_size,flush=True)
if __name__=='__main__':
    for prefix in sys.argv[2:] or ['set','repeat']:
        assert prefix in ['set','repeat']
        archive(sys.argv[1],prefix)
