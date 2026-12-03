"""Continuous event extrema and period fixed points for the frozen alpha=0 cases."""

from types import SimpleNamespace
import numpy as np
from numba import njit

from engine import EPS, EPS_T, LIMIT, NODE, clocks, ledger
from audit import IndependentTile


@njit
def _advance(y,a,b,q,rate,v,root,ambient,keep):
    low=(y@v.T)/root+ambient
    high=low.copy()
    expends=0.
    trace=np.empty((len(a)+1 if keep else 1,6))
    trace[0]=low
    for i in range(len(a)):
        dt=b[i]-a[i]
        dy=rate*y+(q[i]/root)@v
        after=y+(np.expm1(dt*rate)/rate)*dy
        start=(y@v.T)/root+ambient
        finish=(after@v.T)/root+ambient
        slope=(dy@v.T)/root
        norm=np.sqrt(np.sum(dy*dy))
        curve=(-rate[0]*norm)/root
        margin=np.where(np.abs(slope)>curve*dt+1e-12,0.,curve*dt*dt/8)
        lower=np.maximum(start,finish)
        low=np.maximum(low,lower)
        high=np.maximum(high,lower+margin)
        expends+=dt*q[i].sum()
        y=after
        if keep:
            trace[i+1]=finish
    return y,low,high,expends,trace


class Thermal:
    def __init__(self,net,el,bypass):
        self.net=net
        self.el=el
        self.bypass=bypass
        self.root=np.sqrt(net.c)
        value,vector=np.linalg.eigh(-net.g/np.outer(self.root,self.root))
        assert np.all(value<0)
        self.rate=value
        self.vector=np.ascontiguousarray(vector)
        self.ambient=net.ambient
        q=el.base_w(*clocks(el),bypass)
        self.initial=self.to_modes(net.steady(q,0)[0])

    def to_modes(self,T):
        return ((T-self.ambient)*self.root)@self.vector

    def to_temp(self,y):
        return (y@self.vector.T)/self.root+self.ambient

    def run(self,L,state=None,keep=False):
        y=self.initial.copy() if state is None else state.copy()
        return _advance(y,*L,self.rate,self.vector,self.root,self.ambient,keep)

    def fixed_point(self,L):
        offset=self.run(L,np.zeros(6))[0]
        dt=L[1][-1]-L[0][0]
        out=offset/(-np.expm1(dt*self.rate))
        return out


def cert(low,high,power):
    if power>40+EPS:
        return "power"
    if np.any(low>LIMIT+EPS_T):
        return "hot"
    if np.all(high<=LIMIT-EPS_T):
        return "safe"
    return "unresolved"


def readings(lo,hi,power,energy):
    return dict(status=cert(lo,hi,power),hot_lo=max(lo[:3]),hot_hi=max(hi[:3]),
                ttp_lo=lo[4],ttp_hi=hi[4],power_w=power,energy_j=energy,
                posterior99=("safe" if np.all(hi[:3]<=99-EPS_T) and hi[4]<=80-EPS_T and power<=40+EPS
                             else "hot" if max(lo[:3])>99+EPS_T or lo[4]>80+EPS_T else "other"),
                **{f"upper_{name}":value for name,value in zip(NODE,hi)})


