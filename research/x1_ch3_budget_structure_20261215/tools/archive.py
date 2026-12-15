"""Pack independent receipts without lossy conversion. Extraction refuses untrusted paths."""
from pathlib import Path
import sys,tarfile,hashlib,json,os,gzip,io,lzma
ROOT=Path(__file__).resolve().parents[1]
def sha(b):return hashlib.sha256(b).hexdigest()
def pack(group):
    d=ROOT/'evidence'/group
    files=sorted(d.glob('**/*.gz'))
    assert files
    out=ROOT/'evidence'/(group+'.tar.xz')
    manifest={}
    with tarfile.open(out.with_suffix('.partial'),mode='w:xz',preset=5) as ar:
        for path in files:
            k=path.relative_to(ROOT/'evidence').with_suffix('').as_posix()
            buf=gzip.decompress(path.read_bytes())
            manifest[k]=sha(buf)
            h=tarfile.TarInfo(k);h.size=len(buf);h.mtime=0;ar.addfile(h,io.BytesIO(buf))
    os.replace(out.with_suffix('.partial'),out)
    out.with_suffix('.index.json').write_text(json.dumps({'sha256':sha(out.read_bytes()),'files':manifest},indent=2)+'\n',encoding='utf8',newline='\n')
    print(group,len(files),out.stat().st_size)
def unpack(out):
    meta=json.loads(out.with_suffix('.index.json').read_text('utf8'))
    assert sha(out.read_bytes())==meta['sha256']
    with tarfile.open(out,'r:xz') as a:
        assert set(a.getnames())==set(meta['files'])
        for m in a:
            assert m.isfile() and m.name.endswith('.json')
            p=ROOT/'evidence'/(m.name+'.gz');assert p.resolve().is_relative_to((ROOT/'evidence').resolve())
            b=a.extractfile(m).read();assert sha(b)==meta['files'][m.name]
            p.parent.mkdir(parents=True,exist_ok=True)
            if not p.exists():p.write_bytes(gzip.compress(b,compresslevel=3,mtime=0))
            else:assert sha(gzip.decompress(p.read_bytes()))==meta['files'][m.name]
if __name__=='__main__':
    for g in sys.argv[1:]:pack(g)
    for p in sorted((ROOT/'evidence').glob('*.tar.xz')):unpack(p)
