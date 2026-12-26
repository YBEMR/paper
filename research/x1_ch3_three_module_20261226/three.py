"""Three stages: uniform interleaving, ScoreOnly beam, fixed-cap full-flow DP."""
import time, hashlib
from functools import lru_cache
from method import s,e,x,cm,st,local,np,px,pf,formal

LEVELS=(8500,9000,9500,10000)
LIMIT=384
PATHS=4

def build_menu(n,dl,tail):
    """ScoreOnly quota bounds with regular phases for *every* admissible quota.
    As in the ancestor, the two-class kernel uses count bounds and tail capacity.
    The same retention rule (two distinct mode sequences) applies throughout.
    """
    jobs,H,ix,entry=local.context(n,dl,tail)
    two=len(n)==2
    if two:count=s.single_class_counts(jobs,px.dur)
    window=min(int(jobs[-1,2]),H)-2-int(jobs[0,4])
    caps=LEVELS+((window,) if two and window>10000 else ())
    # scan4 expects five slots. The duplicate final bound has no new quotas.
    limits=np.array(caps if two else caps+(10000,))
    scan=local.scan if two else s.scan4
    ne,nl=(3,2) if two else (1,1)
    result=[]
    for g,d in local.PAIRS:
        box=x.deadline_box(jobs,g,d,px.dur)
        if box is None:continue
        lo,hi=map(np.asarray,box[:2])
        if two:
            lo=np.maximum(lo,np.asarray(n)-count[:,g])
            hi=np.minimum(hi,count[:,d])
            if np.any(lo>hi):continue
        A,B,key,_,_=scan(np.asarray(n),g,d,lo,hi,px.dur,px.inc,limits,ne,nl)
        pool={v[2] for v in local.rows(A[-1],B[-1],key[-1])[:nl]}
        top=[]
        for i in range(len(LEVELS)):
            top=sorted(top+local.rows(A[i],B[i],key[i]))[:ne]
            pool.update(v[2] for v in top)
        legal=[]
        for quota in sorted(pool):
            for phase in local.PHASES:
                q=local.recipe(quota,n,g,d,phase)
                u=local.modes(jobs,ix,q)
                if np.any(px.dur[jobs[:,1],u]>box[2]):continue
                plan,ok=cm.replay(jobs,u,H,entry)
                if ok:
                    legal.append((round(x.ref_fast(jobs,plan,H,entry),10),q,u.tobytes()))
        result.extend(local.retain(legal,1,2))
    return tuple(sorted(result))

class ScoreOnly(s.Layers):
    """Use the original G initial-temperature score instead of local DP trials."""
    def trial(self,stage,i):
        return stage[3][i]

def screen(M,ms,md,j,H,cl,row):
    beam=M.beam('R8',LIMIT)
    assert not M.trials and len(beam)<=LIMIT
    row['beam_size']=len(beam)
    first=None
    accepted=[]
    for _,path,_,_,_ in beam:
        if not accepted and row['checks']>=LIMIT-1:break
        row['checks']+=1
        u=np.concatenate([d[m[i]] for i,m,d in zip(path,ms,md)])
        plan,ok=cm.replay(j,u,H,cl)
        if row['checks']==1:first=u
        if ok:
            accepted.append(plan)
            if len(accepted)==PATHS:break
    if not accepted and first is not None:
        # One timing retry on the same devices. No migration or swap.
        v=np.where(first<8,7,11)
        raised=int(np.count_nonzero(v!=first))
        row['replay']=dict(source=first,raised=raised,passed=False)
        if raised:
            row['checks']+=1
            plan,ok=cm.replay(j,v,H,cl)
            if ok:
                accepted.append(plan)
                row['replay']['passed']=True
    return accepted

def solve(c):
    s.trialcache.clear()
    start=time.process_time()
    wall=time.perf_counter()
    cm.limit=c['limit_C']
    plant,cl,ini,h,j,H=(s.prepare4 if e.K==4 else formal.setup)(c)
    assert h['safe'] and h['entry_peak']<=cm.limit
    row=dict(jobs=x.schedule_hash(j),past=h['peak'],inlet=h['entry_peak'],winner=None,
             menu=[],checks=0,local=0,initial=[],after=[])
    cert={};plans={}
    def finish(status):
        row['status']=status
        row['cpu']=time.process_time()-start
        row['wall']=time.perf_counter()-wall
        assert row['wall']<600 and row['checks']<=LIMIT and len(row['after'])<=PATHS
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
        return build_menu(n,dl,tail)
    ms=[build(tuple(n)) for n in c['counts']]
    row['menu']=list(map(len,ms))
    if not all(ms):return finish('empty')
    sections=np.split(j,np.searchsorted(j[:,0],10000*np.arange(1,len(ms))))
    index=pf.indices if e.K==4 else x.release_index
    md=[{q:local.modes(z,ix,q) for q in m} for m,z,ix in zip(ms,sections,[index(u) for u in sections])]
    row['menu_hash']=st.select(None,None,ms,md,None)[1]['local_hash']
    M=ScoreOnly(ms,md,j,H,cl,plant,ini,c)
    seeds=screen(M,ms,md,j,H,cl,row)
    if not seeds:return finish('timing')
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
    for k,L,tr in [assess(p) for p in seeds]:
        row['initial'].append(k)
        q=st.compact(j,plans[k],H,cl,L,tr*plant.beta,rule='Exact')
        k2=assess(q)[0]
        assert cert[k]['mapping']==cert[k2]['mapping']
        row['after'].append(k2)
    assert len({cert[k]['mapping'] for k in row['initial']})==len(row['initial'])
    safe=[k for k,z in cert.items() if z['safe']]
    row['winner']=min(safe,key=lambda k:(cert[k]['J'],k),default=None)
    return finish('ok' if safe else 'uncertain' if any(v['unc'] for v in cert.values()) else 'temperature')
