"""Only the suggested change to local.exact_menu. All times are 0.1 ms ticks.
Import after loading the original engine. The four-class routine is unchanged.
"""
import numpy as np
from numba import njit
from local import context, PAIRS, PHASES, CAPS, scan, rows, selected, recipe, replay, retain, exact_menu, x, px

@njit
def single_class_counts(jobs, duration):
    end=np.zeros_like(duration)
    count=np.zeros_like(duration)
    for row in jobs:
        k=row[1]
        for f in range(duration.shape[1]):
            finish=max(row[4],end[k,f])+duration[k,f]
            if finish+2 <= row[2]:
                count[k,f]+=1
                end[k,f]=finish
    return count

def candidate_menu(n,dl,tail):
    if len(n)!=2 or not sum(n):
        return exact_menu(n,dl,tail)
    ctx=context(n,dl,tail)
    jobs,horizon=ctx[:2]
    count=single_class_counts(jobs,px.dur)
    # The extra interval is for the load minimum only. No extra energy slots.
    window=min(int(jobs[-1,2]),horizon)-2-int(jobs[0,4])
    caps=(*CAPS,window) if window>CAPS[-1] else CAPS
    out=[]
    for g,d in PAIRS:
        box=x.deadline_box(jobs,g,d,px.dur)
        if box is None:
            continue
        low=np.maximum(box[0],np.asarray(n)-count[:,g])
        high=np.minimum(box[1],count[:,d])
        if np.any(low>high):
            continue
        A,B,keys,nums,prefix=scan(np.asarray(n),g,d,low,high,px.dur,px.inc,np.asarray(caps),3,2)
        bins=[rows(A[i],B[i],keys[i]) for i in range(len(CAPS))]
        load=rows(A[-1],B[-1],keys[-1])
        pool=selected((bins,load,nums,prefix),3,2,CAPS)
        candidates=(recipe(q,n,g,d,p) for q in pool for p in PHASES)
        legal=[v for v in (replay(u,ctx,box[2]) for u in candidates) if v is not None]
        out.extend(retain(legal,False,3))
    return tuple(sorted(out))
