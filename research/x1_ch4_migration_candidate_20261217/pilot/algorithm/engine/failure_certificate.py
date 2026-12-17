"""Necessary device-demand certificate. All times use 0.1 ms ticks."""
from platform_four import np

def interval_witness(j,offset,duration,u):
    fastest=duration[:,:8].min(axis=1) if u==0 else duration[:,8:].min(axis=1)
    other=duration[:,8:].min(axis=1) if u==0 else duration[:,:8].min(axis=1)
    room=j[:,2]-j[:,4]-2
    ids=np.flatnonzero(other[j[:,1]]>room)
    # All requests share a relative deadline and pre-completions preserve release order.
    # Compare the mandatory work of each consecutive group to its common containing interval.
    end=j[ids,2]-2
    prefix=np.r_[0,np.cumsum(fastest[j[ids,1]])]
    witness=None
    for a,i in enumerate(ids):
        length=end[a:]-j[i,4]
        demand=prefix[a+1:]-prefix[a]
        bad=np.flatnonzero(demand>length)
        if not len(bad):continue
        b=a+bad[0]
        tasks=[dict(index=int(k+offset),kind=int(j[k,1]),release_tick=int(j[k,0]),
                    cpu_ready_tick=int(j[k,4]),deadline_tick=int(j[k,2]),
                    fastest_required_device_ticks=int(fastest[j[k,1]]),
                    other_device_min_ticks=int(other[j[k,1]])) for k in ids[a:b+1]]
        witness=dict(start=int(j[i,4]),end=int(end[b]),demand=int(demand[bad[0]]),
                     capacity=int(length[bad[0]]),tasks=tasks)
        break
    return dict(mandatory_jobs=len(ids),first_overloaded_interval=witness)

def explain(j,durations):
    for device,name in enumerate(("GPU","DLA")):
        result=interval_witness(j,0,durations,device)
        if result["first_overloaded_interval"] is not None:
            return dict(status="proven_infeasible",device=name,**result)
    return dict(status="no_overload_witness")
