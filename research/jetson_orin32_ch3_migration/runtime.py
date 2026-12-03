"""Joint GPU/DLA FIFO replay on the frozen continuous stage and power tables."""

from dataclasses import replace
from itertools import product
from pathlib import Path
import heapq
import sys

import numpy as np
from numba import njit

HERE=Path(__file__).resolve().parent
CARRY=HERE.parent/"jetson_orin32_constrained_reference/continuous_carryover"
sys.path.insert(0,str(CARRY))
from engine import (Action, CASES, EPS, GUARD, Schedule, clocks, ledger, make_stream,
                    metrics, save, setup, stages)
from thermal import Thermal, cert, readings, verify_schedule

OUT=HERE/"results"
TAIL=.16
E=dict(case_id="E",power_family="uniform",trigger="design_boundary",mode="maxn",power="nominal",
       timing="nominal",fallback="0",thermal="symmetric",ambient_c="50",rpa="0.75",bypass="0",c_scale="1")


@njit(cache=True)
def kernel(release,kind,mapped,times,commands,init,dt,watts,lane,delay):
    n=len(release)
    pending=[(0.,-1,-1,-1)]
    heapq.heappop(pending)
    for i in range(n):
        heapq.heappush(pending,(release[i],0,i,0))
    for i in range(len(times)):
        heapq.heappush(pending,(times[i],1,i,0))
    queue=[[(0.,-1,-1)] for i in range(4)]
    for r in range(4):
        heapq.heappop(queue[r])
    busy=np.zeros(4,np.bool_)
    current=init.copy()
    target=init.copy()
    ready=np.full((n,4),-1.)
    start=ready.copy()
    end=ready.copy()
    power=np.zeros((n,4))
    sw=[(0.,0.,-1,-1)]
    sw.pop()
    while len(pending):
        now=pending[0][0]
        while len(pending) and pending[0][0]<=now+1e-12:
            t,event,i,j=heapq.heappop(pending)
            if event==1:
                target[:]=commands[i]
            elif event==3:
                busy[i]=False
                current[i-1]=j
            else:
                k,m=kind[i],mapped[i]
                if event==2:
                    busy[lane[k,m,j]]=False
                    if j==3:
                        continue
                    j=j+1 if lane[k,m,j+1]>=0 else 3
                r=lane[k,m,j]
                ready[i,j]=t
                heapq.heappush(queue[r],(t,i,j))
        for r in range(4):
            if busy[r]:
                continue
            if 0<r<3 and current[r-1]!=target[r-1]:
                sw.append((now,now+delay,r,target[r-1]))
                heapq.heappush(pending,(now+delay,3,r,target[r-1]))
                busy[r]=True
            elif len(queue[r]):
                _,i,j=heapq.heappop(queue[r])
                k,m=kind[i],mapped[i]
                g,d=current
                duration=dt[g,d,k,m,j]
                start[i,j],end[i,j],power[i,j]=now,now+duration,watts[g,d,k,m,j]
                heapq.heappush(pending,(now+duration,2,i,j))
                busy[r]=True
    return ready,start,end,power,sw


class Replay:
    def __init__(self,case,phases,history=None):
        self.el,self.net,self.bypass=setup(case)
        assert self.el.alpha==0
        self.thermal=Thermal(self.net,self.el,self.bypass)
        self.history=history
        self.offset=4. if history else 0.
        self.prefix=() if history is None else (history["action"],)*2
        self.initial=clocks(self.el) if history is None else history["action"].freq
        self.y0=self.thermal.initial if history is None else self.thermal.to_modes(np.array(history["temperature"]))
        self.stream=make_stream("B",(((60,4),) if history else ()) + tuple(phases))
        self.gpus=tuple(self.el.op["gpu"])
        self.dlas=tuple(self.el.op["dla"])
        self.lookup={f:(self.gpus.index(f[0]),self.dlas.index(f[1])) for f in product(self.gpus,self.dlas)}
        shape=(len(self.gpus),len(self.dlas),2,2,4)
        self.dt,self.w=np.zeros(shape),np.zeros(shape)
        for f,(g,d) in self.lookup.items():
            self.dt[g,d],self.w[g,d],self.lane=stages(self.el,Action(*f,0,0))
        self.cohorts=np.searchsorted(self.stream.cohort,np.arange(int(self.stream.horizon/2)+1))
        self.init=np.array(self.lookup[self.initial],dtype=np.int64)
        self.horizon=sum(d for _,d in phases)
        self.loaded=[a for a,d in phases for _ in range(d//2)]

    def make(self,actions):
        seq=self.prefix+tuple(actions)
        count=self.cohorts[len(seq)]
        s=replace(self.stream,**{x:getattr(self.stream,x)[:count] for x in
           ("release","deadline","kind","load","ordinal","cohort","cut")},horizon=float(2*len(seq)))
        k=s.kind
        q=np.array([(a.a,a.b) for a in seq])[s.cohort,k]
        ratio=q/np.where(k==0,40,s.load)
        x=s.ordinal*ratio
        m=(np.floor(x+ratio+1e-12)>np.floor(x+1e-12)).astype(np.int64)
        for j in range(len(seq)):
            a,b=self.cohorts[j:j+2]
            q=m[a:b]
            ix=k[a:b]
            assert np.count_nonzero(q[ix==0])==2*seq[j].a
            assert np.count_nonzero(q[ix==1])==2*seq[j].b
        freqs=np.array([self.lookup[a.freq] for a in seq],dtype=np.int64)
        ready,start,end,w,sw=kernel(s.release,k,m,np.arange(len(seq))*2.,freqs,self.init,
                                   self.dt,self.w,self.lane,GUARD)
        switches=[(a,b,r,(self.gpus if r==1 else self.dlas)[f]) for a,b,r,f in sw]
        return Schedule(s,m,ready,start,end,self.lane[k,m],w,switches,self.initial)

    def slice(self,s,a,b):
        return ledger(s,self.el,self.bypass,self.offset+a,self.offset+b)

    def incumbent(self,actions,keep=False):
        s=self.make(actions)
        verify_schedule(s)
        L=self.slice(s,0,self.horizon+TAIL)
        z,l,h,e,trace=self.thermal.run(L,self.y0,keep)
        return s,readings(l,h,float(max(L[2].sum(axis=1))),e),trace,L,z

    def heat_step(self,s,z,a,b):
        L=self.slice(s,a,b)
        return self.thermal.run(L,z)[:4],float(max(L[2].sum(axis=1)))


def snapshot(s,t):
    """Canonical pre-command boundary state, including relative true deadlines."""
    result=[]
    for i in np.flatnonzero((s.stream.release<t-EPS)&(s.end[:,3]>t+EPS)):
        for j in range(4):
            r=s.lane[i,j]
            if r<0 or s.ready[i,j]>=t-EPS or s.end[i,j]<=t+EPS:
                continue
            row=(int(s.stream.kind[i]),int(s.stream.ordinal[i]),int(s.mapped[i]),j,int(r),
                 "running" if s.start[i,j]<t-EPS else "waiting",
                 round(float(s.stream.release[i]-t),9),
                 round(float(s.stream.deadline[i]-t),9),
                 round(float((s.end[i,j] if s.start[i,j]<t-EPS else s.ready[i,j])-t),9))
            result.append(row)
    return sorted(result)


def frequency_at(s,t):
    f=list(s.initial)
    for a,b,r,q in s.switches:
        if b<=t+EPS:
            f[r-1]=q
        if a<t-EPS<b:
            raise ValueError("Registered state cut intersects a switch")
    return tuple(f)
