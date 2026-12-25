"""Study code for the X1 candidate at ca4812d. Entry: batch.py, then run.py."""
import time,hashlib
from functools import lru_cache
import batch
import solver as s
from solver import e,x,cm,st,local,np,px,pf,formal,policy

class Reference(s.Layers):
    """Reference-power front end. Neither scores nor trials read a temperature."""
    def organize(self):
        if self.gdone:return
        self.gdone=True
        self.stages=[]
        reuse={}
        for m,d,n in zip(self.ms,self.md,self.c['counts']):
            n=tuple(n)
            if n not in reuse:
                # The intercept of the original G score for the reference power.
                vals=[float(self.c['scene_s']*(sum(s.additive.evaluate.average(q)[0])+.3))for q in m]
                branches={}
                rep={}
                for i in sorted(range(len(m)),key=lambda i:(round(vals[i],10),i)):
                    group=branches.setdefault(policy.signature(d[m[i]]),[])
                    group.append(i)
                    rep[i]=group[0]
                reuse[n]=(n,m,d,vals,{v[0]:v for v in branches.values()},rep)
            self.stages.append(reuse[n])
    def trial(self,stage,i):
        n,m,d,vals,groups,rep=stage
        h=rep[i]
        if (n,h) not in self.trials:
            j,H,_,_=local.context(n,10*self.c['deadline_ms'],10*self.c['tail_ms'])
            p,ok=cm.replay(j,d[m[h]][:sum(n)],H,self.cl)
            val=float('inf')
            if ok:
                z=st.compact(j,p,H,self.cl,None,None,rule='Ref')
                val=min(s.frozen(j,b,H,self.cl,px.idle,px.act)for b in (p,z))*self.c['scene_s']
            self.trials[n,h]=val
        return self.trials[n,h]

def rescue(n,dl,tail,count):
    """Only for an empty forced menu. Check middle phase at fastest clocks.
    The original per-class and timing bounds still apply. Return at most one."""
    j,H,ix,entry=local.context(n,dl,tail)
    g,d=7,11
    assert all(px.dur[:,g]==px.dur[:,:8].min(axis=1)) and all(px.dur[:,d]==px.dur[:,8:].min(axis=1))
    box=x.deadline_box(j,g,d,px.dur)
    log=dict(n=n,attempts=0,chosen=None)
    if box is None:return (),log
    low=np.maximum(box[0],np.asarray(n)-count[:,g])
    high=np.minimum(box[1],count[:,d])
    if np.any(low>high) or low[0]!=0:return (),log
    log.update(low=int(low[1]),high=int(high[1]))
    for q in range(int(high[1]),int(low[1])-1,-1):
        c=local.recipe((0,q),n,g,d,(0,1))
        u=s.assignment(j,ix,c)
        log['attempts']+=1
        if np.any(px.dur[j[:,1],u]>box[2]):continue
        if cm.replay(j,u,H,entry)[1]:
            log['chosen']=c
            return (c,),log
    return (),log

def solve(c,arm):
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
    def screen():
        for _,path,_,_,_ in beam:
            row['checks']+=1
            u=np.concatenate([d[m[i]]for i,m,d in zip(path,ms,md)])
            p,ok=cm.replay(j,u,H,cl)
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
    if not row['initial']:return finish('timing')
    assert len({cert[k]['mapping']for k in row['initial']})==len(row['initial'])
    safe=[k for k,z in cert.items()if z['safe']]
    row['winner']=min(safe,key=lambda k:(cert[k]['J'],k),default=None)
    if safe:return finish('ok')
    return finish('uncertain' if any(v['unc']for v in cert.values())else 'temperature')
