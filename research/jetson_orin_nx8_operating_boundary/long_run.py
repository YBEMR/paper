"""Long replay with frozen internal networks, shared exact tapes, and reset controls."""
from collections import Counter,defaultdict
from functools import lru_cache
from itertools import product
import json

import numpy as np

from candidates import score_action
from electrics import electric
from electrical import SWITCH_W
from thermal_replay import event_power,make_schedule

from boundary_core import (CENTRAL,FLOWS,LIMITS,Engine,as_power,build,classify,extend,
                           history,linear_result,old_pool,physics,with_history)
from data_boundary import OUT,R,pack,read,save

LONG=R["long"]

@lru_cache(maxsize=40)
def setup(model,sink,pair):
    m=build(.25,0.,sink,"compatible",model)
    e=Engine(m,pair,"fixed",CENTRAL,"equal","zero")
    theta,proof=history(e,pair,"fixed",CENTRAL,"equal",35)
    return m,e,theta,proof

def translate(q,d):
    return {k:(v+d if v is not None and k.endswith("_C") else v) for k,v in q.items()}

def start(e,h,temp,tag):
    theta,record=h
    if tag=="cold":
        return np.full(6,float(temp)),None
    if tag=="idle":
        return e.idle(temp),None
    return theta+(temp-35),translate(record,temp-35)

def mean_trace(e,phases,recipes,entry,temp):
    rate,v,w,m,_,_=e.params
    t=0.
    ends=[]
    theta=entry
    for (counts,s),a in zip(phases,recipes):
        t+=s
        power=score_action(e.el.tasks[1],counts,"fixed",CENTRAL,"equal",a)
        fixed=m[0]@power
        z=w[0]@(theta-temp)-fixed
        time=np.arange(1,s+1,dtype=float)
        trace=(fixed[None,:]+np.exp(-time[:,None]*rate[0])*z[None,:])@v[0].T+temp
        theta=trace[-1]
        ends.append((trace,power,s))
    full=np.vstack([entry,*[q for q,_,_ in ends]])
    peak=full.max(0)
    evalue=sum(float(q.sum()*s) for _,q,s in ends)+.3*float(e.el.base(recipes[-1][:2]).sum())
    return dict(energy_J=evalue,hot_lo_C=max(peak[:3]),hot_hi_C=max(peak[:3]),pcb_lo_C=peak[5],
                pcb_C=peak[5],gpu_peak_C=peak[1],dla_peak_C=peak[2],cpu_peak_C=peak[0],
                final_hot_C=max(theta[:3]),local_gpu_dla_C=abs(peak[1]-peak[2]))

def screen_group(pair,flow,h):
    phases=extend(FLOWS[pair,flow,16],h)
    recipes=old_pool(pair,flow,"fixed")
    assert recipes
    rows=[]
    picks=Counter()
    emins=Counter()
    reserve=Counter()
    for model,sink in product(LONG["models"],R["grid"]["external_K_W"]):
        m,e,theta,hist=setup(model,sink,pair)
        for temp,inlet in product(R["grid"]["ambient_C"],LONG["initial"]):
            init,proof=start(e,(theta,hist),temp,inlet)
            candidates=[]
            for k,seq in recipes.items():
                r=mean_trace(e,phases,seq,init,temp)
                true=with_history(r,proof,"screen")
                candidates.append(dict(candidate=k,**true))
            # Preserve alternatives even when every threshold is slack and both primary roles coincide.
            raw_order=sorted(candidates,key=lambda r:(r["hot_hi_C"],r["energy_J"],r["candidate"]))
            for i,r in enumerate(raw_order[1:4],1):
                reserve[r["candidate"]]+=4-i
            for lim in LIMITS:
                z=classify(candidates,lim)
                emins[z["minimum"]]+=1
                if z["coolest"]:
                    picks[z["coolest"]]+=2
                if z["safe_id"]:
                    picks[z["safe_id"]]+=1
                rows.append(dict(pair=pair,flow=flow,duration_s=h,topology=model,model=m.id,
                    external_K_W=sink,ambient_C=temp,inlet=inlet,stage="screen",**z))
    energy=emins.most_common(1)[0][0]
    order=list(dict.fromkeys([energy,*[k for k,_ in picks.most_common()],*[k for k,_ in reserve.most_common()]]))
    chosen=order[:3]
    return phases,{k:recipes[k] for k in chosen},rows

