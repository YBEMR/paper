"""Event power reconstruction and continuous, bounded thermal certification."""
from collections import defaultdict
from functools import lru_cache
import math

import numpy as np
from numba import njit

from electrics import Electric, electric
from electrical import SWITCH_W, WINDOW_TAIL
from io_heat import R, packed
from models import modes
from physics_scan import with_source
from study import certify_schedule

class MarkedElectric(Electric):
    @lru_cache(maxsize=None)
    def shape(self,task,dev,f):
        t,_=super().shape(task,dev,f)
        return t,float(task==self.tasks[1])

@lru_cache(maxsize=None)
def marker(pair,permission):
    return MarkedElectric(pair,"jpe_central",permission)

def make_schedule(pair,phases,recipe,permission):
    return certify_schedule(marker(pair,permission),phases,recipe)

def intervals(schedule,clocks,tail=True):
    staged,switches,edges,_,_=schedule
    stop=edges[-1]+(WINDOW_TAIL if tail else 0)
    cmd=defaultdict(dict)
    delta=defaultdict(lambda:np.zeros(9))
    for aa,bb,lane,p in staged:
        a,b=round(aa,12),round(bb,12)
        if lane in (0,3):
            delta[a][0]+=1
            delta[b][0]-=1
        else:
            for i,v in ((lane,1),(lane+2,p)):
                delta[a][i]+=v
                delta[b][i]-=v
    for aa,bb,lane,f in switches:
        a,b=round(aa,12),round(bb,12)
        delta[a][lane+4]+=SWITCH_W[lane-1]
        delta[b][lane+4]-=SWITCH_W[lane-1]
        cmd[a][lane-1]=clocks[lane-1].index(f)
    when=sorted({*delta,*edges,stop})
    if tail:
        assert stop==when[-1]
    f=[0,0]
    changes=np.zeros(7)
    data=[]
    for a,b in zip(when,when[1:]):
        if a>=stop:
            break
        for i,v in cmd[a].items():
            f[i]=v
        changes+=delta[a][:7]
        n=math.ceil((b-a)/.02)
        data.extend((a+(b-a)*i/n,a+(b-a)*(i+1)/n,*f,*changes) for i in range(n))
    data=np.array(data)
    dt=data[:,1]-data[:,0]
    assert dt.min()>0 and dt.max()<=.02000001
    available=np.array([2.,1.,1.])
    busy=data[:,4:7]
    bad=np.any((busy<0)|(busy>available),axis=1)
    assert np.all(dt[bad]<=1.1e-12)
    data[:,4:7]=np.clip(busy,0,available)
    return data, int(bad.sum())

def event_power(events,el,marked=True):
    t,clipped=events
    fg=t[:,2].astype(np.int64)
    fd=t[:,3].astype(np.int64)
    w=np.empty((len(t),4))
    device=np.empty((len(t),3))
    for g,gm in enumerate(el.clocks[0]):
        for d,dm in enumerate(el.clocks[1]):
            k=np.flatnonzero((fg==g)&(fd==d))
            if not len(k):
                continue
            b=t[k,4:7]
            active=np.empty((len(k),3))
            active[:,0]=el.stages(0,0,(gm,dm))[0][2]*b[:,0]
            for axis,clock,dev in ((1,gm,"gpu"),(2,dm,"dla")):
                p=t[k,6+axis]
                if marked:
                    pb=np.clip(p,0,b[:,axis])
                    a=el.shape(el.tasks[0],dev,clock)[1]
                    z=el.shape(el.tasks[1],dev,clock)[1]
                    active[:,axis]=a*(b[:,axis]-pb)+z*pb
                else:
                    active[:,axis]=p
            w[k]=el.base((gm,dm))
            w[k,:3]+=active
            w[k,1:3]+=t[k,9:11]
            if el.model is not None and (gm,dm)==el.model.top:
                ug=el.model.curves["gpu",gm].activity
                ud=el.model.curves["dla",dm].activity
                w[k,3]+=el.model.interaction(gm,dm,active[:,1]/ug,active[:,2]/ud)
            device[k]=active
    assert w.min()>=-1e-8 and device.min()>=-1e-8
    dt=t[:,1]-t[:,0]
    return t[:,0],t[:,1],fg,w,dt@w,dt@device,dt@t[:,4:7],clipped

