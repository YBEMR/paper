"""Independent review. Construct releases, events and linear dynamics directly from the delivered plan."""
from pathlib import Path
import sys,os,collections,csv,time,json,gzip,hashlib
from functools import lru_cache
P=Path(__file__).resolve().parent
sys.path[:0]=[str(P),str(P.parent/'exact/pilot')]
import review as rv
from review import np
from monitor import load,D
def getc():
    return json.load(open(P/'study/cases.json'))|json.load(open(P/'meta/scale.json'))|json.load(open(P/'meta/heat.json'))
CS=getc()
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
@lru_cache(None)
def env(t):
    c=CS[t];j,H=rv.calendar(c)
    key=(c['plant'],c.get('ambient_C',35),c.get('profile'))
    cl,ini=rv.initial(*key[:2],c['history_period'],c['entry_clock'])
    inlet,past=check_history(key,c['history_period'],c['entry_clock'])
    return j,H,rv.digest(j),key,cl,ini,inlet,past,c['limit_C']
cache={}
def verify(t,a,v):
    j,H,h,key,cl,ini,inlet,past,cap=env(t)
    assert v['tag']==t and v['arm']==('cauws' if a=='CAcheck' else a)
    if v['status']!='proof':assert v.get('jobs_hash',v.get('jobs'))==h
    cert=v.get('certificate',v.get('cert'))
    w=v.get('winner')
    if v.get('history'):assert abs(float(v['history']['entry_peak'])-inlet)<1e-6
    row=dict(tag=t,arm=a,status=v['status'],winner=w,jobs=h,inlet_C=inlet,history_peak_C=past,limit_C=cap)
    for u in v.get('attempts',[]):
        if u.get('why')=='invalid_device_or_switch':
            p=np.asarray(u['rejected_plan']);assert rv.digest(p)==u['rejected_hash']
            try:rv.ledger(j,p,H,cl,key)
            except ValueError as exc:assert str(exc)=='device or switch conflict'
            else:raise ValueError('rejected plan is feasible')
    if not w:
        assert not cert and not v.get('plan') and v['status']not in ('ok','safe')
        row['result']='no_winner'
        if v['status']=='bad_history':
            assert max(past,inlet)>cap;row['result']='invalid_history'
        if v['status']=='proven_infeasible':
            row['result']=check_demand(v['proof'],CS[t],key,j)
        if v['status']=='proof':
            from capacity import witness
            p=witness(CS[t],rv.physics(key)[4]);assert p
            row['result']=check_demand(p,CS[t],key,j)
        return row
    assert v['status']in ('ok','safe') and cert['safe'] and not cert['unc'] and max(inlet,past)<=cap
    z=np.asarray(v['plan']);assert rv.digest(z)==w
    if 'mapping' in cert:assert hashlib.sha256((z[:,0]>=8).tobytes()).hexdigest()==cert['mapping']
    if (t,w)not in cache:
        dt,codes,sw=rv.ledger(j,z,H,cl,key)
        cache[t,w]=(*rv.integrate(key,dt,codes,ini,cap),sw)
        if t in ('A2600_35','A0_35','H10_80'):traces.extend(trace(t,key,ini,dt,codes))
    J,pk,up,ref,halves,sw=cache[t,w]
    assert max(up,cert['upper'])<=cap and sw==cert['switches']
    row.update(result='verified',J=J,peak_C=pk,upper_C=up,switches=sw,ref_J=ref,halves=halves)
    for fld,num in [('J',J),('peak',pk),('upper',up),('reference_J',ref)]:
        if fld in cert:
            row['err_'+fld]=abs(num-cert[fld])
            assert row['err_'+fld]<1e-6,(t,a,fld,num,cert[fld])
    return row
def dump(f,rs):
    if not rs:return
    temp=f.with_suffix('.tmp')
    with open(temp,'w',newline='')as h:
        w=csv.DictWriter(h,fieldnames=list(dict.fromkeys(k for r in rs for k in r)))
        w.writeheader();w.writerows(rs)
    temp.replace(f)
def scan(f):
    tab=D/f
    return sorted(tab.glob('*.gz'))if tab.exists()else []
def run():
    processed=set();rows=[]
    expected={'Both':522,'Zhou':500,'Li':500,'cauws':500,'niknafs':500,'Global':500,'Exact':500,'Scale':350,'Ablation':150}
    while True:
        ready=True
        if (P/'tables/late.json').exists():expected['CAcheck']=len(json.load(open(P/'tables/late.json')))
        else:ready=False
        for a,n in expected.items():
            files=scan(a)
            assert len(files)<=n
            if len(files)<n:ready=False
            for f in files:
                if f in processed:continue
                processed.add(f)
                z=load(f)
                if a=='Ablation':
                    for name,r in z.items():rows.append(verify(f.stem,name,r))
                else:rows.append(verify(f.stem,a,z))
        dump(P/'tables/audit.csv',sorted(rows,key=lambda r:(r['tag'],r['arm'])))
        dump(P/'tables/thermal_trace.csv',sorted(traces,key=lambda r:(r['tag'],r['t_s'])))
        print(len(processed),len(rows),len(cache),time.ctime(),flush=True)
        if ready or '--once'in sys.argv:break
        time.sleep(45)
    if ready:
        assert len(rows)==4922+expected['CAcheck']
        print('done',len(rows),len(cache),max(v for r in rows for k,v in r.items()if k.startswith('err_')),flush=True)
if __name__=='__main__':run()
