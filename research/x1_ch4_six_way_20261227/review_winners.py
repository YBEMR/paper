"""Rebuild the calendar, interval ledger, heat trajectory and energy outside all solvers."""
import sys,os,hashlib
from pathlib import Path
sys.path[:0]=[str(Path(__file__).resolve().parent),os.environ['X1_LIBS'],str(Path(os.environ['EXACT_ROOT'])/'research/x1_ch3_simplified_candidate_20261217/pilot')]
import records as batch
import review as rv
from review import np
def audit(t,d):
    c=batch.cases[t];key=(c['plant'],c['ambient_C'],c.get('profile'))
    j,H=rv.calendar(c);jobs=rv.digest(j)
    cl,ini=rv.initial(*key[:2],c['history_period'],c['entry_clock'])
    inlet=35+max(ini[rv.OBS]);assert inlet<=80
    cache={};out=[]
    for a,x in d.items():
        if x['jobs']:assert x['jobs']==jobs,(t,a)
        if x['inlet'] is not None:assert abs(x['inlet']-inlet)<1e-6
        w=x['winner']
        if not w:continue
        p=np.array(x['plan'],dtype=np.int64).T.copy()
        assert p.shape==(len(j),3)and rv.digest(p)==w
        q=x['cert'][w]
        assert batch.digest((p[:,0]>=8).tobytes())==q[4]
        if w not in cache:
            dt,codes,sw=rv.ledger(j,p,H,cl,key)
            cache[w]=rv.integrate(key,dt,codes,ini,80)
        J,peak,upper,_,_=cache[w]
        err=[abs(u-v)for u,v in zip((J,peak,upper),q[1:4])]
        assert upper<=80 and max(err)<1e-6,(a,t,err)
        out.append(dict(arm=a,error_J=err[0],error_peak=err[1],error_upper=err[2],upper=upper))
    return out
def one(pair):
    return audit(*pair)
if __name__=='__main__':
    sums={a:dict(arm=a,count=0,error_J=0,error_peak=0,error_upper=0,upper=0)for a in batch.arms}
    import multiprocessing as mp
    with mp.get_context('fork').Pool(int(os.environ.get('REVIEW_CPUS',1))) as pool:
        for i,rows in enumerate(pool.imap(one,batch.readall(),chunksize=4)):
            for r in rows:
                z=sums[r['arm']];z['count']+=1
                for k in ('error_J','error_peak','error_upper','upper'):z[k]=max(z[k],float(r[k]))
            if i%100==99:print('checked',i+1,flush=True)
    batch.write('verification',list(sums.values()))
    print('PASS',sum(r['count']for r in sums.values()),'winners')
