"""Pack original uncompressed per-job JSON and restore exact payloads in WORK."""
from pathlib import Path
import gzip,sys,os,lzma,json
P=Path(__file__).resolve().parent
D=Path(os.getenv('WORK',P/'scratch')).resolve()
R=P/'raw'
def name(row):
    return f"{row['group']}-{row['tag']}-{row['limit']}.gz"
def main(mode):
    assert mode in ('pack','unpack','check')
    names=sorted(f'{g}-{t}-{c}.gz' for _,g,t,c,_ in json.loads((P/'order.json').read_bytes()))
    assert len(set(names))==len(names)==650
    if mode=='pack':R.mkdir(exist_ok=True)
    if mode=='unpack':D.mkdir(parents=True,exist_ok=True)
    for i in range(0,len(names),50):
        f=R/f'batch_{i//50+1:02d}.jsonl.xz'
        group=names[i:i+50]
        if mode=='pack':
            assert not f.exists(),f
            with lzma.open(f,'wb',preset=6) as out:
                for n in group:
                    data=gzip.decompress((D/n).read_bytes())
                    assert name(json.loads(data))==n and b'\n' not in data
                    out.write(data+b'\n')
        with lzma.open(f,'rb') as stream:
            for n,line in zip(group,stream,strict=True):
                data=line.removesuffix(b'\n')
                assert name(json.loads(data))==n
                if mode=='unpack' and not (D/n).exists():
                    (D/n).write_bytes(gzip.compress(data,compresslevel=2,mtime=0))
                assert gzip.decompress((D/n).read_bytes())==data,n
        print(f.name,f.stat().st_size)
if __name__=='__main__':main(sys.argv[1])
