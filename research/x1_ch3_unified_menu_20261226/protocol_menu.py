"""Frozen inputs and balanced three-way run order. No scheduler imports."""
import collections,csv,gzip,hashlib,itertools,json,os,sys,subprocess
from pathlib import Path
ROOT=Path(__file__).resolve().parent
THREE=Path(os.environ['THREE_DIR'])
def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()
assert digest(THREE/'SHA256SUMS')=='7c99f7604a608a87c7130db42e9a7fd5eec16f0bb98bcd00fd101058c6857cb4'
for line in (THREE/'SHA256SUMS').read_text().splitlines():
    h,n=line.split('  ')
    if n.endswith(('.py','.sh','.json')) or n.startswith(('raw/','tables/')):
        assert digest(THREE/n)==h,n
sys.path.insert(0,str(THREE))
from protocol_three import SLIM, d, cases, dim, series, batches, batchof, key, W
ARMS=('Three','Slim','Unified')
PERMS=list(itertools.permutations(ARMS))
def rank(t):
    return hashlib.sha256(('a114579+unified/'+t).encode()).hexdigest()
first={}
lane={}
for b,group in batches.items():
    for label in sorted({series(t) for t in group}):
        tags=sorted((t for t in group if series(t)==label),key=rank)
        for i,t in enumerate(tags):
            first[t]=PERMS[i%6]
            lane[t]=(i+int(rank(b+label)[:6],16))%9
def order(t,r):
    q=first[t]
    return q[r:]+q[:r]
def jobs(i,k):
    return sorted([t for t in cases if dim(t)==k and lane[t]==i],key=lambda t:(-len(cases[t]['counts']),rank(t)))
def manifest():
    return json.dumps({t:[batchof[t],key(t),lane[t],first[t]] for t in sorted(cases)},separators=(',',':'))+'\n'
def preflight():
    assert len(cases)==3351 and len(set(map(key,cases)))==3251
    assert (ROOT/'inputs.json').read_text()==manifest()
    subprocess.run(['sha256sum','--quiet','-c','design.sha256'],cwd=ROOT,check=True)
def path(t,a):
    return W/(t+'.'+a+'.gz')
def save(t,a,r,cpu,row,plans,cert,serial):
    clock={q:row.pop(q) for q in ('cpu','wall','extra_ns','retry_ns') if q in row}
    clock.update(round=r+1,position=1+order(t,r).index(a))
    assert 0<clock['cpu']<600 and 0<clock['wall']<600 and row['checks']<=384
    result=json.dumps(dict(row=row,plans=plans,cert=cert),default=serial,separators=(',',':'),allow_nan=False)
    dest=path(t,a)
    if not r:
        assert not dest.exists()
        save.cache[a]=(t,result,[])
    u,base,clocks=save.cache[a]
    assert u==t and len(clocks)==r and base==result,(t,a,r)
    clocks.append(clock)
    if r==2:
        record=dict(tag=t,arm=a,cpu=cpu,calls=clocks,data=json.loads(result))
        tmp=dest.with_suffix('.tmp')
        tmp.write_bytes(gzip.compress(json.dumps(record,separators=(',',':'),allow_nan=False).encode(),compresslevel=1,mtime=0))
        tmp.replace(dest)
        save.cache.pop(a)
save.cache={}
if __name__=='__main__':
    if '--manifest' in sys.argv:(ROOT/'inputs.json').write_text(manifest())
    else:preflight()