def fast_intervals(schedule,clocks):
    """Same event union as inherited intervals, without per-timestamp Python vectors."""
    staged,switches,edges,_,_=schedule
    s=np.asarray(staged,dtype=float)
    raw=np.array(s[:,:2],copy=True)
    raw=np.round(raw,12)
    sw=np.asarray(switches,dtype=float).reshape(-1,4)
    switch_times=np.round(sw[:,:2],12)
    stop=edges[-1]+.3
    cuts=np.unique(np.r_[raw.ravel(),switch_times.ravel(),edges,stop])
    assert cuts[-1]==stop
    lo,hi=np.searchsorted(cuts,raw).T
    deltas=np.zeros((len(cuts),7))
    lane=s[:,2].astype(np.int64)
    lane[lane==3]=0
    np.add.at(deltas,(lo,lane),1)
    np.add.at(deltas,(hi,lane),-1)
    for dev in (1,2):
        keep=np.flatnonzero(lane==dev)
        np.add.at(deltas[:,dev+2],lo[keep],s[keep,3])
        np.add.at(deltas[:,dev+2],hi[keep],-s[keep,3])
    controls=[]
    for j,c in enumerate(clocks):
        h=sw[:,2]==j+1
        coords=np.searchsorted(cuts,switch_times[h])
        np.add.at(deltas[:,j+5],coords[:,0],SWITCH_W[j])
        np.add.at(deltas[:,j+5],coords[:,1],-SWITCH_W[j])
        lookup=np.r_[0,[c.index(f) for f in sw[h,3]]]
        controls.append(lookup[np.searchsorted(np.r_[-1.,switch_times[h,0]],cuts,side="right")-1])
    values=np.cumsum(deltas,axis=0)[:-1]
    dt=np.diff(cuts)
    capacity=np.array([2.,1.,1.])
    bad=((values[:,:3]<0)|(values[:,:3]>capacity)).any(1)
    assert np.all(dt[bad]<=1.11e-12)
    values[:,:3]=np.clip(values[:,:3],0,capacity)
    depth=np.ceil(dt/.02).astype(np.int64)
    index=np.repeat(np.arange(len(dt)),depth)
    increments=(np.arange(len(index))-np.r_[0,np.cumsum(depth)[:-1]][index])*(dt/depth)[index]
    starts=cuts[:-1][index]+increments
    ends=cuts[:-1][index]+increments+(dt/depth)[index]
    ends[(np.r_[np.cumsum(depth)-1])]=cuts[1:]
    return np.column_stack([starts,ends,controls[0][index],controls[1][index],values[index]]),int(bad.sum())

def exact_targets(flow,h):
    if flow=="constant_90":
        return list(product(LONG["models"],R["grid"]["external_K_W"]))
    if h in (16,300):
        return list(product(("symmetric","compat_star_top_0.0001"),(.6,2.2)))
    return []

