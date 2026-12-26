"""Frozen inputs and balanced three-way run order. No scheduler imports."""
import collections,csv,gzip,hashlib,itertools,json,os,sys,subprocess
from pathlib import Path
ROOT=Path(__file__).resolve().parent
SLIM=Path(os.environ['SLIM_DIR'])
def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()
assert digest(SLIM/'SHA256SUMS')=='362d7fa7c7c17d98a766045adf4bff94c36e14c7bd21ab538a714089d1aa8d5b'
for line in (SLIM/'SHA256SUMS').read_text().splitlines():
    h,n=line.split('  ')
    if n.endswith(('.py','.sh','.json')) or n.startswith(('raw/','tables/')):
        assert digest(SLIM/n)==h,n
sys.path.insert(0,str(SLIM))
from design_slim import d, cases, dim, series, batches, batchof, key, W, check as upstream
d.pin(d.P/'official.py','9e1ba26926c3f9c9fc31e82ba85685e14daeaf0aadb6f563510f4c427528f036')
ARMS=('Exact','Slim','Three')
PERMS=list(itertools.permutations(ARMS))
def rank(t):
    return hashlib.sha256(('0940ac4+three/'+t).encode()).hexdigest()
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
    upstream()
    assert len(cases)==3351 and len(set(map(key,cases)))==3251
    assert (ROOT/'inputs.json').read_text()==manifest()
    subprocess.run(['sha256sum','--quiet','-c','design.sha256'],cwd=ROOT,check=True)
def path(t,a):
    return W/(t+'.'+a+'.gz')
def save(t,a,r,cpu,row,plans,cert,serial):
    clock={q:row.pop(q) for q in ('cpu','wall','extra_ns','retry_ns','stage_s','core_cpu') if q in row}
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
