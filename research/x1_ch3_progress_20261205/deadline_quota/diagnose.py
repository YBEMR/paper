"""Explain the four-task 18 ms case without generating any additional schedules for selection."""
import itertools
import json
from collections import Counter
from run import HERE, four, x, parent_record
from platform_four import np,px,workload,indices,activate

from failure_certificate import interval_witness

def first_failure(j,mode,H):
    clocks=[0,8];free=[0,0];latest=[None,None];post={}
    for i,(r,k,deadline,pre,ready) in enumerate(j):
        f=int(mode[i]);u=int(f>=8);ticks=int(px.dur[k,f])
        start=max(ready,free[u]+5*(f!=clocks[u]));s0=start
        while start+ticks+2<=deadline and (start+ticks in post or start+ticks+1 in post):start+=1
        end=start+ticks
        if end+2>deadline:
            reason=("individual" if ready+ticks+2>deadline else
                    "device_or_switch" if s0+ticks+2>deadline else "post_overlap")
            return dict(reason=reason,index=i,kind=k,mode=f,release=r,ready=ready,deadline=deadline,
                        earliest_device_start=s0,attempted_start=start,duration=ticks,
                        earliest_post_end=end+2,device_predecessor=latest[u],device_free=free[u])
        post[end]=post[end+1]=i;latest[u]=i;free[u]=end;clocks[u]=f
    return None

def scene_menu(count,dl,tail,enabled):
    n=np.asarray(count)
    j,H=workload([count],1,dl,tail);ix=indices(j)
    totals=Counter();reasons=Counter();first=None
    for g,d in itertools.product(range(8),range(8,12)):
        box=x.deadline_box(j,g,d,px.dur) if enabled else None
        if enabled and box is None:continue
        totals["eligible_pairs"]+=1
        pool=four.integer_pool(count,g,d,None if box is None else box[:2])
        totals["pairs_passing_capacity"]+=bool(pool)
        totals["quota_vectors"]+=len(pool)
        for q in pool:
            for phase in [(0,0,0,0),(1,1,1,1),(0,1,0,1),(1,0,1,0)]:
                rec=(g,d,*q,*(n*np.asarray(phase)//2),*count)
                mode=four.assignment(j,ix,rec)
                if box is not None and np.any(px.dur[j[:,1],mode]>box[2]):
                    totals["phase_excluded"]+=1
                    continue
                totals["replays"]+=1
                p,ok=x.cm.replay(j,mode,H,np.array([0,8]))
                fail=first_failure(j,mode,H)
                assert ok==(fail is None)
                if ok:totals["legal_replays"]+=1
                else:
                    reasons[fail["reason"]]+=1
                    if first is None:first=dict(recipe=rec,**fail)
    return dict(counts=totals,first_failure_reasons=reasons,example=first,
                retained=len(four.menu(count,dl,tail,"E0",enabled)))

def main():
    r=parent_record("four","tight");case=r["case"]
    activate("central")
    j,H=workload(case["counts"],case["scene_s"],180,400)
    assert x.schedule_hash(j)==r["jobs_hash"]
    rows=[]
    for scene,count in enumerate(case["counts"]):
        ids=np.flatnonzero(j[:,0]//(case["scene_s"]*10000)==scene)
        rows.append(dict(scene=scene,counts=count,original=scene_menu(tuple(count),180,400,False),
                  bounded=scene_menu(tuple(count),180,400,True),
                  forced_gpu=interval_witness(j[ids],ids[0],px.dur,0),
                  forced_dla=interval_witness(j[ids],ids[0],px.dur,1)))
    (HERE/"failure_18ms.json").write_text(json.dumps(rows,default=x.cm.serial,indent=2),encoding="utf8")
if __name__=="__main__":main()
