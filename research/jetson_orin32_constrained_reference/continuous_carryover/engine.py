"""Real-time releases, nonpreemptive FIFO ledgers, and clock transitions."""

from dataclasses import dataclass
from pathlib import Path
from collections import defaultdict
import heapq
import json
import sys

import numpy as np
from numba import njit

HERE=Path(__file__).resolve().parent
PARENT=HERE.parent
sys.path[:0]=[str(PARENT),str(PARENT/"power_evidence")]
from power import electrical
from platform32 import EPS, LIMIT, NODE, REG, SERVICE, heat_net, save
from audit import csv_rows

PROTOCOL=json.loads((HERE/"protocol.json").read_text(encoding="utf-8"))
OUT=HERE/"results"
TILE=SERVICE["tile_s"]
GUARD=SERVICE["switch_ms"]/1000
FLOWS=REG["event"]["flows"]
CASES=csv_rows(PARENT/"power_evidence/results/policy_cases.csv")
EPS_T=REG["event"]["temperature_guard_c"]


@dataclass(frozen=True,order=True)
class Action:
    gpu: float
    dla: float
    a: int
    b: int

    @property
    def freq(self):
        return self.gpu,self.dla

    @property
    def text(self):
        return f"{self.gpu:g}/{self.dla:g}:{self.a}/{self.b}"


@dataclass
class Stream:
    release: np.ndarray
    deadline: np.ndarray
    kind: np.ndarray
    load: np.ndarray
    ordinal: np.ndarray
    cohort: np.ndarray
    cut: np.ndarray
    horizon: float
    phase: float


def make_stream(profile, phases):
    spec=PROTOCOL["profiles"][profile]
    phase=float(spec["cut_phase"])
    start=0.
    entries=[]
    for load,seconds in phases:
        assert seconds%TILE==0
        for o in range(int(seconds/TILE)):
            t=start+o*TILE
            for i,n in enumerate((2*REG["loads_a"],2*load)):
                for j in range(n):
                    r=t+GUARD+(j+(.37 if i else 0))*spec["span"]/n
                    cut=phase+(np.floor((r-phase)/TILE)+1)*TILE
                    entries.append((r,r+SERVICE["deadline_ms"][i]/1000,i,load,j,int(round(t/TILE)),cut))
        start+=seconds
    arr=np.array(entries)
    return Stream(arr[:,0],arr[:,1],arr[:,2].astype(np.int64),arr[:,3].astype(np.int64),
                  arr[:,4].astype(np.int64),arr[:,5].astype(np.int64),arr[:,6],start,phase)


def setup(row):
    el=electrical(row["mode"],row["power_family"],row["power"],row["timing"],bool(int(row["fallback"])))
    assert el.alpha==0, "Fast exhaustive certificate is specialized to the four registered alpha=0 cases"
    net=heat_net(row["thermal"],float(row["rpa"]),float(row["ambient_c"]),float(row["c_scale"]))
    return el,net,float(row["bypass"])


def clocks(el):
    return tuple(min(el.op[k]) for k in ("gpu","dla"))


def stages(el,action):
    """Duration, power and physical lane per task class, target and stage index."""
    dt=np.zeros((2,2,4))
    watts=np.zeros((2,2,4))
    lane=np.full((2,2,4),-1,np.int64)
    for k,kind in enumerate("AB"):
        for m,dev in enumerate(("gpu","dla")):
            before,after=el.cpu(kind,dev)
            dt[k,m,0],dt[k,m,3]=before,after
            watts[k,m,0]=watts[k,m,3]=el.power["cpu_each"]
            lane[k,m,0],lane[k,m,3]=0,3
            for j,(idx,length,_) in enumerate(el.main(kind,dev,*action.freq),1):
                dt[k,m,j]=length
                watts[k,m,j]=el.source_power(kind,"gpu" if idx==1 else "dla",action.freq[idx-1])
                lane[k,m,j]=idx
    return dt,watts,lane


def mapping(stream,action,offset=0):
    q=np.where(stream.kind==0,action.a,action.b)
    count=np.where(stream.kind==0,REG["loads_a"],stream.load)
    x=stream.ordinal*q/count+offset
    return (np.floor(x+q/count+1e-12)>np.floor(x+1e-12)).astype(np.int64)


