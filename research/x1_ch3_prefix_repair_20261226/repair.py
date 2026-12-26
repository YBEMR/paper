"""Experimental extension of the pinned Bridge solver. See change.diff."""
import time,hashlib
from functools import lru_cache
from method import s,e,x,cm,st,local,np,px,pf,formal,rescue,Reference

def variants(j,u,cut):
    """One GPU clock across the cut, then at most one same-side B edit.
    GPU modes 0..7 are ordered by increasing clock on the X1 platform.
    """
    ga=np.flatnonzero(u[:cut]<8)
    gb=np.flatnonzero(u[cut:]<8)+cut
    if not len(ga) or not len(gb):return
    first=gb[0]
    base=u.copy()
    base[first]=max(u[ga[-1]],u[first])
    if base[first]!=u[first]:
        yield 'clock',base
    sides=(('right',np.flatnonzero(j[cut:,1]==1)[:2]+cut),
           ('left',np.flatnonzero(j[:cut,1]==1)[-2:][::-1]))
    # Prefer preserving the per-scene device counts. Try the receiving side first.
    for name,ids in sides:
        if len(ids)==2 and u[ids[0]]>=8 and u[ids[1]]<8:
            v=base.copy()
            v[ids]=base[ids[::-1]]
            yield 'swap_'+name,v
    for name,ids in sides:
        if len(ids) and u[ids[0]]>=8:
            v=base.copy()
            v[ids[0]]=base[first]
            yield 'move_'+name,v

def bridge(j,H,cl,ms,md,path,row):
    u=np.concatenate([d[m[i]] for i,m,d in zip(path,ms,md)])
    log=dict(path=path,source=u,tried=[],chosen=None)
    row['join']=log
    cut=len(md[0][ms[0][path[0]]])
    for op,v in variants(j,u,cut):
        if row['checks']>=NORMAL:break
        log['tried'].append(op)
        row['checks']+=1
        p,ok=cm.replay(j,v,H,cl)
        if ok:
            log['chosen']=op
            yield p
            return

# Timed experiment. Keep the existing budget and reserve two replays only
# while there is no timing-feasible plan. No threshold on load or scene count.
NORMAL=384-2

def retry(j,H,cl,first,row):
    """Fastest clock on each assigned device. Reroute only the first miss."""
    u,previous=first
    v=np.where(u<8,7,11)  # Fastest legal GPU and DLA modes in this X1 table.
    log=dict(before=row['checks'],raised=int(np.count_nonzero(u!=v)),
             reused=False,miss=None,timed=False)
    row['retry']=log
    if np.array_equal(u,v):
        p,ok=previous,False  # First path already failed at the highest clocks.
        log['reused']=True
    else:
        row['checks']+=1
        p,ok=cm.replay(j,v,H,cl)
    if not ok:
        # replay() leaves the unserved suffix zero. Every job has positive duration.
        i=int(np.count_nonzero(p[:,2]))
        log['miss']=i
        v[i]=11 if v[i]<8 else 7
        row['checks']+=1
        p,ok=cm.replay(j,v,H,cl)
    log['timed']=bool(ok)
    if ok:yield p

