"""Rebuild all winning trajectories without calling Core evaluate(), its exponential or its certificate."""
import sys,math,subprocess,functools
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from tables import *

def inputs():
    # Each unique (literal full input hash, full schedule hash) once, even across rounds.
    for p in sorted((ROOT/'evidence').rglob('*.json.gz')):
        if p.parent.name=='reference':continue
        d=unbox(p)
        assert key(cases()[d['tag']])==d['input_sha']
        for w,plan in d['plans'].items():
            assert any(r['winner']==w for r in d['runs'].values())
            yield (d['input_sha'],w), (d['case'],d['tag'],plan,d['initial'],d['entry'],d['jobs_hash'],d['certificates'][w],d['H'])
        for r in d['runs'].values():
            if r['winner']:assert r['winner'] in d['plans'] and d['certificates'][r['winner']]['safe']

def run(profile):
    fixed()
    todo={(k,w):v for (k,w),v in inputs() if (v[0].get('profile') or 'two')==profile}
    start(CORE/'algorithm/engine')
    import entry,numpy as np,four,formal,platform_x1 as x
    from joint_plant import set_electrical
    from scipy.linalg import expm
    init={}
    for (k,w),(c,t,*_) in todo.items():
        if k in init:continue
        x.cm.limit=c.get('limit_C',80.)
        if profile=='two':init[k]=formal.setup(c)
        else:
            plant,e,z,h=x.plant_entry(c)
            if c['history_period'] is None:
                e=np.array(x.cm.old['pair']);z=plant.idle(e)
                h=dict(safe=35+max(z[x.px.obs])<80)
            j,H=four.workload(c['counts'],c['scene_s'],10*c['deadline_ms'],10*c['tail_ms'])
            init[k]=plant,e,z,h,j,H
    active=four.activate(profile) if profile!='two' else None
    results=[]
    @functools.lru_cache(maxsize=50000)
    def kernel(pid,ticks,p):
        r=np.asarray(p)
        m=np.zeros((10,10))
        b=plant.beta*r[8:]
        m[:8,:8]=(np.diag(b)-plant.K)/plant.C[:,None]
        m[:8,8]=(r[:8]+plant.ambient)/plant.C
        m[9,:8]=b;m[9,8]=sum(r[:8])+.3
        dt=ticks*1.e-4
        return expm(dt*m),m[:8,:],dt*.5*math.exp(dt*np.max(np.sum(np.abs(m[:8,:8]),axis=1)))
    def inspect(left,right,ticks,p):
        _,op,fac=kernel(pid,ticks,p)
        peak=35+max(np.max(left[x.px.obs]),np.max(right[x.px.obs]))
        high=peak+fac*np.max(abs(op@left))
        if high<=limit-1.e-7:return peak,high,0
        assert peak<=limit+1.e-8 and ticks>=1/1024,(t,w,peak,high)
        mid=kernel(pid,ticks/2,p)[0]@left
        a,b,i=inspect(left,mid,ticks/2,p)
        c1,d,j1=inspect(mid,right,ticks/2,p)
        return max(a,c1),max(b,d),1+i+j1
    for (k,w),(c,t,a,z,e,job,cert,horizon) in todo.items():
        plant,entry0,ini,h,j,H=init[k]
        if active is not None:plant=active
        else:set_electrical(x.VAR[c['plant']])
        pid=(profile,c['plant'],c.get('ambient_C',35))
        limit=x.cm.limit=float(c.get('limit_C',80))
        assert H==horizon and h['safe'] and x.schedule_hash(j)==job
        assert np.array_equal(entry0,e) and np.max(abs(ini-z))<1e-8,t
        p=np.array(a,dtype=np.int64)
        assert x.schedule_hash(p)==w and cert['safe']
        x.cm.validate(j,p,H,entry0)
        ticks,rows,*_=x.cm.ledger(j,p,H,entry0)
        T=np.diff(ticks);assert T.min()>0 and sum(T)==H
        states=np.empty((len(T)+1,10));states[0]=np.r_[ini,1.,0.]
        A=np.empty((len(T),8,10));f=np.empty(len(T))
        for i,(dt,row) in enumerate(zip(T,rows)):
            M,A[i],f[i]=kernel(pid,int(dt),tuple(row))
            states[i+1]=M@states[i]
        ep=35+states[:,x.px.obs].max(axis=1)
        high=np.maximum(ep[1:],ep[:-1])+f*np.max(abs(np.einsum('ijk,ik->ij',A,states[:-1])),axis=1)
        peak=ep.max();splits=0
        for i in np.flatnonzero(high>limit-1e-7):
            s,high[i],b=inspect(states[i],states[i+1],int(T[i]),tuple(rows[i]))
            peak=max(peak,s);splits+=b
        err=abs(states[-1,9]-cert['J']);ue=abs(high.max()-cert['upper'])
        ee=abs(ep.max()-cert['event_peak_C'])
        assert high.max()<=limit-1e-7 and max(ee,ue,err)<1.e-6,(t,ee,ue,err)
        results.append(dict(tag=t,input_sha=k,plan_hash=w,events=len(ticks),splits=splits,limit_C=limit,
                  J=states[-1,9],event_C=ep.max(),sample_C=peak,upper_C=high.max(),abs_error_J=err,
                  abs_event_error_C=ee,abs_upper_error_C=ue,status='safe',trace_sha=digest(states[:,:8].astype('<f8').tobytes())))
    write('work/replay_'+profile+'.csv',results)
    print(profile,len(results),'independent passes',flush=True)
if __name__=='__main__':
    if len(sys.argv)>1:run(sys.argv[1])
    else:
        (ROOT/'work').mkdir(exist_ok=True)
        unique=dict(inputs())
        groups=sorted(set(v[0].get('profile')or 'two' for v in unique.values()))
        rows=[]
        for g in groups:
            subprocess.run([sys.executable,'-I','-S','-B','-X','utf8',__file__,g],check=True)
            rows+=readcsv(ROOT/('work/replay_'+g+'.csv'))
        assert len(rows)==len(unique)
        write('independent_replay.csv',rows)