@njit
def _fixed(release,kind,mapped,dt,lane,unavailable):
    heap=[(0.,-1,-1)]
    heapq.heappop(heap)
    for i in range(len(release)):
        heapq.heappush(heap,(release[i],i,0))
    start=np.full((len(release),4),-1.)
    end=start.copy()
    ready=start.copy()
    free=unavailable.copy()
    while len(heap):
        when,i,j=heapq.heappop(heap)
        t,m=kind[i],mapped[i]
        r=lane[t,m,j]
        begin=max(when,free[r])
        finish=begin+dt[t,m,j]
        ready[i,j],start[i,j],end[i,j]=when,begin,finish
        free[r]=finish
        if j<3:
            nex=j+1 if lane[t,m,j+1]>=0 else 3
            heapq.heappush(heap,(finish,i,nex))
    return ready,start,end


@dataclass
class Schedule:
    stream: Stream
    mapped: np.ndarray
    ready: np.ndarray
    start: np.ndarray
    end: np.ndarray
    lane: np.ndarray
    watts: np.ndarray
    switches: list
    initial: tuple


def fixed(stream,el,action,offset=0):
    dt,w,lane=stages(el,action)
    m=mapping(stream,action,offset)
    lo=clocks(el)
    change=np.array([x!=y for x,y in zip(lo,action.freq)])
    ready,start,end=_fixed(stream.release,stream.kind,m,dt,lane,np.r_[0.,GUARD*change,0.])
    switches=[(0.,GUARD,i+1,f) for i,f in enumerate(action.freq) if change[i]]
    return Schedule(stream,m,ready,start,end,lane[stream.kind,m],w[stream.kind,m],switches,lo)


def commands(stream, actions, offset=0):
    """Assign each request using its release-window command and exact cohort rate."""
    edges=np.array([time for time,_ in actions])
    win=np.searchsorted(edges,stream.release,side="right")-1
    assert min(win)>=0
    mapped=np.zeros(len(win),np.int64)
    groups=defaultdict(list)
    for j,k in enumerate(win):
        groups[k,stream.kind[j],stream.load[j]].append(j)
    for (window,kind,rate),ids in groups.items():
        if not kind:
            rate=REG["loads_a"]
        action=actions[window][1][rate if kind else stream.load[ids[0]]]
        quota=(action.b if kind else action.a)
        ratio=quota/rate
        x=np.arange(len(ids))*ratio+offset
        mapped[ids]=np.floor(x+ratio+1e-12)>np.floor(x+1e-12)
    return mapped


def dynamic(stream,el,actions,offset=0):
    """Online FIFO dispatch from a deterministic command sequence.

    At a command boundary queued work is retained. On each accelerator the
    latest clock target is applied at the first idle instant, before further
    dispatch. During a transition the resource cannot dispatch work.
    """
    n=len(stream.release)
    mapped=commands(stream,actions,offset)
    initial=clocks(el)
    q=[[],[],[],[]]
    pending=[(float(time),0,i,0) for i,time in enumerate(stream.release)]
    pending.extend((float(time),1,i,0) for i,(time,_) in enumerate(actions))
    heapq.heapify(pending)
    occupied=[False]*4
    f=list(initial)
    target=list(initial)
    start=np.full((n,4),-1.)
    end=start.copy()
    ready=start.copy()
    watts=np.zeros((n,4))
    lane=np.full((n,4),-1,np.int64)
    detail={}
    switches=[]
    while pending:
        now=pending[0][0]
        while pending and pending[0][0]<=now+1e-12:
            time,event,i,j=heapq.heappop(pending)
            if event==1:
                new=next(iter(actions[i][1].values())).freq
                assert all(a.freq==new for a in actions[i][1].values())
                target[:]=new
                continue
            if event==3:
                occupied[i]=False
                f[i-1]=j
                continue
            k,m=stream.kind[i],mapped[i]
            if event==2:
                occupied[lane[i,j]]=False
                if j==3:
                    continue
                j=j+1 if j==0 or (j==1 and m==1 and el.fallback) else 3
            r=(0,(2 if m else 1),1,3)[j]
            ready[i,j]=time
            heapq.heappush(q[r],(time,i,j))
        for r,queue in enumerate(q):
            if occupied[r]:
                continue
            if r in (1,2) and f[r-1]!=target[r-1]:
                finish=now+GUARD
                heapq.heappush(pending,(finish,3,r,target[r-1]))
                switches.append((now,finish,r,target[r-1]))
                occupied[r]=True
                continue
            if queue:
                when,i,j=heapq.heappop(queue)
                key=tuple(f)
                if key not in detail:
                    detail[key]=stages(el,Action(*key,0,0))
                dt,w,_=detail[key]
                k,m=stream.kind[i],mapped[i]
                finish=now+dt[k,m,j]
                assert now+EPS>=when
                start[i,j],end[i,j],watts[i,j],lane[i,j]=now,finish,w[k,m,j],r
                occupied[r]=True
                heapq.heappush(pending,(finish,2,i,j))
    assert np.all(end[:,-1]>=0)
    return Schedule(stream,mapped,ready,start,end,lane,watts,switches,initial)


