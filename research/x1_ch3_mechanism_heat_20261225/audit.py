"""Independent replay with SciPy expm for each distinct schedule/arrival/limit.
Usage: python -ISB audit.py [--watch]. No use of scheduling functions.
"""
import sys,os,ast,hashlib,json,gzip,time,csv,math
from functools import lru_cache
from pathlib import Path
P=Path(__file__).resolve().parent
sys.path.insert(0,str(P))
import design as d
d.check()
sys.path[:0]=[os.environ['X1_LIBS'],str(d.S/'exact/pilot')]
import review as rv
from review import np
D=Path(os.environ.get('WORK',P/'scratch')).resolve()
T=P/'tables'
T.mkdir(exist_ok=True)
cases=d.read(P/'inputs.json')
jobs=d.read(P/'order.json')
source=d.F/'audit50.py'
tree=ast.parse(source.read_text())
tree.body=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='check_demand']
exec(compile(tree,str(source),'exec'))
@lru_cache(None)
def history(key,period,entry,cap):
    key=key[:2]+(None,)
    clocks,ini=rv.initial(*key[:2],period,entry)
    hp=np.array(sorted(rv.OLD['history_plan'],key=lambda r:r[0]),dtype=object)[:,2:5].astype(np.int64)
    dt,codes,_=rv.ledger(np.array(rv.OLD['history_jobs']),hp,period,clocks,key)
    cycle=np.eye(9)
    for n,k in zip(dt,codes):
        cycle=rv.transition(key,int(k),int(n))[0][:9,:9]@cycle
    idle=rv.initial(*key[:2],None,'history_pair')[1]
    assert min((cycle@np.r_[idle,1.])[:8]-idle)>-1e-7
    z=(np.linalg.matrix_power(cycle,6000000//period-1)@np.r_[idle,1.])[:8]
    _,pk,hi,_,_=rv.integrate(key,dt,codes,z,cap)
    return pk,hi,35+max(ini[rv.OBS]),clocks,ini
def check(path,cache):
    rec=json.loads(gzip.decompress(path.read_bytes()))
    tag=rec['tag'];cap=rec['limit'];c=dict(cases[tag],limit_C=cap)
    key=(c['plant'],c['ambient_C'],c.get('profile'))
    j,H=rv.calendar(c)
    jhash=rv.digest(j)
    pk0,up0,inlet,cl,ini=history(key,c['history_period'],c['entry_clock'],cap)
    for a,r in rec['arms'].items():
        assert r['jobs']==jhash and abs(pk0-r['past'])<1e-6 and abs(inlet-r['inlet'])<1e-6
        if 'proof' in r:assert check_demand(r['proof'],c,key,j)=='weighted'
    for h,v in rec['cert'].items():
        p=np.asarray(rec['plans'][h])
        assert rv.digest(p)==h and hashlib.sha256((p[:,0]>=8).tobytes()).hexdigest()==v['mapping']
        identifier=(tag,cap,h)
        if identifier in cache:continue
        dt,codes,sw=rv.ledger(j,p,H,cl,key)
        # Violations are verified independently by finding a violating time.
        # Use a loose envelope only for the energy replay of rejected schedules.
        real_cap=cap if v['safe'] else 1000
        J,pk,up,ref,splits=rv.integrate(key,dt,codes,ini,real_cap)
        if not v['safe'] and pk<=cap:
            try:rv.integrate(key,dt,codes,ini,cap)
            except ValueError as exc:assert str(exc) in ('temperature above limit','uncertified temperature')
            else:raise ValueError(('disputed rejection',identifier))
        assert sw==v['sw'] and abs(ref-v['ref'])<1e-6 and abs(J-v['J'])<1e-6
        if v['safe']:
            assert up<=cap and max(abs(pk-v['peak']),abs(up-v['upper']))<1e-6
        cache[identifier]=dict(tag=tag,limit=cap,plan=h,jobs=jhash,valid=int(v['safe']),
            J=J,peak=pk,upper=up if v['safe'] else '',error_J=abs(J-v['J']),history_upper=up0,
            inlet=inlet,history_peak=pk0,switches=sw,splits=splits if v['safe'] else '')
def main():
    targets={D/f'{g}-{t}-{cap}.gz' for k,g,t,cap,arms in jobs}
    cache={};start=time.time()
    while targets:
        ready=sorted(q for q in targets if q.is_file())
        if not ready:
            if '--watch' not in sys.argv:raise RuntimeError('missing input')
            time.sleep(2);continue
        for f in ready:
            check(f,cache)
            targets.remove(f)
            if len(targets)%50==0:print('left',len(targets),'checked',len(cache),'seconds',round(time.time()-start),flush=True)
    import lzma
    with lzma.open(T/'audit.csv.xz','wt',newline='',encoding='utf-8')as out:
        w=csv.DictWriter(out,fieldnames=next(iter(cache.values())).keys())
        w.writeheader()
        for key in sorted(cache):w.writerow(cache[key])
    print('PASS',len(cache),max(r['error_J'] for r in cache.values()))
if __name__=='__main__':main()
