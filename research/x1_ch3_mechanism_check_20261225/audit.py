"""Verify winners with pilot/review in a process separate from the search.
Demand and thermal-history checks are carried over from the paired 20261224 audit.
"""
import os,sys,hashlib
from functools import lru_cache
from pathlib import Path
sys.path[:0]=[str(Path(__file__).resolve().parent),str(Path(os.environ['X'])/'pilot')]
from io_check import *
import review as rv
from review import np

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


def verify(group):
    t=group['tag'];c=C[t]
    jobs,H=rv.calendar(c);digest=rv.digest(jobs)
    key=(c['plant'],c['ambient_C'],c.get('profile'))
    cl,ini=rv.initial(*key[:2],c['history_period'],c['entry_clock'])
    inlet,past=check_history(key,c['history_period'],c['entry_clock'])
    cap=c['limit_C']
    cache={}
    assert set(group['runs'])==set(ARMS)
    for a in ARMS:
        z=group['runs'][a]
        assert a==z['arm'] and z['jobs_hash']==digest
        assert cl==z['entry'] and np.max(abs(ini-z['initial']))<rv.TOL
        assert abs(inlet-z['history']['entry_peak'])<rv.TOL
        assert z['history']['safe']==(z['status']!='invalid_history')
        w=z['winner'];cert=z['certs'];s=z['search']
        assert not s.get('timeout')
        assert len(cert)<=24 and len(s.get('joint_results',[]))<=4
        assert s.get('screen_attempts',0)<=384 and s.get('screened',0)<=128
        assert s.get('attempts',0)<=20
        assert w==min((k for k in cert if cert[k]['safe']),key=lambda k:(cert[k]['J'],k),default=None)
        row=dict(tag=t,arm=a,status=z['status'],jobs_match=1,prior_peak_C=past,inlet_C=inlet)
        if not w:
            if z['status']=='invalid_history':
                assert past>cap or inlet>cap
                row['check']='history_over_limit'
            elif z['status']=='proven_infeasible':
                row['check']=check_demand(z['proof'],c,key,jobs)
            else:
                assert z['status']=='no_safe_schedule_found'
                row['check']='unresolved'
            yield row
            continue
        assert z['status']=='safe' and past<=cap and inlet<=cap
        v=cert[w]
        assert v['unc']==0 and v['safe']
        p=np.asarray(group['plans'][w])
        assert p.dtype.kind in 'iu' and rv.digest(p)==w
        assert hashlib.sha256((p[:,0]>=8).tobytes()).hexdigest()==v['mapping']
        row['reused']=int(w in cache)
        if w not in cache:
            dt,codes,sw=rv.ledger(jobs,p,H,cl,key)
            cache[w]=(*rv.integrate(key,dt,codes,ini,cap),sw,len(dt))
        J,peak,upper,ref,halves,sw,events=cache[w]
        assert max(upper,v['upper'])<=cap and sw==v['switches']
        row.update(check='verified',J=J,peak_C=peak,upper_C=upper,margin_C=cap-upper,splits=halves,switches=sw,events=events)
        for field,value in [('J',J),('peak',peak),('upper',upper),('reference_J',ref)]:
            row['err_'+field]=abs(value-v[field])
            assert row['err_'+field]<rv.TOL,(t,a,field,value,v[field])
        yield row
    assert set(cache)==set(group['plans'])

if __name__=='__main__':
    check_files()
    partial='--partial' in sys.argv
    audit=[]
    for grp in rows(partial=partial):
        audit.extend(verify(grp))
    if not partial:
        assert len(audit)==4310
        save('audit',audit)
    winners=[r for r in audit if r['check']=='verified']
    print('rows',len(audit),'verified',len(winners),'distinct input/winners',sum(1-r['reused'] for r in winners))
    print({f:max(r['err_'+f] for r in winners) for f in ['J','upper','peak','reference_J']})
