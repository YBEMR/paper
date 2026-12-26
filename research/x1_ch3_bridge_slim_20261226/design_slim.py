"""Fixed inputs, paired run order and lossless record layout for three Bridge variants."""
import collections, csv, gzip, hashlib, itertools, json, os, sys, subprocess
from pathlib import Path
P=Path(__file__).resolve().parent
H=Path(os.environ['HOLD250'])
R=Path(os.environ['REPAIR250'])
C=Path(os.environ['CORE250'])
def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()
assert sha(H/'SHA256SUMS')=='eb88152ac8826ee819b047c856aa65c15227d76fca4223d3538e91e3d38c5552'
for line in (H/'SHA256SUMS').read_text().splitlines():
    h,f=line.split('  ')
    if f.endswith(('.py','.json','.sh')):assert sha(H/f)==h
sys.path.insert(0,str(H))
from protocol import d, W, core
from core import pin
pin(d.F/'mesh.py','3fe0100f3dfe8a8ed2a24992e9f44fe73bb95e3e356afb9832e3a1c811d6d654')
pin(d.F/'cases.json','93c841ad6ca2bff82f2a7b469fde06d05e4dad55a8f282649a6027004090c971')
pin(d.P/'tables'/'paired.csv','6ba57b717902b81476ea7b1c5eff96a7aeec7b775ecf0d1df4a978fda5839612')
ref=json.loads((d.F/'cases.json').read_bytes())['N2_120_19_25']
assert ref==d.cases['N2_120_19_25']
grid={f'B_{a}_{b}':dict(ref,id=f'B_{a}_{b}',counts=[[a,120-a],[b,120-b]])
      for a in range(36,85) for b in range(36,85)}
batches=dict(legacy450=d.cases.copy(),dev250=core.cases.copy(),
             hold250=json.loads((H/'cases.json').read_bytes()),grid2401=grid)
assert list(map(len,batches.values()))==[450,250,250,2401]
cases={t:c for block in batches.values() for t,c in block.items()}
batchof={t:g for g,block in batches.items() for t in block}
assert len(cases)==3351 and all(c['id']==t and c['limit_C']==80 and c['ambient_C']==35 for t,c in cases.items())
ARMS=('Bridge','Retry','Slim')
REPS=range(3)
perms=list(itertools.permutations(ARMS))
def dim(t):
    return len(cases[t]['counts'][0])
def series(t):
    return 'B_120_19' if t in grid else d.series(t)
def key(t):
    obj={k:v for k,v in cases[t].items() if k!='id'}
    return hashlib.sha256(json.dumps(obj,sort_keys=True,separators=(',',':')).encode()).hexdigest()
def uniform(s):
    return hashlib.sha256(('Slim/1ca36638/'+s).encode()).hexdigest()
work={k:sorted([t for t in cases if dim(t)==k],key=lambda t:(-len(cases[t]['counts']),uniform(t))) for k in (2,4)}
first={}
for g,block in batches.items():
    for s in sorted({series(t) for t in block}):
        for i,t in enumerate(sorted((t for t in block if series(t)==s),key=uniform)):
            first[t]=perms[i%6]
def order(t,r):
    a=first[t]
    return a[r:]+a[:r]
def file(t):
    return W/(t+'.gz')
def load(t):
    a=json.loads(gzip.decompress(file(t).read_bytes()))
    assert a['tag']==t
    return a
def write(name,rows):
    rows=list(rows)
    out=P/'tables'/name
    out.parent.mkdir(exist_ok=True)
    with out.open('w',newline='') as f:
        dst=csv.DictWriter(f,list(rows[0]),lineterminator='\n')
        dst.writeheader()
        dst.writerows(rows)
def manifest():
    return json.dumps({t:dict(batch=batchof[t],input=key(t),order=first[t]) for t in sorted(cases)},
                      separators=(',',':'),sort_keys=True)+'\n'
def check():
    assert (P/'manifest.json').read_text()==manifest()
    subprocess.run(['sha256sum','--quiet','-c','design.sha256'],check=True,cwd=P)
    d.preflight()
    print('PASS',len(cases),'records',len({key(t) for t in cases}),'distinct',list(map(len,work.values())),flush=True)
if __name__=='__main__':
    if '--manifest' in sys.argv:
        (P/'manifest.json').write_text(manifest())
    else:check()
