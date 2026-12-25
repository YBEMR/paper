"""Thin experimental adapter for fresh50. Runs under python -ISB."""
import os,sys,ast,time,hashlib,types
from pathlib import Path
from dataclasses import dataclass,replace
from functools import lru_cache
from design import P,S
sys.path[:0]=[os.environ['X1_LIBS'],str(S)]
import engine as e
from engine import x,cm,st,local,np,px,formal,pf,policy,additive
import four,capacity,certification,scipy,numba,llvmlite
from numba import njit
from fastkernel import scan4
assert (np.__version__,scipy.__version__,numba.__version__,llvmlite.__version__)==('1.26.4','1.13.1','0.61.2','0.44.0')

# Only functions from checksum-pinned sources. Skip top-level historical
# drivers, saved run caches and parameter selection in those modules.
def bind(path,names,ns):
    src=S/path
    tree=ast.parse(src.read_text(),filename=str(src))
    tree.body=[v for v in tree.body if isinstance(v,(ast.FunctionDef,ast.ClassDef)) and v.name in names]
    assert set(names)=={v.name for v in tree.body}
    exec(compile(tree,str(src),'exec'),ns)

CAP=local.CAPS
assert CAP==(8500,9000,9500,9800,10000)
trialcache={}
regular=local.modes
co=types.SimpleNamespace(trialcache=trialcache)
bind('study/controls.py',['prepare4','local_trial','frozen'],globals())
bind('quota/proposed.py',['single_class_counts'],globals())
bind('weave/recommended.py',['assignment','phased'],globals())
bind('simplify/policy_s.py',['Rule'],globals())
bind('simplify/individual.py',['menu_once'],globals())
bind('joint/scoring.py',['Layers'],globals())
def normal(pool,n,g,d,low,high,window):
    for q in pool:
        for p in local.PHASES:yield local.recipe(q,n,g,d,p)
recommended=types.SimpleNamespace(assignment=assignment,phased=phased)

def solve(c,arm):
    """Each call starts with no decisions, plans or temperature traces."""
    trialcache.clear()
    start=time.process_time()
    wall=time.perf_counter()
    cm.limit=c['limit_C']
    plant,cl,ini,h,j,H=(prepare4 if e.K==4 else formal.setup)(c)
    assert h['safe'] and h['entry_peak']<=cm.limit
    row=dict(status='pending',jobs=x.schedule_hash(j),winner=None,
             past=h['peak'],inlet=h['entry_peak'],menu=[],checks=0,local=0,raw=0,tuned=0)
    candidates={};plans={}
    def finish(status):
        row['status']=status
        row['cpu']=time.process_time()-start
        row['wall']=time.perf_counter()-wall
        assert row['wall']<600 and row['checks']<=384
        return row,plans,candidates
    try:lower=(four.lower if e.K==4 else formal.relax)(c,plant,cl,ini,H)
    except RuntimeError as exc:
        proof=capacity.witness(c,px.dur)
        if 'infeasible' not in str(exc).lower() or not proof:raise
        row['proof']=proof
        return finish('proof')
    simple=arm in ('Simple','Simple2')
    cap=2 if arm in ('Two','Simple2') else 4
    tune=2 if arm=='DP2' else cap
    recommended.phased=normal if arm=='Regular' or simple else phased
    dl=c['deadline_ms']*10;tail=c['tail_ms']*10
    @lru_cache(None)
    def build(n):
        forced=False
        if len(n)==2:
            jobs=local.context(n,dl,tail)[0]
            forced=single_class_counts(jobs,px.dur)[0,8:].max()==0
        op=Rule(levels=(10000,) if arm=='Flat' else (8500,9000,9500,10000),
                bounds=arm!='NoCount',extended=arm!='NoTail',
                keep=3 if forced and not simple and arm!='Keep2' else 2,
                unique=int(not forced or simple)).active(len(n))
        return menu_once(n,dl,tail,op)
    ms=[build(tuple(n))for n in c['counts']]
    row['menu']=list(map(len,ms))
    if not all(ms):return finish('empty')
    sections=np.split(j,np.searchsorted(j[:,0],10000*np.arange(1,len(ms))))
    index=pf.indices if e.K==4 else x.release_index
    coords=[index(z)for z in sections]
    md=[{q:assignment(z,ix,q)for q in m}for m,z,ix in zip(ms,sections,coords)]
    row['menu_hash']=st.select(None,None,ms,md,None)[1]['local_hash']
    # zero inlet rise in BOTH priority calculation and the Init trial;
    # final physical model and true history never change.
    origin=np.zeros_like(ini) if arm in ('Cold','ColdRank') else ini
    M=Layers(ms,md,j,H,cl,plant,origin,c)
    raw,row['checks']=M.pool('G8' if arm=='NoLocal' else 'R8',cap)
    row['raw']=len(raw);row['local']=len(M.trials)
    assert row['local']<=8*len(ms) and len(raw)<=cap
    if not raw:return finish('timing')
    def assess(p):
        k=x.schedule_hash(p)
        if k in candidates:return k,None,None
        cm.validate(j,p,H,cl)
        L=cm.ledger(j,p,H,cl)
        v,tr=cm.evaluate(c['plant'],L,ini)
        assert abs(x.ref_fast(j,p,H,cl)-L[2])<1e-7
        if v['safe']:assert not v['unc'] and v['upper']<=cm.limit and v['J']>=lower-1e-7
        plans[k]=p
        candidates[k]=dict(v,ref=L[2],sw=L[3],mapping=hashlib.sha256((p[:,0]>=8).tobytes()).hexdigest())
        return k,L,tr
    base=[assess(v['plan'])for v in raw]
    row['initial']=[v[0]for v in base]
    row['after']=[]
    assert len({candidates[k]['mapping'] for k in row['initial']})==len(base)
    for k,L,tr in base[:tune]:
        q=st.compact(j,plans[k],H,cl,L,tr*plant.beta,rule='Ref' if arm in ('Cold','ColdDP') else 'Exact')
        k2,_,_=assess(q)
        assert candidates[k]['mapping']==candidates[k2]['mapping']
        row['after'].append(k2)
    row['tuned']=len(row['after'])
    safe=[k for k,v in candidates.items() if v['safe']]
    row['winner']=min(safe,key=lambda k:(candidates[k]['J'],k),default=None)
    if safe:return finish('ok')
    return finish('uncertain' if any(v['unc'] for v in candidates.values())else 'temperature')
