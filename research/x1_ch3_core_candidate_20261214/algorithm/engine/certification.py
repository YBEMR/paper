"""One-pass infinity norm screen with recursive half-interval certificates."""
import numpy as np
import common as cm
from profile_x1 import obs
from numba import njit

def eval_plan(model,segs,T0,limit=80):
    z=np.r_[T0,1.,0.];peak=35+max(z[obs]);upper=peak;unc=0;bad=False
    def certify(z0,z1,p,b,dt):
        nonlocal peak,upper,unc,bad
        M,A,a,v=cm.matrices(model,p,b,dt)
        lo=35+max(max(z0[obs]),max(z1[obs]))
        peak=max(peak,lo)
        if lo>limit+1e-8:bad=True;upper=max(upper,lo);return
        h=dt/10000.
        hi=lo+.5*h*np.exp(h*np.linalg.norm(A,np.inf))*np.max(np.abs(A@z0[:8]+a))
        if hi<=limit-1e-7:upper=max(upper,hi);return
        if dt<1/1024:unc+=1;upper=max(upper,hi);return
        mid=cm.matrices(model,p,b,dt/2)[0]@z0
        certify(z0,mid,p,b,dt/2);certify(mid,z1,p,b,dt/2)
    for dt,p,b in segs:
        new=cm.matrices(model,p,b,dt)[0]@z
        certify(z,new,p,b,dt)
        z=new
    return {'J':z[9],'peak_samples':peak,'upper':upper,'safe':not bad and unc==0,'end':z[:8],'unc':unc}

@njit
def testkernel(ids,mats,as_,vec,dt,ini,step):
    z=np.zeros(10);z[:8]=ini;z[8]=1.
    tr=np.zeros((len(ids)+1,8));tr[0]=ini
    peak=35.+max(ini[:5].max(),ini[6]);upper=peak
    for i,k in enumerate(ids):
        q=mats[k]@z
        lo=-1e10
        for u in (0,1,2,3,4,6):lo=max(lo,35.+max(z[u],q[u]))
        peak=max(peak,lo)
        der=np.max(np.abs(as_[k]@z[:8]+vec[k]))
        upper=max(upper,lo+step[k,0,0]*der)
        z=q;tr[i+1]=q[:8]
    return z[9],peak,max(upper,peak),tr
def evaluate(m,L,ini,limit):
    tt,P,ref,sw=L;dt=np.diff(tt)
    rows,ids=np.unique(np.c_[dt,P],axis=0,return_inverse=True);ids=ids.ravel()
    Ms=[];As=[];aa=[];step=[]
    for row in rows:
        p=tuple(row[1:9]);b=tuple(row[9:])
        M,A,a,v=cm.matrices(m,p,b,int(row[0]));Ms.append(M);As.append(A);aa.append(a)
    h=rows[:,0]/10000
    step=(.5*h*np.exp(h*np.linalg.norm(np.array(As),np.inf,axis=(1,2))))[:,None,None].copy()
    J,pk,hi,tr=testkernel(ids,np.array(Ms),np.array(As),np.array(aa),dt,ini,np.asarray(step))
    hot=pk>limit+1e-8
    safe=not hot and (hi<=limit-1e-7)
    unc=0
    if not hot and not safe:
        q=eval_plan(m,[(int(t),tuple(r[:8]),tuple(r[8:])) for t,r in zip(dt,P)],ini,limit)
        assert abs(q['J']-J)<1e-7
        pk=q['peak_samples'];hi=q['upper'];unc=q['unc'];safe=q['safe']
    return dict(J=float(J),peak=float(pk),upper=float(hi),safe=bool(safe),unc=int(unc)),tr