def metrics(s,first=0,last=None):
    t=s.stream
    end=s.end[:,3]
    take=t.release>=first-EPS
    if last is not None:
        take &= t.release<last-EPS
    residual=t.deadline[take]-end[take]
    forced=t.cut[take]-end[take]
    crossing=end>t.cut+EPS
    times=np.unique(t.cut[take])
    backlog=[int(np.sum((t.release<e-EPS)&(end>e+EPS))) for e in times]
    waiting=[int(np.sum((s.ready>=0)&(s.ready<e-EPS)&(s.start>=e-EPS))) for e in times]
    in_stage=[int(np.sum((s.start<e-EPS)&(s.end>e+EPS))) for e in times]
    return dict(requests=int(take.sum()),deadline_misses=int(np.sum(residual<-EPS)),
                drain_misses=int(np.sum(forced<-EPS)),minimum_deadline_slack_s=float(min(residual)),
                max_response_s=float(max(end[take]-t.release[take])),crossed=int(np.sum(take&crossing)),
                max_backlog=max(backlog,default=0),max_waiting_stage=max(waiting,default=0),
                max_running_stage=max(in_stage,default=0))


def recurrence(s,first,length):
    """Full phase recurrence of FIFO trace, including neighbouring arrivals."""
    t=s.stream
    # Include jobs released just before the cut, and their full downstream trace.
    left=np.flatnonzero((t.release>=first-.16-EPS)&(t.release<first+length-EPS))
    right=np.flatnonzero((t.release>=first+length-.16-EPS)&(t.release<first+2*length-EPS))
    if len(left)!=len(right) or not np.array_equal(s.mapped[left],s.mapped[right]):
        return False
    if not np.array_equal(s.lane[left],s.lane[right]) or not np.allclose(t.release[left]+length,t.release[right],atol=2e-10,rtol=0):
        return False
    switch_trace=lambda a,b: [(round(t-a,9),round(u-a,9),lane,freq)
                              for t,u,lane,freq in s.switches if t<b-EPS and u>a+EPS]
    if switch_trace(first,first+length)!=switch_trace(first+length,first+2*length):
        return False
    valid=s.lane[left]>=0
    return (np.allclose(s.start[left][valid]+length,s.start[right][valid],atol=2e-10,rtol=0)
            and np.allclose(s.end[left][valid]+length,s.end[right][valid],atol=2e-10,rtol=0)
            and np.allclose(s.ready[left][valid]+length,s.ready[right][valid],atol=2e-10,rtol=0)
            and np.array_equal(s.watts[left],s.watts[right]))


def ledger(s,el,bypass,left,right):
    """Exact transition ledger over the half-open interval, including in-flight work."""
    ix,jx=np.where((s.end>left+1e-12)&(s.start<right-1e-12)&(s.lane>=0))
    node=np.where(s.lane[ix,jx]==3,0,s.lane[ix,jx])
    begin=np.maximum(s.start[ix,jx],left)
    finish=np.minimum(s.end[ix,jx],right)
    events=np.column_stack((np.r_[begin,finish],np.r_[node,node],np.r_[s.watts[ix,jx],-s.watts[ix,jx]]))
    ticks=[left,right]
    clk=list(s.initial)
    edits=[]
    for t,u,r,f in s.switches:
        if t<=left+1e-12:
            clk[r-1]=f
        if u>left+1e-12 and t<right-1e-12:
            start=min(right,max(left,t))
            stop=min(right,u)
            extra=SERVICE["switch_extra_w"][r-1]
            edits.extend(((start,r,extra),(stop,r,-extra)))
        if left+1e-12<t<right-1e-12:
            ticks.append(t)
    if edits:
        events=np.vstack((events,np.array(edits)))
    ticks=np.unique(np.round(np.r_[ticks,events[:,0]],11))
    delta=np.zeros((len(ticks),6))
    pos=np.searchsorted(ticks,np.round(events[:,0],11))
    np.add.at(delta,(pos,events[:,1].astype(int)),events[:,2])
    q=np.cumsum(delta,axis=0)
    base=el.base_w(*clk,bypass)
    q+=base
    running=list(clk)
    for t,_,r,f in s.switches:
        if left+1e-12<t<right-1e-12:
            index=np.searchsorted(ticks,np.round(t,11))
            before=el.idle(("gpu","dla")[r-1],running[r-1])
            q[index:,r]+=el.idle(("gpu","dla")[r-1],f)-before
            running[r-1]=f
    assert np.min(q)>-1e-8
    return ticks[:-1],ticks[1:],np.maximum(q[:-1],0.)
