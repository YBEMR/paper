"""Study inputs and deterministic allocation. No scheduling imports."""
import os,sys,json,random,gzip,hashlib,subprocess
from pathlib import Path
P=Path(__file__).resolve().parent
def path(name,default):
    return Path(os.getenv(name,default)).resolve()
B=path('BRIDGE',P.parent/'x1_ch3_boundary_20261225')
F=path('FRONT',P.parent/'x1_ch3_front_reserve_20261225')
O=path('OLD',P.parent/'x1_ch3_mechanism_heat_20261225')
S=path('FRESH50',P.parent/'x1_ch3_fresh50_20261225')
W=path('WORK',P/'scratch')
T=P/'tables'
R=path('REG_ROOT',P.parents[1])
E=path('EXACT_ROOT',P/'exact-checkout')
identity=json.loads((P/'identity.json').read_bytes())
entry=E/identity['entry']
def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()
def pin(p,h):
    assert sha(p)==h,p
pin(O/'inputs.json','018dca68e3a52db2a050c3e950f2e49241fc9df046e4d0c089c0321b059a05e4')
pin(B/'joiner.py','de504bf50cf998c924206d0638b29ac83fbbdf08ee67b6825fb2827d0a88b8a0')
pin(B/'upstream.sha256','4c86029f4ad89b3a55258b94f6916b7547048d8fb40dc5c5902b18a948706021')
for base,manifest in [(O,F/'previous.sha256'),(S,O/'upstream.sha256'),(F,B/'upstream.sha256')]:
    for line in manifest.read_text().splitlines():
        h,n=line.split('  ')
        pin(base/n,h)
cases=json.loads((O/'inputs.json').read_bytes())
assert len(cases)==450 and all(t==c['id'] and c['limit_C']==80 for t,c in cases.items())
def preflight():
    pin(R/'FORMAL_ALGORITHMS.json','d25c2c230268afe3f9dc3fb2e2b07ac212c94091d9c135e223f54859180ff427')
    check=R/'research/formal_algorithm_registry/check_ch3.py'
    pin(check,'5aa814087bc5649809d66f4feb2ed90c36533b756e68fcdf2f45d0168b25caf3')
    out=subprocess.check_output([sys.executable,'-B',check,'--checkout',E,'--arm','Exact'])
    assert json.loads(out)==identity and identity['static_version_check']=='PASS'
    print(out.decode().strip(),flush=True)
def series(t):
    return t.rsplit('_',1)[0]
def schedule():
    rng=random.Random(2512251051)
    lanes=[[] for _ in range(8)]
    for group in sorted({series(t) for t in cases}):
        tags=sorted(t for t in cases if series(t)==group)
        assert len(tags)==50
        rng.shuffle(tags)
        base=4 if len(cases[tags[0]]['counts'][0])==4 else 0
        offset=rng.randrange(4)
        for i,t in enumerate(tags):
            lanes[base+(i+offset)%4].append((t,i%2))
    for work in lanes:rng.shuffle(work)
    return [[(t,trial,'Exact' if (order+trial)%2 else 'Bridge')
            for trial in [1,2] for t,order in work] for work in lanes]
def filename(t,i,name):
    return W/f'{name}-{i}-{t}.gz'
def save(t,i,name,r,p,z,serial):
    path=filename(t,i,name)
    assert not path.exists(),path
    payload=dict(tag=t,trial=i,arm=name,row=r,plans=p,cert=z)
    raw=json.dumps(payload,allow_nan=False,separators=(',',':'),default=serial).encode()
    tmp=path.with_suffix('.tmp')
    tmp.write_bytes(gzip.compress(raw,compresslevel=1,mtime=0))
    tmp.replace(path)
def load(t,i,name):
    d=json.loads(gzip.decompress(filename(t,i,name).read_bytes()))
    assert (d['tag'],d['trial'],d['arm'])==(t,i,name)
    return d
