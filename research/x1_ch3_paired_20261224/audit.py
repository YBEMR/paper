"""Verify deliveries independently with pilot/review (SciPy matrix exponentials)."""
import sys,os,json,hashlib
from pathlib import Path
R=Path(__file__).resolve().parent
X=Path(os.environ['X'])
sys.path[:0]=[str(R),str(X/'pilot')]
from data import C,targets,devtests,locked,branches,T,save,path,fetch
import review as rv
from review import np
from functools import lru_cache
from collections import Counter
import itertools
cache={}
old=json.loads((X/'pilot/algorithm/cases.json').read_bytes())
def check_demand(proof,c,key,j):
    dur=rv.physics(key)[4]
    g=dur[:,:8].min(axis=1)
    d=dur[:,8:].min(axis=1)
    if 'scene' in proof:
        counts=c['counts'][proof['scene']]
        x,y=proof['gpu_weight'],proof['dla_weight']
        assert x+y==1000 and min(x,y)>=0
        demand=np.dot(counts,np.minimum(g*x,d*y))*c['scene_s']
        avail=(10000*c['scene_s']+10*c['deadline_ms'])*1000
        assert demand==proof['weighted_tick_demand'] and avail==proof['weighted_tick_capacity'] and demand>avail
        return 'weighted'
    b=proof['first_overloaded_interval']
    ids=[v['index'] for v in b['tasks']]
    target,other=(g,d) if proof['device']=='GPU' else (d,g)
    _,k,due,_,ready=j[ids].T
    assert len(ids)==len(set(ids)) and (other[k]>due-ready-2).all()
    assert target[k].sum()==b['demand']>b['capacity']==max(due)-2-min(ready)
    return 'mandatory'
