"""I/O only. All run identifiers are names relative to the study root."""
import json,hashlib,sys,os,time,lzma,gzip,platform,sysconfig
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
up=ROOT.parent/'x1_ch3_core_candidate_20261214'
CORE=up if up.is_dir() else ROOT.parents[1]/'X1_ch3_Core_candidate_20261214/research/x1_ch3_core_candidate_20261214'
def read(p):return json.loads(Path(p).read_text('utf-8-sig'))
def digest(b):return hashlib.sha256(b).hexdigest()
def plain(v):
    if hasattr(v,'tolist'):return v.tolist()
    if isinstance(v,bytes):return v.hex()
    raise TypeError(type(v))
def enc(obj):return json.dumps(obj,default=plain,sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False).encode()
def key(obj):return digest(enc(obj))
def save(path,data):
    path=Path(path);path.parent.mkdir(exist_ok=True,parents=True)
    if isinstance(data,bytes):b=data
    else:b=enc(data)
    if path.suffix=='.gz':b=gzip.compress(b,compresslevel=3,mtime=0)
    if path.suffix=='.xz':b=lzma.compress(b,preset=3)
    tmp=path.with_suffix(path.suffix+'.part');tmp.write_bytes(b);os.replace(tmp,path)
def unbox(p):
    p=Path(p);b=p.read_bytes()
    if p.suffix=='.xz':b=lzma.decompress(b)
    if p.suffix=='.gz':b=gzip.decompress(b)
    return json.loads(b)
design=read(ROOT/'design.json')
def cases():
    db=read(CORE/'algorithm/cases.json')
    assert len(db)==127 and set(design['focus'])<=set(db)
    d=design['new_input']
    for tag,letters in {**d['screen'],**d['holdout']}.items():
        c=dict(db[d['base']],id=tag,suite='structure',counts=[d['per_second'][i] for i in letters]);c.pop(d['omit'])
        db[tag]=c
    f=design['holdout_four'];z=db[f['base']]
    db['blind4']=dict(z,id='blind4',counts=[z['counts'][ord(l)-65] for l in f['blind4']])
    return db
def fixed():
    for k,h in read(ROOT/'core_hashes.json').items():
        assert digest((CORE/k).read_bytes())==h,k
def start(engine):
    assert sys.flags.isolated and sys.flags.no_site and __debug__
    for k in ['OPENBLAS','MKL','OMP','NUMEXPR','NUMBA','BLIS']:os.environ[k+'_NUM_THREADS']='1'
    os.environ['VECLIB_MAXIMUM_THREADS']='1'
    def offline(event,args):
        if event in ('socket.connect','socket.bind','socket.getaddrinfo','socket.sendto'):raise RuntimeError('offline only')
    sys.addaudithook(offline)
    for k in ('purelib','platlib'):
        p=sysconfig.get_path(k)
        if p not in sys.path:sys.path.append(p)
    sys.path.insert(0,str(engine))
def versions():
    import numpy,scipy,numba
    return [platform.system(),platform.release(),os.getenv("PROCESSOR_IDENTIFIER"),sys.version.split()[0],numpy.__version__,scipy.__version__,numba.__version__,os.environ['NUMBA_NUM_THREADS']]
