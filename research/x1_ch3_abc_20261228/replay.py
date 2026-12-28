"""Rebuild clocks, task calendar, ledger, energy and continuous temperature bounds without the solver."""
import os,sys,multiprocessing as mp
from pathlib import Path
sys.path[:0]=[str(Path(__file__).resolve().parent),os.environ['X1_LIBS'],str(Path(os.environ['EXACT_ROOT'])/'research/x1_ch3_simplified_candidate_20261217/pilot')]
import records as b,review as rv
from review import np
def audit(d):
    t=d['tag'];c=b.CASES[t]
    key=c['plant'],c['ambient_C'],c.get('profile')
    j,H=rv.calendar(c);jobs=rv.digest(j)
    cl,ini=rv.initial(*key[:2],c['history_period'],c['entry_clock'])
    inlet=35+max(ini[rv.OBS]);assert inlet<=c['limit_C']==80
    # Reuse only identical plan bytes within this same input.
    seen={};rows=[]
    for a,x in d['rows'].items():
        if 'jobs' in x:
            assert x['jobs']==jobs and abs(x['inlet']-inlet)<1e-6,(t,a)
        w=x['winner']
        if w is None:continue
        p=np.array(d['plans'][w],dtype=np.int64).T.copy()
        assert p.shape==(len(j),3) and rv.digest(p)==w
        q=x['cert'][w]
        assert b.sha((p[:,0]>=8).tobytes())==q[4]
        if w not in seen:
            dt,codes,sw=rv.ledger(j,p,H,cl,key)
            seen[w]=rv.integrate(key,dt,codes,ini,80)
        J,peak,upper,_,_=seen[w]
        errors=[float(abs(x-y))for x,y in zip((J,peak,upper),q[1:4])]
        assert upper<=80 and max(errors)<1e-6,(t,a,errors)
        rows.append(dict(arm=a,error_J=errors[0],error_peak=errors[1],error_upper=errors[2],upper=float(upper)))
    return len(seen),rows
if __name__=='__main__':
    sums={a:dict(arm=a,checked=0,error_J=0,error_peak=0,error_upper=0,upper=0) for a in b.ARMS}
    n=0
    with mp.get_context('fork').Pool(int(os.environ.get('REVIEW_CPUS',2)))as pool:
        for i,(distinct,rows) in enumerate(pool.imap(audit,b.readall(),chunksize=8)):
            n+=distinct
            for x in rows:
                z=sums[x['arm']];z['checked']+=1
                for key in ('error_J','error_peak','error_upper','upper'):z[key]=max(z[key],x[key])
            if i%250==249:print('verified',i+1,flush=True)
    b.write('verification',list(sums.values()))
    print('verified',sum(x['checked']for x in sums.values()),'winners,',n,'distinct (tag,plan) pairs')