def solve(c,arm):
    assert arm=='Guard'
    s.trialcache.clear()
    start=time.process_time()
    wall=time.perf_counter()
    cm.limit=c['limit_C']
    plant,cl,ini,h,j,H=(s.prepare4 if e.K==4 else formal.setup)(c)
    assert h['safe'] and h['entry_peak']<=cm.limit
    cold=arm in ('NoFront','Combined')
    reserve=arm in ('Reserve','Guard','Combined')
    fix=arm in ('Repair','Guard','Combined')
    row=dict(jobs=x.schedule_hash(j),past=h['peak'],inlet=h['entry_peak'],winner=None,
             menu=[],patch=[],checks=0,local=0,initial=[],after=[],resume=False,first_checks=0)
    cert={};plans={}
    def finish(status):
        row['status']=status
        row['cpu']=time.process_time()-start
        row['wall']=time.perf_counter()-wall
        assert row['wall']<600 and row['checks']<=384 and len(row['after'])<=4
        return row,plans,cert
    try:lower=(s.four.lower if e.K==4 else formal.relax)(c,plant,cl,ini,H)
    except RuntimeError as exc:
        proof=s.capacity.witness(c,px.dur)
        if 'infeasible' not in str(exc).lower() or not proof:raise
        row['proof']=proof
        return finish('proof')
    dl=c['deadline_ms']*10;tail=c['tail_ms']*10
    @lru_cache(None)
    def build(n):
        forced=False
        if len(n)==2:
            count=s.single_class_counts(local.context(n,dl,tail)[0],px.dur)
            forced=count[0,8:].max()==0
        op=s.Rule(levels=(8500,9000,9500,10000),keep=3 if forced else 2,
                  unique=int(not forced)).active(len(n))
        m=s.menu_once(n,dl,tail,op)
        if not m and fix and forced:
            m,diagnostic=rescue(n,dl,tail,count)
            row['patch'].append(diagnostic)
        return m
    ms=[build(tuple(n))for n in c['counts']]
    row['menu']=list(map(len,ms))
    if not all(ms):return finish('empty')
    sections=np.split(j,np.searchsorted(j[:,0],10000*np.arange(1,len(ms))))
    index=pf.indices if e.K==4 else x.release_index
    md=[{q:s.assignment(z,ix,q)for q in m}for m,z,ix in zip(ms,sections,[index(u) for u in sections])]
    row['menu_hash']=st.select(None,None,ms,md,None)[1]['local_hash']
    M=Reference(ms,md,j,H,cl,None,None,c) if cold else s.Layers(ms,md,j,H,cl,plant,ini,c)
    beam=M.beam('R8',384)
    row['local']=len(M.trials)
    assert row['local']<=8*len(ms) and len(beam)<=384
    first=None
    def screen():
        nonlocal first
        for _,path,_,_,_ in beam:
            if row['checks']>=NORMAL and not cert:break
            row['checks']+=1
            u=np.concatenate([d[m[i]]for i,m,d in zip(path,ms,md)])
            p,ok=cm.replay(j,u,H,cl)
            if first is None and not ok:first=(u,p)
            if ok:yield p
    stream=screen()
    def assess(p):
        k=x.schedule_hash(p)
        if k in cert:return k,None,None
        cm.validate(j,p,H,cl)
        L=cm.ledger(j,p,H,cl)
        v,tr=cm.evaluate(c['plant'],L,ini)
        assert abs(x.ref_fast(j,p,H,cl)-L[2])<1e-7
        if v['safe']:assert not v['unc'] and v['upper']<=cm.limit and v['J']>=lower-1e-7
        plans[k]=p
        cert[k]=dict(v,ref=L[2],sw=L[3],mapping=hashlib.sha256((p[:,0]>=8).tobytes()).hexdigest())
        return k,L,tr
    def take(n):
        base=[]
        for _ in range(n):
            plan=next(stream,None)
            if plan is None:break
            base.append(assess(plan))
        for k,L,tr in base:
            row['initial'].append(k)
            q=st.compact(j,plans[k],H,cl,L,tr*plant.beta,rule='Exact')
            k2=assess(q)[0]
            assert cert[k]['mapping']==cert[k2]['mapping']
            row['after'].append(k2)
    take(2 if reserve else 4)
    row['first_checks']=row['checks']
    if reserve and len(row['initial'])==2 and not any(z['safe'] for z in cert.values()):
        row['resume']=True
        take(2)  # Keep the iterator, the two previous certificates and the original budget.
    # BEGIN boundary
    if not row['initial'] and len(ms)==2 and e.K==2 and beam and row['checks']<NORMAL:
        tick=time.process_time_ns()
        stream=bridge(j,H,cl,ms,md,beam[0][1],row)
        take(1)
        row['extra_ns']=time.process_time_ns()-tick
    # END boundary
    if not row['initial'] and first is not None:
        tick=time.process_time_ns()
        stream=retry(j,H,cl,first,row)
        take(1)
        row['retry_ns']=time.process_time_ns()-tick
    if not row['initial']:return finish('timing')
    assert len({cert[k]['mapping']for k in row['initial']})==len(row['initial'])
    safe=[k for k,z in cert.items()if z['safe']]
    row['winner']=min(safe,key=lambda k:(cert[k]['J'],k),default=None)
    if safe:return finish('ok')
    return finish('uncertain' if any(v['unc']for v in cert.values())else 'temperature')