def exact_group(pair,flow,h,phases,recipes):
    targets=exact_targets(flow,h)
    grouped=defaultdict(list)
    tapes=[]
    trace=[]
    reset=[]
    tapes_result=[]
    candidate_results=[]
    if not targets:
        return [],[],[],[],[]
    for id_,seq in recipes.items():
        el=electric(pair,CENTRAL,"fixed")
        s=make_schedule(pair,phases,seq,"fixed")
        slack=s[3]*1000
        tapes.append(dict(pair=pair,flow=flow,duration_s=h,candidate=id_,actions=pack(seq),
                          slack_ms=slack,requests=s[4],timing_legal=slack>=-1e-6,
                          stage_support="scaled_frozen_common"))
        if slack<-1e-6:
            continue
        dat=event_power(fast_intervals(s,el.clocks),el)
        del s
        for model,sink in targets:
            m,e,theta,proof=setup(model,sink,pair)
            for inlet in LONG["initial"]:
                entry,hist=start(e,(theta,proof),35,inlet)
                record,end,log=linear_result(e,dat,entry,35,trace=pair=="MobileNet-SSD" and
                    flow=="constant_90" and h==300 and inlet=="history60" and sink in (.6,1.4,2.2))
                r=with_history(record,hist,"exact")
                rich=dict(r,candidate=id_,slack_ms=slack,inlet_hot_C=max(entry[:3]),final_hot_C=max(end[:3]),
                          final_gpu_C=end[1],final_dla_C=end[2],local_gpu_dla_C=abs(record["gpu_peak_C"]-record["dla_peak_C"]))
                grouped[model,sink,inlet].append(rich)
                if len(log):
                    trace.extend(dict(candidate=id_,pair=pair,duration_s=h,flow=flow,topology=model,
                         sink_K_W=sink,ambient_C=50,inlet=inlet,at_s=t,cpu_C=x[0]+15,gpu_C=x[1]+15,
                         dla_C=x[2]+15,sink_C=x[4]+15,pcb_C=x[5]+15) for t,*x in log)
                if len(phases)==2 and inlet=="history60" and h in (16,300):
                    altered,_,_=linear_result(e,dat,entry,35,reset_at=phases[0][1])
                    reset.append(dict(pair=pair,flow=flow,duration_s=h,topology=model,sink_K_W=sink,
                        candidate=id_,ambient_C=50,same_energy_J=record["energy_J"],
                        inherited_peak_C=record["hot_hi_C"]+15,reset_peak_C=altered["hot_hi_C"]+15,
                        delta_C=record["hot_hi_C"]-altered["hot_hi_C"],slack_ms=slack))
    for (model,sink,inlet),eligible in grouped.items():
        m,_,_,_=setup(model,sink,pair)
        for temp in R["grid"]["ambient_C"]:
            group=[translate(z,temp-35) for z in eligible]
            candidate_results.extend(dict(pair=pair,flow=flow,duration_s=h,topology=model,
                 external_K_W=sink,ambient_C=temp,inlet=inlet,**z) for z in group)
            for lim in LIMITS:
                z=classify(group,lim)
                aux=next(r for r in group if r["candidate"]==z["minimum"])
                rows=dict(pair=pair,flow=flow,duration_s=h,topology=model,model=m.id,
                   external_K_W=sink,ambient_C=temp,inlet=inlet,stage="exact",**z,
                   minimum_performance_peak_C=aux["performance_hot_hi_C"],final_hot_C=aux["final_hot_C"],
                   local_gpu_dla_C=aux["local_gpu_dla_C"],minimum_slack_ms=aux["slack_ms"])
                tapes_result.append(rows)
    return tapes_result,tapes,trace,reset,candidate_results

def group_runner(shard):
    pairs=[x for x in product(LONG["pairs"],LONG["flows"])][shard::6]
    screens=[]
    exact=[]
    plans=[]
    evolution=[]
    controls=[]
    certs=[]
    for pair,flow in pairs:
        for h in LONG["durations_s"]:
            phase,bank,ranking=screen_group(pair,flow,h)
            screens.extend(ranking)
            qual,time,fig,reset,raw=exact_group(pair,flow,h,phase,bank)
            exact.extend(qual)
            plans.extend(time)
            evolution.extend(fig)
            controls.extend(reset)
            certs.extend(raw)
        print("Long shard",shard,pair,flow,"completed",flush=True)
    (OUT/".parts").mkdir(exist_ok=True)
    for name,value in zip(("screen","exact","plans","evolution","reset","certificates"),
                           (screens,exact,plans,evolution,controls,certs)):
        save(f".parts/long_{name}_{shard}.csv.gz",value)

def merge():
    for name in ("screen","exact","plans","evolution","reset","certificates"):
        r=[x for i in range(6) if (OUT/f".parts/long_{name}_{i}.csv.gz").exists()
           for x in read(OUT/f".parts/long_{name}_{i}.csv.gz")]
        save(f"long_{name}.csv.gz",r)
        print("Long",name,len(r),flush=True)
    r=[physics(build(.25,0,sink,"compatible",model)) for model,sink in
       product(LONG["models"],R["grid"]["external_K_W"])]
    save("long_physics.csv",r)

if __name__=="__main__":
    import sys
    if "--merge" in sys.argv:
        merge()
    else:
        group_runner(int(sys.argv[-1]))
