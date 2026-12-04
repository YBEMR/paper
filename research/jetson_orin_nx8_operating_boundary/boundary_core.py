"""Frozen electrical and scheduling adapters, plus certified boundary metrics."""
from dataclasses import dataclass, replace
from functools import lru_cache
import json

import numpy as np
from numba import njit

from candidates import action,contexts,score_action
from continuous import Study,unpack
from electrics import electric
from models import modes
from physics_scan import TARGET,branch,catalog,pair_halves,port_response
from thermal_replay import Replay,event_power,integrate,intervals,make_schedule

from data_boundary import PRE,R,pack,read

PAIR="MobileNet-SSD"
FLOW="load_40_78"
CENTRAL="jpe_central"
PCB=R["grid"]["pcb_C"]
LIMITS=tuple(R["grid"]["budget_C"])
FLOWS=contexts()

@lru_cache(maxsize=1)
def parent():
    return Study()

@lru_cache(maxsize=1)
def existing_models():
    return catalog()[0]

@dataclass(frozen=True)
class Model:
    id: str
    topology: str
    route: str
    external: float
    fraction: float
    response: float
    net: object
    edges: object

@lru_cache(maxsize=None)
def base_star(response,route):
    ctx=existing_models()
    base=f"dla{response:g}_t0.55"+("_compat" if route=="compatible" else "")
    return ctx[base] if base in ctx else branch(base,(.25,.25,response),.55,route)

def build(response,frac,sink,route="open",topology=None):
    record=existing_models()[topology] if topology else base_star(response,route)
    n,e,actual,_,_=record
    assert actual==route
    if topology:
        z=np.linalg.inv(n.g)
        response=float(z[2,2]-z[2,1])
    g=n.g.copy()
    g[n.top,n.top]+=1/sink-1/n.external
    q=n.injection.copy()
    q[:,3]=[0.,0.,.65*frac,.65*(1-frac),0.,.35]
    assert np.allclose(q.sum(0),1) and q.min()>=0
    assert min(n.c)>0 and np.allclose(g,g.T) and min(np.linalg.eigvalsh(g))>0
    assert g.sum(0).min()>-1e-10 and np.linalg.inv(g).min()>=-1e-10
    name=f"{topology or route}_R{response:.10g}_L{frac:.6g}_E{sink:.6g}"
    return Model(name,topology or "star",route,sink,frac,response,
                 replace(n,name=name,g=g,injection=q,external=sink),e)

def coefficients(name):
    return R["grid"]["strata"][name]

class Engine(Replay):
    """Inherit integration, retaining the new prescribed background column."""
    def __init__(self,model,pair,permission,profile,gamma,feedback):
        e=electric(pair,profile,permission,gamma)
        super().__init__(model.net,e,feedback,"original")
        self.net=model.net
        lam,back,front,_,bias,slope=self.params
        m=np.ascontiguousarray(np.array([(f/self.net.c)@self.net.injection/d[:,None]
            for f,d in zip(front,lam)]))
        self.params=(lam,back,front,m,bias,slope)

def physics(model):
    n=model.net
    y=np.linalg.inv(n.g)
    top=port_response(model.edges,n.top)
    board=port_response(model.edges,n.board)
    t=pair_halves(n)
    e=Engine(model,PAIR,"fixed",CENTRAL,"equal","freq")
    idle=e.idle(50)
    m=dict(model=model.id,topology=model.topology,route=model.route,dla_K_W=model.response,
           local_fraction=model.fraction,external_K_W=model.external,top_peak_K_W=top[0],
           top_mean_K_W=top[1],board_peak_K_W=board[0],board_mean_K_W=board[1],
           top_absolute_deviation=abs(top[0]-TARGET[0]),
           board_absolute_deviation=abs(board[0]-TARGET[1]),
           top_ratio=top[0]/TARGET[0],board_ratio=board[0]/TARGET[1],
           GPU_self=y[1,1],DLA_self=y[2,2],GPU_from_DLA=y[1,2],DLA_from_GPU=y[2,1],
           GPU_transfer=y[1,1]-y[1,2],DLA_transfer=y[2,2]-y[2,1],
           GPU_half_s=t[0],DLA_half_s=t[1],idle_gpu_50_C=idle[1],idle_dla_50_C=idle[2],
           idle_pcb_50_C=idle[5],common_W=float(e.el.model.background),
           dla_background_W=float(e.el.model.background)*.65*model.fraction,
           min_closed_K=float(min(np.linalg.eigvalsh(n.matrix(b)).min() for b in e.params[-1])),
           C=pack(n.c.tolist()),G=pack(n.g.tolist()),injection=pack(n.injection.tolist()))
    if n.name.startswith("compat") or model.route=="compatible":
        assert abs(m["top_absolute_deviation"])<2e-6 and abs(m["board_absolute_deviation"])<2e-6
    return m

