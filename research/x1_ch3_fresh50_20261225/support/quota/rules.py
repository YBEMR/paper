from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from inputs_q import *
import direct as dr
import scoring as s
from scoring import st,x,cm,px,local,np,init,co
from functools import lru_cache
from numba import njit
from time import perf_counter
import os,random,multiprocessing
from fastkernel import scan4
native=st.menu
# name: tighten same-class bounds, bound for minimum-load quotas (0 original/1 extend/2 last energy bin also extended), low-load width, unique, frequency-pair quota
arms={'B':(0,0,0,0,3),'T':(0,1,0,0,3),'C':(1,0,0,0,3),'TC':(1,1,0,0,3),'Last':(1,2,0,0,3),
      'Wide':(0,1,20,0,3),'U':(0,0,0,1,3),'Only6':(0,0,0,0,6),'TC1':(1,1,0,1,1),'TC2':(1,1,0,1,2),
      'TC3':(1,1,0,1,3),'TC6':(1,1,0,1,6),'TC4':(1,1,0,1,4),'Wide0':(0,0,20,0,3)}
@njit
def maxjobs(j,dur):
    K=len(dur);times=np.zeros((K,12),np.int64);sizes=np.zeros((K,12),np.int64)
    for i in range(len(j)):
        c=j[i,1]
        for f in range(12):
            y=max(j[i,4],times[c,f])+dur[c,f]
            if y+2<=j[i,2]:
                times[c,f]=y;sizes[c,f]+=1
    return sizes
def tunedbox(j,n,g,d,old,bnd):
    if bnd is None:return old[0],old[1]
    lo=tuple(max(a,v-int(u))for a,v,u in zip(old[0],n,bnd[:,g]))
    hi=tuple(min(a,int(u))for a,u in zip(old[1],bnd[:,d]))
    return lo,hi
def gen(n,dl,tail,arm,debug=False):
    tighten,extra,wide,uniq,kmax=arms[arm];K=len(n)
    re,rl=(3,2) if K==2 else (1,1)
    if wide:rl=wide
    ctx=local.context(n,dl,tail);j,H,ix,entry=ctx
    phys=min(int(j[-1,2]),H)-2-int(j[0,4])
    bound=max(10000,phys)
    sizes=maxjobs(j,px.dur) if tighten else None
    caps=local.CAPS
    if extra==1 and bound>10000 and K==2:caps=(*caps,bound)
    if extra==2:caps=(*caps[:-1],bound)
    out=[];log=[]
    for g,d in local.PAIRS:
        box=x.deadline_box(j,g,d,px.dur)
        if box is None:continue
        lo,hi=tunedbox(j,n,g,d,box,sizes)
        if any(a>b for a,b in zip(lo,hi)):continue
        if len(caps)==5 and re==rl==1 and K==4:
            idx=scan4
        else:idx=local.scan
        A,B,qs,num,pref=idx(np.asarray(n),g,d,np.asarray(lo),np.asarray(hi),px.dur,px.inc,np.asarray(caps),re,rl)
        # Choose lowest energy per original capacity ceiling, and lowest maximum load.
        bal=local.rows(A[-1],B[-1],qs[-1])
        if idx is scan4 and extra==1 and not bal and bound>10000:
            A1,B1,qs1,_,_=idx(np.asarray(n),g,d,np.asarray(lo),np.asarray(hi),px.dur,px.inc,np.asarray((*caps[:-1],bound)),re,rl)
            bal=local.rows(A1[-1],B1[-1],qs1[-1])
        pool={q for _,_,q in bal[:rl]};energy=[]
        for z,cap in enumerate(caps):
            if extra==1 and cap>10000:continue
            items=local.rows(A[z],B[z],qs[z]);energy=sorted(energy+items)[:re]
            pool.update(q for _,_,q in energy)
        cand=(local.recipe(q,n,g,d,p)for q in sorted(pool)for p in local.PHASES)
        valid=[a for a in (local.replay(u,ctx,box[2])for u in cand)if a is not None]
        retained=local.retain(valid,uniq or K==4,kmax)
        out.extend(retained)
        if debug:
            log.append(dict(g=g,d=d,low=lo,high=hi,physical=phys,
                integer_count=int(sum(num)),n_selected=len(pool),quotas=sorted(pool),n_legal=len(valid),
                legal_quota=sorted({a[1][2:2+K]for a in valid}),n_unique=len(set(a[2]for a in valid)),n_kept=len(retained),
                n_kept_unique=len({local.modes(j,ix,u).tobytes()for u in retained})))
    if debug:return tuple(sorted(out)),log
    return tuple(sorted(out))
@lru_cache(None)
def factory(arm):
    @lru_cache(None)
    def build(n,dl,tail,analytic,electrical):
        return gen(n,dl,tail,arm)
    return build
def solve(c,arm,reuse=None):
    st.menu=native if arm=='B' else factory(arm)
    if reuse:return reuse(c,'R8x4',True)
    return dr.solve(c,'R8x4')
def emit(path,z):s.save(path,z)
