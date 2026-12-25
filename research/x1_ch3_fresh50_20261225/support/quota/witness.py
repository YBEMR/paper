from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from bound import *
import scoring as s
import numpy as np
def make(t,c,b):
    plant,cl,ini,h,j,H=s.start(c)
    assert np.array_equal(j,np.array(list(events(c))))
    assert h['safe'] and np.array_equal(s.px.dur[:,[7,11]],[[60,191],[152,180]])
    def cert(p):
        s.cm.validate(j,p,H,cl)
        L=s.cm.ledger(j,p,H,cl)
        v,tr=s.cm.evaluate(c['plant'],L,ini)
        v.update(switches=L[3],mapping=hashlib.sha256((p[:,0]>=8).tobytes()).hexdigest())
        return v,(L,tr*plant.beta)
    for idx,seq in enumerate(b['sequences']):
        m=np.array([7 if a=='0'else 11 for a in seq],np.int64)
        p,ok=s.cm.replay(j,m,H,cl)
        if not ok:continue
        v,l=cert(p);q=s.st.compact(j,p,H,cl,*l);w,_=cert(q)
        a=[(v,p),(w,q)];safe=[z for z in a if z[0]['safe']]
        if safe:
            r,z=min(safe,key=lambda it:it[0]['J'])
            return dict(status='ok',cert=r,winner=s.x.schedule_hash(z),plan=z,jobs=s.x.schedule_hash(j),history=h,menu=None,
                  seq=seq,raw=v,after=w,seed=p,rank=idx+1,counts_by_scene=[[int(np.sum((m>=8)&(j[:,1]==k)&(j[:,0]//10000==i)))for k in (0,1)] for i in (0,1)])
    return None
if __name__=='__main__':
    s.init(2)
    for t in focus:
        c=prev[t];b=test(c)
        if not b['ok']:continue
        v=make(t,c,b)
        if v:s.save(Q/'oracle'/(t+'.gz'),v)
        print(t,(v['raw']['peak'],v['cert']['upper'],v['counts_by_scene']) if v else None,flush=True)