def extend(phases,h):
    if len(phases)==1:
        return ((phases[0][0],h),)
    assert len(phases)==2 and h%2==0
    return tuple((r,h//2) for r,_ in phases)

@lru_cache(maxsize=32)
def make_tape(pair,permission,phases,seq):
    schedule=make_schedule(pair,phases,seq,permission)
    if schedule[3]<-1e-9:
        return None,schedule[3]
    clk=electric(pair,CENTRAL,permission).clocks
    return intervals(schedule,clk),schedule[3]

@lru_cache(maxsize=45)
def tape_power(pair,permission,phases,seq,profile=CENTRAL,gamma="equal"):
    tape,slack=make_tape(pair,permission,phases,seq)
    if tape is None:
        return None,slack
    return event_power(tape,electric(pair,profile,permission,gamma)),slack

@lru_cache(maxsize=30)
def history_power(pair,permission,profile,gamma):
    data,_,_,_=parent().history_events(pair,permission)
    return event_power(data,electric(pair,profile,permission,gamma))

def compress_mean(data):
    a,b,k,q,*_=data
    t=np.r_[0.,b]
    sources=np.column_stack([q,np.eye(3)[k]])
    table=np.vstack([np.zeros(sources.shape[1]),np.cumsum((b-a)[:,None]*sources,axis=0)])
    edges=np.r_[np.arange(0,int(np.floor(b[-1]))+1,dtype=float),b[-1]]
    edges=np.unique(edges)
    cumul=np.stack([np.interp(edges,t,table[:,i]) for i in range(sources.shape[1])],axis=1)
    diff=np.diff(cumul,axis=0)
    return (edges[:-1],edges[1:],diff[:,4:].argmax(1),diff[:,:4]/np.diff(edges)[:,None])

def as_power(a,b,k,q):
    dt=b-a
    return (np.ascontiguousarray(a),np.ascontiguousarray(b),np.ascontiguousarray(k,dtype=np.int64),
            np.ascontiguousarray(q),dt@q,np.zeros(3),np.zeros(3),0)

@lru_cache(maxsize=24)
def history_mean(pair,permission,profile,gamma):
    return as_power(*compress_mean(history_power(pair,permission,profile,gamma)))

def screen_result(engine,data,entry,ambient):
    a,b,k,q,*_=data
    lo,_,last,energy,balance,*_=integrate(a,b,k,q,entry,float(ambient),*engine.params,
                                         engine.net.c,engine.net.g.sum(0),False)
    assert abs(balance)<3e-6
    return dict(energy_J=energy,hot_lo_C=max(lo[:3]),hot_hi_C=max(lo[:3]),pcb_lo_C=lo[5],pcb_C=lo[5],
                gpu_peak_C=lo[1],dla_peak_C=lo[2],cpu_peak_C=lo[0],balance_J=balance),last,None

@njit(cache=False)
def linear(a,b,q,entry,ambient,rate,back,front,matrix,c,g_env,reset_at,trace):
    modes0=front@(entry-ambient)
    prev=entry-ambient
    hi=prev.copy()
    lo=prev.copy()
    acc=np.zeros(6)
    voltage=np.empty(6)
    curvature=np.empty(6)
    node=np.empty(6)
    stored=0.
    sample=np.empty((int(b[-1])+3,7)) if trace else np.empty((0,7))
    counter=0
    if trace:
        sample[0,0]=0.
        sample[0,1:]=entry
        counter=1
    for j in range(len(a)):
        dt=b[j]-a[j]
        if j>0 and reset_at>0 and a[j-1]<reset_at-1e-10 and abs(a[j]-reset_at)<1e-10:
            modes0=front@(entry-ambient)
            prev=entry-ambient
        for m in range(6):
            p=0.
            for k in range(4):
                p+=matrix[m,k]*q[j,k]
            amp=modes0[m]-p
            change=-np.expm1(-dt*rate[m])
            modes0[m]-=amp*change
            voltage[m]=modes0[m]
            acc[m]+=p*dt+amp*change/rate[m]
            curvature[m]=abs(amp)*rate[m]*rate[m]
        for i in range(6):
            z=curv=0.
            for m in range(6):
                z+=back[i,m]*voltage[m]
                curv+=abs(back[i,m])*curvature[m]
            node[i]=z
            obs=max(prev[i],z)
            lo[i]=max(lo[i],obs)
            hi[i]=max(hi[i],obs+curv*dt*dt/8)
            stored+=c[i]*(z-prev[i])
            prev[i]=z
        if trace and (int(b[j]+1e-10)>int(a[j]+1e-10) or j==len(a)-1):
            sample[counter,0]=b[j]
            sample[counter,1:]=node+ambient
            counter+=1
    return lo+ambient,hi+ambient,node+ambient,(g_env@back)@acc,stored,sample[:counter]

def linear_result(engine,data,entry,ambient,reset_at=0.,trace=False):
    a,b,_,q,total,*_=data
    lam,v,w,mat,_,slope=engine.params
    assert not np.any(slope)
    lo,hi,last,removed,stored,log=linear(a,b,q,entry,float(ambient),lam[0],v[0],w[0],mat[0],
                                               engine.net.c,engine.net.g.sum(0),float(reset_at),trace)
    total_energy=float(total.sum())
    res=total_energy-removed-stored
    assert abs(res)<3e-6,(res,engine.net.name)
    return dict(energy_J=total_energy,hot_lo_C=max(lo[:3]),hot_hi_C=max(hi[:3]),pcb_lo_C=lo[5],pcb_C=hi[5],
                gpu_peak_C=hi[1],dla_peak_C=hi[2],cpu_peak_C=hi[0],balance_J=res),last,log

def history(engine,pair,permission,profile,gamma,ambient,screen=False):
    if screen:
        q=history_mean(pair,permission,profile,gamma)
        rec,x,_=screen_result(engine,q,engine.idle(ambient),ambient)
    elif engine.feedback=="zero":
        q=history_power(pair,permission,profile,gamma)
        rec,x,_=linear_result(engine,q,engine.idle(ambient),ambient)
    else:
        q=history_power(pair,permission,profile,gamma)
        rec,x,_=engine.result(q,engine.idle(ambient),ambient)
    return x,rec

def with_history(r,h,mode):
    out=dict(r,performance_hot_hi_C=r["hot_hi_C"],history_peak_C=None,
             history_hot_lo_C=None,history_pcb_hi_C=None,history_pcb_lo_C=None)
    if h is not None:
        hi,lo=("hot_lo_C","pcb_lo_C") if mode=="screen" else ("hot_hi_C","pcb_C")
        out.update(history_peak_C=h[hi],history_hot_lo_C=h["hot_lo_C"],
                   history_pcb_hi_C=h[lo],history_pcb_lo_C=h["pcb_lo_C"])
        for k,s in (("hot_lo_C","hot_lo_C"),("hot_hi_C",hi),("pcb_C",lo),("pcb_lo_C","pcb_lo_C")):
            out[k]=max(out[k],h[s])
    return out

def classify(rows,limit):
    epsilon=R["tie_J"]
    value=min(r["energy_J"] for r in rows)
    tied=[r for r in rows if r["energy_J"]<=value+epsilon]
    eligible=[r for r in rows if r["pcb_C"]<=PCB]
    safe=[r for r in eligible if r["hot_hi_C"]<=limit]
    hot=lambda r:r["hot_lo_C"]>limit or r["pcb_lo_C"]>PCB
    if all(hot(r) for r in rows):
        state="III"
    elif any(x["pcb_C"]<=PCB and x["hot_hi_C"]<=limit for x in tied):
        state="I"
    elif safe and all(hot(r) for r in tied):
        state="II"
    else:
        state="U"
    lower=min((r["hot_hi_C"] for r in eligible),default=None)
    possible=[r for r in tied if r["pcb_lo_C"]<=PCB]
    upper=min(r["hot_lo_C"] for r in possible) if possible else None
    width=max(0.,upper-lower) if upper is not None and lower is not None else None
    best=min(tied,key=lambda r:(r["hot_hi_C"],r["pcb_C"],r["candidate"]))
    coolest=min(eligible,key=lambda r:(r["hot_hi_C"],r["energy_J"],r["candidate"])) if eligible else None
    substitute=min(safe,key=lambda r:(r["energy_J"],r["hot_hi_C"],r["candidate"])) if safe else None
    memo=dict(limit_C=limit,state=state,candidates=len(rows),ties=len(tied),safe_n=len(safe),
         board_eligible=len(eligible),minimum=best["candidate"],min_energy_J=value,
         minimum_hot_lo_C=min(r["hot_lo_C"] for r in tied),minimum_hot_hi_C=best["hot_hi_C"],
         coolest=coolest["candidate"] if coolest else None,
         safe_id=substitute["candidate"] if substitute else None,safe_energy_J=substitute["energy_J"] if substitute else None,
         safe_peak_C=substitute["hot_hi_C"] if substitute else None,budget_from_C=lower,budget_to_C=upper,width_C=width,
         history_peak_C=best.get("history_peak_C"),history_pcb_hi_C=best.get("history_pcb_hi_C"),
         history_legal=best.get("history_peak_C") is None or (best["history_peak_C"]<=limit and best["history_pcb_hi_C"]<=PCB))
    return memo

@lru_cache(maxsize=1)
def frozen_recipes():
    return read(PRE/"results/new_candidates.csv.gz")

def old_pool(pair,flow,permission):
    rows=[r for r in frozen_recipes() if (r["pair"],r["flow"],r["s"],r["permission"])==
          (pair,flow,"16",permission) and r["common"]=="True"]
    return {r["id"]:unpack(r)[1] for r in rows}