def certificate_period(s,th,first,length):
    L=ledger(s,th.el,th.bypass,first,first+length)
    compare=ledger(s,th.el,th.bypass,first+length,first+2*length)
    if (L[0].shape!=compare[0].shape or not np.allclose(L[0]+length,compare[0],atol=4e-10,rtol=0)
            or not np.allclose(L[1]+length,compare[1],atol=4e-10,rtol=0)
            or not np.allclose(L[2],compare[2],atol=1e-10,rtol=0)):
        return None
    zy=th.fixed_point(L)
    finish,lo,hi,e,_=th.run(L,zy)
    assert np.max(np.abs(finish-zy))<1e-8
    peak=float(np.max(L[2].sum(axis=1)))
    period=readings(lo,hi,peak,e)
    if first>0:
        intro=ledger(s,th.el,th.bypass,0,first)
        z,sl,sh,se,_=th.run(intro)
        sp=float(np.max(intro[2].sum(axis=1)))
    else:
        intro=None
        z=th.initial.copy()
        sl=sh=th.to_temp(z)
        se,sp=0.,0.
    prefix=readings(sl,sh,sp,se)
    for i in range(17):
        # Metzler conductance dynamics make componentwise domination invariant
        # under the same subsequent heat inputs.
        if np.all(th.to_temp(z)<=th.to_temp(zy)+1e-10):
            startup=cert(np.maximum(sl,lo),np.maximum(sh,hi)+1e-9,max(sp,peak))
            proof="componentwise_order"
            break
        z,l,h,_,_=th.run(L,z)
        sl,sh=np.maximum(sl,l),np.maximum(sh,h)
        sp=max(sp,peak)
    else:
        startup="hot" if cert(np.maximum(sl,lo),np.maximum(sh,hi),max(sp,peak))=="hot" else "unresolved"
        proof="temperature_lower_bound" if startup=="hot" else "no_order_proof"
    return period | dict(startup_status=startup,startup_proof=proof,comparison_cycle=i,
                         prefix_hot_hi=prefix["hot_hi"],prefix_ttp_hi=prefix["ttp_hi"],
                         startup_hot_hi=max(sh.max(),hi.max()),startup_ttp_hi=max(sh[4],hi[4]))


def verify_schedule(s,deadline_relevant=True):
    """Independent resource, temporal and switch checks for a selected timed plan."""
    valid=s.lane>=0
    assert np.all(s.start[valid]>=s.ready[valid]-EPS)
    latest=s.stream.deadline-s.end[:,3]
    if deadline_relevant:
        assert min(latest)>=-EPS
    assert np.all(s.start[:,0]>=s.stream.release-EPS)
    assert np.all(s.start[:,1]>=s.end[:,0]-EPS)
    assert np.all(s.start[:,3]>=np.maximum(s.end[:,1],s.end[:,2])-EPS)
    has=s.lane[:,2]>=0
    assert np.all(s.start[has,2]>=s.end[has,1]-EPS)
    for r in range(4):
        on=s.lane==r
        st,ed=s.start[on],s.end[on]
        for a,b,l,_ in s.switches:
            if l==r:
                st=np.append(st,a)
                ed=np.append(ed,b)
        idx=np.argsort(st)
        assert np.all(st[idx][1:]>=ed[idx][:-1]-EPS)
    return float(min(latest))


def independent(s,th,left,right,period=False):
    """Use inherited augmented expm, independent of the fixed-spectra Numba path."""
    from types import SimpleNamespace
    L=ledger(s,th.el,th.bypass,left,right)
    ident=clocks(th.el)
    cache={}
    if period:
        body=SimpleNamespace(intervals=list(zip(*L)),freq=ident)
        block=IndependentTile(body,ident,th.el,th.net,cache)
        M=block.xops[-1]
        init=np.linalg.solve(np.eye(6)-M[:6,:6],M[:6,7])
        z0=th.fixed_point(L)
        assert np.max(np.abs(th.to_temp(z0)-th.ambient-init))<1e-7
    else:
        z0=th.initial
        init=th.to_temp(z0)-th.ambient
    lo=hi=init+th.ambient
    energy=0.
    power=0.
    for a in np.arange(left,right,2.):
        stop=min(right,a+2)
        body=SimpleNamespace(intervals=list(zip(*ledger(s,th.el,th.bypass,a,stop))),freq=ident)
        block=IndependentTile(body,ident,th.el,th.net,cache)
        init,e,l,h,p=block.step(init)
        energy+=e
        lo,hi,power=np.maximum(lo,l),np.maximum(hi,h),max(power,p)
    zend,l,h,ref,_=th.run(L,z0)
    assert abs(energy-ref)<1e-6
    assert np.max(np.abs(th.to_temp(zend)-th.ambient-init))<1e-6
    assert ((max(lo[:3])<=max(h[:3])+1e-6) and (lo[4]<=h[4]+1e-6))
    return readings(lo,hi,power,energy)|dict(error_j=abs(energy-ref),upper_disagreement_c=max(abs(hi-h)),
                                               independent_miss_check_s=verify_schedule(s))
