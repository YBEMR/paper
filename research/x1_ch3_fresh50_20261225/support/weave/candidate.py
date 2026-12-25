"""Interleaving on the existing TC two-class menu. No extra candidates.
The solver must use assignment() for both local replay and stream expansion.
"""
import numpy as np
from local import context, PAIRS, PHASES, CAPS, scan, rows, selected, recipe, retain, exact_menu, x, px, modes as regular
from proposed import single_class_counts

def assignment(jobs,ix,conf):
    # For regular recipes the first phase is strictly less than n1.
    if len(conf)!=8 or conf[4]!=conf[6] or conf[6]==0:
        return regular(jobs,ix,conf)
    g,d,_,q,_,_,a,b=conf
    # b releases per second. Count the a+1 markers no later than each midpoint.
    release=((2*np.arange(b,dtype=np.int64)+1)*10000+2*b-1)//(2*b)
    mid=(release[:-1]+release[1:])//2
    cumulative=np.empty(b+1,dtype=np.int64)
    cumulative[0]=0
    cumulative[1:-1]=1+(a*mid)//10000
    cumulative[b]=q
    devices=np.where(np.diff(cumulative)>0,d,g)
    mask=jobs[:,1]==1
    modes=np.full(len(jobs),g,dtype=np.int64)
    modes[mask]=devices[ix[mask]]
    return modes

def phased(pool,n,g,d,low,high,window):
    a,b=n
    target=a+1
    load=max(a*px.dur[0,g]+(b-target)*px.dur[1,g],target*px.dur[1,d])
    align=low[1]<=target<=high[1] and load<=window
    if align:
        old=min(pool,key=lambda q:abs(q[1]-target))
        pool=sorted((0,target) if q==old else q for q in pool)
    for _,y in pool:
        aligned=align and y==target
        if 0<y<b or not aligned:
            yield (g,d,0,y,0,0,a,b)
        if aligned:
            # phase 1 = a is a reserved code. Always store the actual quota.
            yield (g,d,0,y,a,1,a,b)
        elif 0<y<b:
            yield (g,d,0,y,0,max(b//2,y),a,b)

def menu(n,dl,tail,global_bound=True):
    if len(n)!=2 or min(n)<=0:
        return exact_menu(n,dl,tail)
    ctx=context(n,dl,tail)
    jobs,horizon,ix,entry=ctx
    count=single_class_counts(jobs,px.dur)
    forced=not global_bound or count[0,8:].max()==0
    window=min(int(jobs[-1,2]),horizon)-2-int(jobs[0,4])
    caps=(*CAPS,window) if window>CAPS[-1] else CAPS
    out=[]
    for g,d in PAIRS:
        box=x.deadline_box(jobs,g,d,px.dur)
        if box is None:continue
        low=np.maximum(box[0],np.asarray(n)-count[:,g])
        high=np.minimum(box[1],count[:,d])
        if np.any(low>high):continue
        A,B,keys,nums,prefix=scan(np.asarray(n),g,d,low,high,px.dur,px.inc,np.asarray(caps),3,2)
        bins=[rows(A[i],B[i],keys[i]) for i in range(len(CAPS))]
        load=rows(A[-1],B[-1],keys[-1])
        pool=selected((bins,load,nums,prefix),3,2,CAPS)
        if not pool:continue
        if forced and high[0]==0:
            candidates=phased(pool,n,g,d,low,high,caps[-1])
        else:
            candidates=(recipe(q,n,g,d,p) for q in pool for p in PHASES)
        legal=[]
        for u in candidates:
            mode=assignment(jobs,ix,u)
            if np.any(px.dur[jobs[:,1],mode]>box[2]):continue
            schedule,ok=x.cm.replay(jobs,mode,horizon,entry)
            if ok:legal.append((round(x.ref_fast(jobs,schedule,horizon,entry),10),u,mode.tobytes()))
        out.extend(retain(legal,False,3))
    return tuple(sorted(out))
