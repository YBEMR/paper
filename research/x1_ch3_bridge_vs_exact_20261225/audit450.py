"""Independent validation of every retained schedule and the failure evidence."""
from pathlib import Path
import sys,json,gzip,tempfile,time,math
from collections import Counter
sys.path.insert(0,str(Path(__file__).resolve().parent))
from archive450 import d,write,parts,parse,names,single,order
sys.path.insert(0,str(d.O))
import audit as a,summary
from audit import rv,np
assert a.cases==d.cases and 'standalone' not in sys.modules and 'solver' not in sys.modules

def records():
    if '--live' not in sys.argv:
        for path,tags in parts():
            yield from parse(path,tags)
        return
    # Early read of round 1. Archive mode additionally checks the two-round log.
    todo=set(d.cases)
    while todo:
        ready=sorted(t for t in todo if all(d.filename(t,1,x).exists() for x in names))
        if not ready:time.sleep(2)
        for t in ready:
            yield single(t,1)[0]
            todo.remove(t)

def check(rec,temp,cache):
    t=rec['tag']; c=d.cases[t]
    assert list(rec['arms'])==list(names)
    j,H=rv.calendar(c)
    key=(c['plant'],c['ambient_C'],c.get('profile'))
    if 'times'in rec:
        assert len(rec['times'])==2
        for trial,times in enumerate(rec['times'],1):
            assert (times['lane'],times['first'])==order[t,trial]
            for n in names:
                r=times[n]
                assert 0<r['cpu']<600 and 0<r['wall']<600
                if n=='Exact':assert 0<r['core_cpu']<=r['cpu']
    assert set(rec['plans'])==set(rec['cert'])=={h for arm in rec['arms'].values() for h in arm['initial']+arm['after']}
    temp.write_bytes(gzip.compress(json.dumps(rec,separators=(',',':')).encode(),compresslevel=1,mtime=0))
    a.check(temp,cache)
    lo,step=summary.relaxed(c) if len(c['counts'][0])==2 else (None,None)
    row=dict(tag=t,series=d.series(t),jobs=rv.digest(j),relaxed=lo,last_step=step)
    evidence=False
    success=False
    for n,r in rec['arms'].items():
        ids=set(r['initial']+r['after'])
        assert len(r['initial'])<=(20 if n=='Exact' else 4) and 0<=r['checks']<=384
        before=r['picks'] if n=='Exact' else r['initial']
        assert len(before)==len(r['after'])<=4 and set(before)<=set(r['initial'])
        for p,q in zip(before,r['after']):
            assert rec['cert'][p]['mapping']==rec['cert'][q]['mapping']
        if n=='Exact' and r['status']!='proof':assert r['route']=='G-table'
        if n=='Bridge':
            assert r['local']<=8*len(c['counts'])
            if 'join' in r:assert len(r['join']['tried'])<=5 and len(r['after'])<=1
        if r.get('diagnosis',{}).get('status')=='proven_infeasible':
            assert a.check_demand(r['diagnosis'],c,key,j)=='mandatory'
            evidence=True
        if 'proof' in r:
            assert n=='Bridge' or 'infeasible' in r['exception'].lower()
            evidence=True
        safe=[h for h in ids if rec['cert'][h]['safe']]
        winner=min(safe,key=lambda h:(rec['cert'][h]['J'],h),default=None)
        assert winner==r['winner'] and bool(winner)==(r['status']=='ok')
        assert all(bool(cache[t,80,h]['valid'])==rec['cert'][h]['safe']for h in ids)
        if winner:
            z=cache[t,80,winner]
            assert max(z['upper'],z['history_upper'])<=80 and lo!=0
            assert abs(min(cache[t,80,h]['J']for h in safe)-z['J'])<1e-6
            success=True
        row[n]=r['status']
    assert not (success and evidence)
    row['classification']='feasible' if success else ('infeasible_relaxed' if lo==0 else ('proven_infeasible' if evidence else 'unknown'))
    return row

if __name__=='__main__':
    cache={}; cls=[]; start=time.monotonic()
    d.W.mkdir(exist_ok=True,parents=True)
    with tempfile.TemporaryDirectory(dir=d.W) as stage:
        for rec in records():
            cls.append(check(rec,Path(stage)/'audit.gz',cache))
            if len(cls)%25==0:print(len(cls),len(cache),round(time.monotonic()-start,1),flush=True)
    assert len(cls)==len({r['tag']for r in cls})==450
    print('valid',Counter(z['valid']for z in cache.values()),'max error J',max(z['error_J']for z in cache.values()))
    print(Counter((z['Exact'],z['Bridge'],z['classification'])for z in cls))
    suffix='_first' if '--live'in sys.argv else ''
    write('certificates'+suffix+'.csv.xz',[cache[k] for k in sorted(cache)])
    write('feasibility'+suffix+'.csv',sorted(cls,key=lambda r:r['tag']))
