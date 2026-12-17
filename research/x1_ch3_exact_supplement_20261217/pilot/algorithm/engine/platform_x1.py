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
ARCH=ROOT
import numpy as np
from scipy.linalg import expm
from scipy.optimize import linprog
import common as cm
import profile_x1 as px
from benchmark import ref_fast
from joint_plant import JointPlant, set_electrical
from retime import retime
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
    if case.get("ambient_C",35)!=35:
        plant.ambient=plant.K@np.full(8,case["ambient_C"]-35.)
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


from quota import quotas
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