@lru_cache(None)
def check_history(key,period,clock):
    key=key[:2]+(None,)
    cl,ini=rv.initial(*key[:2],period,clock)
    start=35.+max(ini[rv.OBS])
    if not period:return start,start
    hp=np.asarray(sorted(rv.OLD['history_plan'],key=lambda row:row[0]),dtype=object)[:,2:5].astype(np.int64)
    dt,codes,_=rv.ledger(np.array(rv.OLD['history_jobs']),hp,period,cl,key)
    cycle=np.eye(9)
    for n,k in zip(dt,codes):cycle=rv.transition(key,int(k),int(n))[0][:9,:9]@cycle
    idle=rv.initial(*key[:2],None,'history_pair')[1]
    assert min((cycle@np.r_[idle,1.])[:8]-idle)>-1e-7
    z=np.linalg.matrix_power(cycle,6000000//period-1)@np.r_[idle,1.]
    peak=35.+max(z[rv.OBS])
    for n,k in zip(dt,codes):
        z=rv.transition(key,int(k),int(n))[0][:9,:9]@z
        peak=max(peak,35.+max(z[rv.OBS]))
    assert np.max(abs(z[:8]-ini))<rv.TOL
    return start,peak
def trace(tag,key,ini,dt,codes):
    ticks=np.cumsum(dt)
    rows=[];z=np.r_[ini,1.,0.]
    a=0;lo=0
    for sec in list(range(0,int(ticks[-1]),500))+[int(ticks[-1])]:
        while a<len(ticks) and ticks[a]<=sec:
            z=rv.transition(key,int(codes[a]),int(dt[a]))[0]@z
            lo=int(ticks[a]);a+=1
        w=z if lo==sec else rv.transition(key,int(codes[a]),sec-lo)[0]@z
        rows.append(dict(tag=tag,t_s=sec/10000,observed_max_C=max(w[rv.OBS])+35.,GPU_C=w[1]+35.,NPU_C=w[2]+35.,J=w[-1]))
    return rows
traces=[]
def verify(r,a,t,c):
    assert r['tag']==t and r['arm']==a
    jobs,H=rv.calendar(c)
    h=rv.digest(jobs)
    assert h==r['jobs_hash']
    key=(c['plant'],c.get('ambient_C',35),c.get('profile'))
    cl,ini=rv.initial(*key[:2],c['history_period'],c['entry_clock'])
    inlet,past=check_history(key,c['history_period'],c['entry_clock'])
    cap=c['limit_C']
    if 'history' in r:
        assert cl==r['entry'] and np.max(abs(ini-r['initial']))<rv.TOL
        assert abs(inlet-r['history']['entry_peak'])<rv.TOL
        assert r['history']['safe']==(r['status']!='invalid_history')
        assert len(r['certs'])<=24 and len(r['search'].get('joint_results',[]))<=4
        assert r['search'].get('screen_attempts',0)<=384
    for attempt in r.get('attempts',[]):
        if attempt.get('why')=='invalid_device_or_switch':
            rejected=np.asarray(attempt['rejected_plan'])
            assert rv.digest(rejected)==attempt['rejected_hash'] and 'certificate' not in attempt
            try:
                rv.ledger(jobs,rejected,H,cl,key)
            except ValueError as exc:
                assert str(exc)=='device or switch conflict'
            else:raise AssertionError('rejected schedule unexpectedly passed independent validation')
    for arm,z in branches(r):
        row=dict(tag=t,arm=arm,status=z['status'],jobs_hash=h,winner=z['winner'],inlet_C=inlet,history_endpoint_max_C=past)
        w=z['winner'];v=z['certificate']
        if z['status']!='safe':
            assert w is None and z['plan'] is None and v is None
            row['result']='no_winner'
            if z['status']=='proven_infeasible':row['result']=check_demand(r['proof'],c,key,jobs)
            if z['status']=='invalid_history':
                assert past>cap or inlet>cap
                row['result']='invalid_history'
            yield row
            continue
        assert past<=cap and inlet<=cap
        assert v['safe'] and v['unc']==0
        p=np.asarray(z['plan'])
        assert p.dtype.kind in 'iu' and rv.digest(p)==w
        if 'certs' in r:assert v==r['certs'][w]
        if 'mapping' in v:assert hashlib.sha256((p[:,0]>=8).tobytes()).hexdigest()==v['mapping']
        tok=(key,H,h,w,tuple(cl),tuple(ini),cap)
        row.update(reused=int(tok in cache))
        if tok not in cache:
            dt,codes,sw=rv.ledger(jobs,p,H,cl,key)
            cache[tok]=(*rv.integrate(key,dt,codes,ini,cap),sw,len(dt))
            if t in ['A2600_35','A0_35','H10_80']:
                traces.extend(trace(t,key,ini,dt,codes))
        J,peak,upper,ref,halves,sw,events=cache[tok]
        assert max(upper,v['upper'])<=cap and sw==v['switches']
        row.update(J=J,peak_C=peak,upper_C=upper,margin_C=cap-upper,splits=halves,switches=sw,events=events)
        for field,value in [('J',J),('peak',peak),('upper',upper),('reference_J',ref)]:
            row['err_'+field]=abs(value-v[field])
            assert row['err_'+field]<rv.TOL,(t,arm,field,value,v[field])
        row['result']='verified'
        yield row
if __name__=='__main__':
    locked()
    partial='--partial' in sys.argv
    out=[];n=0
    for a,t in itertools.chain(targets(),devtests()):
        if partial and not path(a,t).exists():continue
        c=C.get(t) or dict(old[t[3:]],ambient_C=35)
        try:
            out.extend(verify(fetch(a,t),a,t,c))
        except Exception:
            print('failed',a,t,flush=True);raise
        n+=1
        if n%200==0:print(n,len(cache),flush=True)
    if not partial:
        assert n==2226 and len(out)==2496
        save('audit.csv',out)
        save('thermal_trace.csv',traces)
    print('verified packages',n,'checked records',len(out),Counter(z['result'] for z in out),'distinct integrations',len(cache))
