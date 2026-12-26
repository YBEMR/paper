"""Universal solver is the pinned function. Comparators change one stage only.
Run in a separate Python process for each number of task classes.
"""
from pathlib import Path
import os,sys,inspect,types,time,hashlib
P=Path(__file__).resolve().parent
sys.path[:0]=[str(P),os.environ['SIX_U']]
import protocol_menu as archive
sys.path.insert(0,str(archive.d.F))
import run
sys.path[:0]=[str(archive.ROOT), str(archive.THREE), str(archive.SLIM)]
import timed,three,unified as u
from unified import cm,px,s,formal,np,st
assert Path(u.__file__)==archive.ROOT/'unified.py' and u.cm is three.cm
assert u.build_menu is three.build_menu and u.screen is three.screen
def source(fn,subs,extra=None):
    # Version-sensitive counterfactuals, fail closed on upstream drift.
    code=inspect.getsource(fn)
    for old,new in subs:
        assert code.count(old)==1,old
        code=code.replace(old,new)
    env=dict(fn.__globals__,**(extra or {}))
    exec(compile(code,'<six-control-'+fn.__name__+'>','exec'),env)
    return env[fn.__name__]
def with_globals(fn,**kwargs):
    return types.FunctionType(fn.__code__,dict(fn.__globals__,**kwargs),fn.__name__,fn.__defaults__)
# Without the retry, spend up to all 384 checks on regular paths.
no_retry=source(three.screen,[("if not accepted and row['checks']>=LIMIT-1:break","if row['checks']>=LIMIT:break"),
 ("if not accepted and first is not None:","if False:")])
nos=with_globals(u.solve,screen=no_retry)
nodp=source(u.solve,[("""        q=st.compact(j,plans[k],H,cl,L,tr*plant.beta,rule='Exact')
        k2=assess(q)[0]
        assert cert[k]['mapping']==cert[k2]['mapping']
        row['after'].append(k2)""","        # Both full-flow replay and initial electrothermal tests are unchanged.")])
reference=source(u.solve,[('ScoreOnly(ms,md,j,H,cl,plant,ini,c)','ScoreOnly(ms,md,j,H,cl,plant,np.zeros_like(ini),c)'),
                         ('L,tr*plant.beta,','L,np.zeros_like(tr),')])
def sequential(M,ms,md,j,H,cl,row):
    """Commit current choice at each boundary. No backtracking or future costs.
    Earliest legal replay of the entire committed prefix preserves contention.
    One optional full-clock retry on committed device identities (no migration).
    """
    M.organize()
    row['prefix_tests']=0; row['ranks']=[]
    kept=[];boost=False
    for i,stage in enumerate(M.stages):
        reps=list(stage[4])[:8] # order by G, single representative per mapping
        opts=[md[i][ms[i][h]] for h in reps]
        def replay(v):
            if i==len(ms)-1:row['checks']+=1
            row['prefix_tests']+=1
            return cm.replay(j[:len(v)],v,H,cl)
        for rank,opt in enumerate(opts,1):
            v=np.concatenate(kept+[opt])
            p,ok=replay(v)
            if ok:break
        if not ok and not boost:
            v=np.concatenate(kept+[opts[0]])
            high=np.where(v<8,7,11)
            if np.any(high!=v):
                boost=True
                p,ok=replay(high)
                v=high;rank=0
                row['boost_at']=i+1
        if not ok:
            row['failed_scene']=i+1
            return []
        kept=[v];row['ranks'].append(rank)
    return [p]
greedy=with_globals(u.solve,screen=sequential)
solvers={'Unified':u.solve,'NoPrefix':three.solve,'NoReplay':nos,'NoDP':nodp,'Reference':reference,'Sequential':greedy}
# The old idle constructor supplies entry_peak but no history peak field.
original=formal.setup
def setup(c):
    pl,cl,ini,h,j,H=original(c)
    if c['history_period'] is None:
        h=dict(h,peak=h['entry_peak'],upper=h['entry_peak'],safe=bool(h['entry_peak']<c['limit_C']))
    return pl,cl,ini,h,j,H
def actual(c):
    return dict(c,history_period=None) if c['history_period']==0 else c
def warm(k):
    timed.warm(k)
    t='C'+str(k)+'_128_19_01'
    c=archive.cases[t]
    j,H,ix,cl=u.local.context(tuple(c['counts'][0]),190,400)
    u.prefixes(j,px.dur,cl)
    assert u.solve(c)[0]['status'] in ('ok','proof','timing','empty')
    if k==2:
        formal.setup=setup
        u.solve(archive.cases['B_64_64'])
        cm.limit=80
        assert np.array_equal(setup(dict(c,history_period=None))[1],setup(c)[1])
def solve(c,arm):
    c=actual(c)
    if c['ambient_C']!=35 or c['limit_C']!=80 or c['history_period']!=2600:
        cm.limit=c['limit_C']
        ts=time.process_time();tw=time.perf_counter()
        pl,cl,ini,h,j,H=setup(c)
        if not h['safe'] or h['entry_peak']>cm.limit:
            return dict(row=dict(status='invalid_history',winner=None,initial=[],after=[],checks=0,
                    inlet=h['entry_peak'],past=h['peak'],jobs=u.x.schedule_hash(j),menu=[],
                    cpu=time.process_time()-ts,wall=time.perf_counter()-tw),plans={},cert={})
    r,plans,cert=solvers[arm](c)
    return dict(row=r,plans=plans,cert=cert)
