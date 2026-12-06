"""Fixed X1 runtime and two-class quota construction for unequal arrival rates."""
import os
for key in ("OPENBLAS_NUM_THREADS","MKL_NUM_THREADS","OMP_NUM_THREADS","NUMBA_NUM_THREADS"):
    os.environ[key]="1"
import hashlib
import itertools
import json
import sys
from functools import lru_cache
from pathlib import Path

ROOT=Path(__file__).resolve().parent
ARCH=ROOT.parent/"X1_all_experiment_archives_20261205"/"X1_ch3_joint_mapping_diagnostic"
sys.path.insert(0,str(ARCH))
import numpy as np
from scipy.linalg import expm
from scipy.optimize import linprog
import common as cm
import profile_x1 as px
from benchmark import ref_fast
from joint_plant import JointPlant, set_electrical
from retime import retime
from run_adapt import dispatch,local_lft
REG=json.loads((ROOT/"registration.json").read_text())
VAR={v["name"]:v for v in json.loads((ARCH/"variants.json").read_text())}
CAP=REG["capacities_ticks"]

def jobs(counts,seconds):
    rows=[]
    for scene,rates in enumerate(counts):
        for k,rate in enumerate(rates):
            # ceil((i + phase) * 10000 / rate) using integer arithmetic
            rows.extend((scene*seconds*10000+((2*i+k)*10000+2*rate-1)//(2*rate),k)
                        for i in range(rate*seconds))
    free=0
    out=[]
    for rel,k in sorted(rows):
        pre=max(rel,free)
        free=pre+3
        out.append([rel,k,rel+350,pre,free])
    return np.array(out,dtype=np.int64),len(counts)*seconds*10000+350

def plant_entry(case):
    v=VAR[case["plant"]]
    set_electrical(v)
    plant=JointPlant(v)
    cm.matrices=px.matrices=plant.mat
    period=case["history_period"]
    if period is None:
        entry=np.array([0,8])
        ini=plant.idle(entry)
        return plant,entry,ini,{"safe":True,"entry_peak":35+max(ini[px.obs]),"duration_s":0}
    entry=np.array(cm.old["pair"])
    j=np.array(cm.old["history_jobs"])
    p=np.zeros((len(j),3),np.int64)
    for i,u,f,s,e,*_ in cm.old["history_plan"]:
        p[i]=[f,s,e]
    cm.validate(j,p,period,entry)
    assert all(p[np.where((p[:,0]>=8)==bool(u))[0][np.argmax(p[(p[:,0]>=8)==bool(u),2])],0]==entry[u] for u in range(2))
    h=plant.history(j,p,period,6000000//period)
    return plant,entry,np.array(h["entry"]),h

def schedule_hash(p):
    return hashlib.sha256(p.astype("<i8").tobytes()).hexdigest()

def deadline_box(j, g, d, durations):
    """Necessary DLA-count bounds for a one-second quota template, on the X1 tick grid."""
    kinds = j[:, 1]
    available = j[:, 2] - j[:, 4] - 2  # absolute deadline minus CPU-ready time and immediate post
    gpu_ok = durations[kinds, g] <= available
    dla_ok = durations[kinds, d] <= available
    if not np.all(gpu_ok | dla_ok):
        return None
    classes = len(durations)
    lower = np.bincount(kinds[~gpu_ok], minlength=classes)
    upper = np.bincount(kinds[dla_ok], minlength=classes)
    return tuple(lower), tuple(upper), available


def quotas(count,g,d,analytic,bounds=None,capacities=None,endpoints=False):
    a,b=count
    low,high=bounds if bounds is not None else ((0,0),(a,b))
    x=np.arange(low[0],high[0]+1,dtype=int)[:,None]
    G0=(a-x)*px.dur[0,g]+b*px.dur[1,g]
    D0=x*px.dur[0,d]
    answer=set()
    for cap in (CAP if capacities is None else capacities):
        if analytic:
            lo=np.maximum(low[1],(G0-cap+px.dur[1,g]-1)//px.dur[1,g])
            hi=np.minimum(high[1],(cap-D0)//px.dur[1,d])
            mid=np.clip((G0-D0)//(px.dur[1,g]+px.dur[1,d]),lo,hi)
            y=np.concatenate([lo,lo+1,lo+2,hi,hi-1,hi-2,mid-1,mid,mid+1,mid+2],axis=1)
        else:
            values=np.arange(low[1],high[1]+1,dtype=int)
            y=np.broadcast_to(values,(len(x),len(values)))
        G=G0-y*px.dur[1,g]
        D=D0+y*px.dur[1,d]
        load=np.maximum(G,D)
        ok=(load<=cap)&(y>=low[1])&(y<=high[1])
        X,Y=np.broadcast_to(x,y.shape)[ok],y[ok]
        if not len(X):continue
        xy=np.unique(np.stack((X,Y),axis=1),axis=0)
        X,Y=xy.T
        L=np.maximum((a-X)*px.dur[0,g]+(b-Y)*px.dur[1,g],X*px.dur[0,d]+Y*px.dur[1,d])
        E=(a-X)*px.inc[0,g]+(b-Y)*px.inc[1,g]+X*px.inc[0,d]+Y*px.inc[1,d]
        energy_order=np.lexsort((Y,X,L,E))
        load_order=np.lexsort((Y,X,E,L))
        selected=(energy_order[0],load_order[0]) if endpoints else (*energy_order[:3],*load_order[:2])
        for ix in selected:
            answer.add((int(X[ix]),int(Y[ix])))
    return answer

def release_index(j):
    ix=np.empty(len(j),int)
    for k in (0,1):
        mask=j[:,1]==k
        secs=j[mask,0]//10000
        _,counts=np.unique(secs,return_counts=True)
        ix[mask]=np.arange(mask.sum())-np.repeat(np.cumsum(counts)-counts,counts)
    return ix

def assignment(j,ix,q):
    g,d,x,y,ph0,ph1,a,b=q
    k=j[:,1]
    quota=np.where(k==0,x,y)
    shift=np.where(k==0,ph0,ph1)
    n=np.where(k==0,a,b)
    return np.where(((ix+1)*quota+shift)//n>(ix*quota+shift)//n,d,g)

@lru_cache(None)
def menu(count,analytic):
    # All registered plants have identical E0 electrical, timing and quota inputs.
    a,b=count
    j,H=jobs([count],1)
    ix=release_index(j)
    entry=np.array([0,8])
    out=[]
    for g,d in itertools.product(range(8),range(8,12)):
        legal=[]
        for x,y in sorted(quotas(count,g,d,analytic)):
            for s,t in [(0,0),(a//2,b//2),(0,b//2),(a//2,0)]:
                q=(g,d,x,y,s,t,a,b)
                p,ok=cm.replay(j,assignment(j,ix,q),H,entry)
                if ok:legal.append((round(ref_fast(j,p,H,entry),10),q))
        out.extend(q for _,q in sorted(legal)[:REG["menu_per_pair"]])
    return tuple(sorted(out))

def average(q):
    g,d,x,y,_,_,a,b=q
    p=np.array([.6+(a+b)*.00056,px.idle[g],px.idle[d],.3,.85,0,0,0])
    slope=np.array([.004,px.ib[g],px.ib[d],0,0,0,0,0])
    for k,(gpu,dla) in enumerate([(a-x,x),(b-y,y)]):
        for u,(f,n) in enumerate([(g,gpu),(d,dla)],1):
            share=n*px.dur[k,f]/10000
            p[u]+=share*px.act[k,f]
            slope[u]+=share*(px.bs[k,f]-px.ib[f])
    return p,slope

def relax(case,plant,entry,ini,H):
    # Comparison system with minimum idle clocks and no activity is a
    # componentwise lower temperature trajectory (positive RC system).
    low=np.array([0,8])
    floor=plant.idle(low)
    assert np.min(ini-floor)>-1e-8
    p=np.array([.6,px.idle[0],px.idle[8],.3,.85,0,0,0])
    b=np.array([.004,px.ib[0],px.ib[8],0,0,0,0,0])
    M=plant.mat(case["plant"],tuple(p),tuple(b),H)[0]
    base=(M@np.r_[ini,1.,0.])[9]
    dev=np.repeat([1,2],[8,4])
    dur=px.dur/10000
    lo=np.repeat(low,[8,4])
    cost=dur*(px.act+px.idle-px.idle[lo]+plant.beta*(px.bs-px.ib[lo])*floor[dev])
    duration=case["scene_s"]
    cap=duration+.035
    eq=np.repeat(np.eye(2),12,axis=1)
    A=np.array([(dur*(dev==u)).ravel() for u in [1,2]])
    bound=base
    for counts in case["counts"]:
        n=np.array(counts)*duration
        res=linprog(cost.ravel(),A_ub=A,b_ub=[cap,cap],A_eq=eq,b_eq=n,bounds=(0,None),method="highs")
        if not res.success: raise RuntimeError(res.message)
        prices=np.maximum(0,-res.ineqlin.marginals)
        reduced=(cost.ravel()+prices@A).reshape(2,12)
        bound+=n@reduced.min(axis=1)-cap*prices.sum()+sum(n)*.00056
    return float(bound-1e-7)