@njit(cache=False)
def integrate(a,b,ix,q,initial,ambient,lam,back,front,M,bias,slope,capacity,env,trace):
    x=initial-ambient
    lo=x.copy()
    hi=x.copy()
    fixed=np.empty(6)
    modes0=np.empty(6)
    modes1=np.empty(6)
    integral=np.empty(6)
    second=np.empty(6)
    y=np.empty(6)
    cum=0.
    balance=0.
    peak_w=0.
    floor_w=math.inf
    peaks2=np.full(6,-math.inf)
    trajectory=np.empty((len(a),6)) if trace else np.empty((0,6))
    change_at=(a[-1]+.3)/2
    for j in range(len(a)):
        k=ix[j]
        dt=b[j]-a[j]
        for i in range(6):
            z=0.
            w=bias[k,i]*(ambient-70)
            for m in range(6):
                z+=front[k,i,m]*x[m]
            for m in range(4):
                w+=M[k,i,m]*q[j,m]
            rate=lam[k,i]
            resp=-math.expm1(-dt*rate)
            amp=z-w
            fixed[i]=w
            modes0[i]=z
            modes1[i]=z-amp*resp
            integral[i]=w*dt+amp*resp/rate
            second[i]=abs(amp)*rate*rate
        stored=0.
        out=0.
        gpu_integral=0.
        gpu_hi=0.
        gpu_lo=0.
        for i in range(6):
            z=inte=curv=0.
            for m in range(6):
                coeff=back[k,i,m]
                z+=coeff*modes1[m]
                inte+=coeff*integral[m]
                curv+=abs(coeff)*second[m]
            y[i]=z
            uncertain=curv*dt*dt/8
            peak=max(z,x[i])
            lo[i]=max(lo[i],peak)
            hi[i]=max(hi[i],peak+uncertain)
            if a[j]>=change_at:
                peaks2[i]=max(peaks2[i],peak+uncertain)
            stored+=capacity[i]*(z-x[i])
            out+=env[i]*inte
            if i==1:
                gpu_integral=inte
                gpu_hi=peak+uncertain+ambient-70
                gpu_lo=min(z,x[i])-uncertain+ambient-70
            if trace:
                trajectory[j,i]=z+ambient
        p=q[j,0]+q[j,1]+q[j,2]+q[j,3]
        beta=slope[k]
        energy=p*dt+beta*(gpu_integral+dt*(ambient-70))
        cum+=energy
        balance+=energy-out-stored
        peak_w=max(peak_w,p+beta*gpu_hi)
        gpu_floor=q[j,1]+beta*gpu_lo
        floor_w=min(floor_w,gpu_floor,p+beta*gpu_lo)
        for i in range(6):
            x[i]=y[i]
    return lo+ambient,hi+ambient,x+ambient,cum,balance,peak_w,floor_w,peaks2+ambient,trajectory

class Replay:
    def __init__(self,net,el,feedback,background):
        self.net=with_source(net,background)
        self.el=el
        self.feedback=feedback
        params=[]
        for clock,beta in el.slopes(feedback).items():
            rate,back,front=modes(self.net,beta)
            projection=front/self.net.c
            matrix=(projection@self.net.injection)/rate[:,None]
            bias=projection[:,self.net.gpu]*beta/rate
            assert np.linalg.eigvalsh(self.net.matrix(beta)).min()>0
            params.append((rate,back,front,matrix,bias,beta))
        self.params=tuple(np.ascontiguousarray(np.array(z)) for z in zip(*params))

    def idle(self,ambient):
        f=tuple(x[0] for x in self.el.clocks)
        return self.net.steady(self.el.base(f),ambient,self.el.slopes(self.feedback)[f[0]])

    def result(self,data,entry,ambient,trace=False):
        a,b,ix,q,nodal,work,load,clipped=data
        lo,hi,last,energy,balance,pmax,pmin,second,track=integrate(
            np.ascontiguousarray(a),np.ascontiguousarray(b),ix,q,entry,float(ambient),
            *self.params,self.net.c,self.net.g.sum(0),trace)
        assert abs(balance)<3e-6 and pmin>=-1e-8, (balance,pmin)
        record=dict(energy_J=energy,peak_W=pmax,min_gpu_or_module_W=pmin,
            balance_J=balance,gpu_peak_C=hi[1],dla_peak_C=hi[2],cpu_peak_C=hi[0],pcb_C=hi[5],
            hot_lo_C=max(lo[:3]),hot_hi_C=max(hi[:3]),pcb_lo_C=lo[5],
            inlet_gpu_C=entry[1],inlet_dla_C=entry[2],inlet_hot_C=max(entry[:3]),
            background_J=nodal[3],gpu_J=nodal[1],dla_J=nodal[2],cpu_J=nodal[0],
            gpu_activity_J=work[1],dla_activity_J=work[2],gpu_busy_s=load[1],dla_busy_s=load[2],
            cpu_busy_s=load[0],gpu_feedback_J=energy-nodal.sum(),tie_clips=clipped)
        return record,last,track

def status(row,limit):
    if row["hot_hi_C"]<=limit and row["pcb_C"]<=R["pcb_C"]:
        return "safe"
    if row["hot_lo_C"]>limit or row["pcb_lo_C"]>R["pcb_C"]:
        return "hot"
    return "unresolved"

def anchor_for(pair,permission,recipe,rates):
    s=make_schedule(pair,((rates,R["design"]["history_s"]),),(recipe,),permission)
    assert s[3]>=-1e-9
    return intervals(s,electric(pair,"jpe_central",permission).clocks,tail=True),s[3]
