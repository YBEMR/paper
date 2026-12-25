"""Compare sets with shared work for accuracy only. No shared work in timing."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from policy_s import *
import time
@lru_cache(None)
def catalog(n,dl,tail):
    return allmenus(n,dl,tail,tuple(study.names))
def loadmenu(n,dl,tail,a):return catalog(n,dl,tail)[a]
def runone(t):
    fn=dest/(t+'.gz')
    if fn.exists():return
    c=cases_now[t];start=perf_counter()
    z=study.bundle(c)
    if t in allw:
        ref=rd(D/('confirm' if t in conf else 'revised')/(t+'.gz'))['Global']
        study.same(z['G'],ref)
    elif t in edges:
        ref=rd(P.parent/'overview'/'edges'/(t+'.gz'))['Global']
        study.same(z['G'],ref)
    s.save(fn,z)
    print(t,round(perf_counter()-start,2),len({v.get('winner') for v in z.values()}),flush=True)
edges={p.stem:rd(p)['case']for p in (P.parent/'overview'/'edges').glob('*.gz')}
def go(k,n,which='base',arms=None,custom=None):
    global cases_now,dest
    if which=='base':cases_now=prev|thermal|edges;dest=P/'out'
    elif which=='extra':cases_now={k:v for k,v in allw.items() if k not in prev and k not in thermal};dest=P/'extra'
    else:cases_now=custom;dest=P/which
    dest.mkdir(exist_ok=True)
    ts=sorted(t for t,c in cases_now.items() if len(c['counts'][0])==k and not(dest/(t+'.gz')).exists())
    if not ts:return
    init(k);local.modes=recommended.assignment;study.menus=loadmenu;study.names=arms or mainarms
    catalog.cache_clear()
    tag='L%d_120_01'%k
    z=study.bundle(prev[tag])
    study.same(z['G'],archive.get(tag)['Global'])
    random.Random(9240).shuffle(ts)
    if which=='base':ts.sort(key=lambda t:0 if t.startswith(('L','D')) else (1 if t in thermal or t in edges else 2))
    print('start',len(ts),study.names,flush=True)
    if n==1:
        for t in ts:runone(t)
    else:
        with multiprocessing.get_context('fork').Pool(n)as pool:list(pool.imap_unordered(runone,ts))
if __name__=='__main__':go(int(sys.argv[1]),int(sys.argv[2]),sys.argv[3] if len(sys.argv)>3 else 'base',sys.argv[4:])
