"""Use continuous absolute schedules for warm starts and accumulated thermal state."""
from functools import lru_cache
from itertools import product

import numpy as np

from dataclasses import replace

from network import HERE, OUT, REG, MODE, Plant, catalog
from replay_study import attach, chop, electrical, plain_ledger
from cross_validation import Replay, csv_rows, decode, read, save
from thermal import verify_schedule


@lru_cache(None)
def workload(flow, entry):
    base, _, all_phases=electrical()
    phases=all_phases[flow]
    stock=[r for r in csv_rows(OUT/"candidate_pool.csv.gz")
           if r["flow"]==flow and r["pool"]=="free" and r["timing_legal"]=="True"]
    options=[]
    for row in stock:
        replay=Replay(base,phases)
        seq=decode(row["recipe"])
        plan=replay.make(seq)
        a,b,p,_=plain_ledger(replay,plan,0,replay.horizon+replay.tail)
        options.append((float((b-a)@p.sum(1)),row["candidate"],seq))
    _,candidate,seq=min(options)
    histories=read(HERE.parent/"jetson_task_thermal_cross_validation/results/histories.json")
    prefix, preplan, offset=(),(),0
    if entry!="cold":
        hist=next(r for r in histories if
                  (r["pair"],r["power_family"],r["mode"],r["rpa"],r["heat_model"],r["entry"])==
                  (REG["profile"],"uniform",MODE,"1","frozen",entry))
        offset=hist["duration_s"]
        prefix=((*hist["rates"],offset),)
        preplan=decode(hist["action"])*offset
    cycle=sum(t for _,_,t in phases)
    return candidate, prefix, preplan, offset, cycle, phases, seq


@lru_cache(None)
def run_ledger(flow, entry, length):
    base, _, _=electrical()
    candidate,prefix,preplan,offset,cycle,phases,seq=workload(flow,entry)
    count,tail=divmod(length,cycle)
    partial=[]
    for a,b,duration in phases:
        if not tail:
            break
        use=min(tail,duration)
        partial.append((a,b,use))
        tail-=use
    remainder=length-count*cycle
    target=phases*count+tuple(partial)
    replay=Replay(base,prefix+target)
    plan=replay.make(preplan+seq*count+seq[:remainder])
    slack=float(verify_schedule(plan,deadline_relevant=False))
    deadline=plan.stream.deadline-plan.end[:,3]
    history=plan.stream.release<offset
    hist_slack=float(deadline[history].min()) if offset else None
    target_slack=float(deadline[~history].min())
    ledger=plain_ledger(replay,plan,0,replay.horizon+replay.tail)
    seams=np.r_[0,np.cumsum([x[-1] for x in target])]+offset
    return candidate, ledger, offset, seams, slack, hist_slack, target_slack


def value(row, lo, points, meta):
    out=meta|row
    out.update(gpu_end_C=float(points[1]), dla_end_C=float(points[2]),
               cpu_end_C=float(points[0]), compute_peak_lb_C=float(max(lo[:3])))
    return out


def simulate(plant, raw, offset, seams, presentation):
    ledger=attach(plant.setting,raw)
    last=ledger[1][-1]
    if offset:
        y0,hist,_,_,_=plant.qualify(chop(ledger,0,offset))
    else:
        y0,hist=plant.initial,{}
    y, continuous, lo, hi, waves=plant.qualify(chop(ledger,offset,last),y0,trace=presentation)
    yreset=y0.copy()
    loreset=y0.copy()
    hireset=y0.copy()
    energy=tlo=thi=plo=phi=balance=0.
    for l,r in zip(seams[:-1], np.r_[seams[1:-1],last]):
        end, row, low, high, _=plant.calc(chop(ledger,l,r),yreset)
        loreset,hireset=np.maximum(loreset,low),np.maximum(hireset,high)
        energy+=row["energy_j"]
        balance+=row["balance_j"]
        tlo=max(tlo,row["ttp_lo_c"])
        thi=max(thi,row["ttp_hi_c"])
        plo=max(plo,row["power_lo_w"])
        phi=max(phi,row["power_hi_w"])
        yreset=plant.initial
    plate=plant.setting.plate is not None
    reset=plant.readings(loreset,hireset,plo,phi,tlo if plate else np.nan,thi if plate else np.nan)
    reset.update(energy_j=energy,balance_j=balance)
    return y,lo,continuous,end,loreset,reset,hist,y0,waves


def run():
    nets,_=catalog()
    base,_,_=electrical()
    subset=[x for x in (*REG["selection"]["anchored"],"small","merged") if x in nets]
    contexts=[]
    wave_rows=[]
    entries=("cold","frozen_high_pressure","common_low_pressure")
    for name, ambient, flow, entry, length in product(subset,REG["ambient_C"],REG["long_flows"],
                                                         entries,REG["long_s"]):
        net=nets[name]
        candidate, ledger, offset, seams, slack, hist_slack, target_slack=run_ledger(flow,entry,length)
        for cooling in ("native","weak_external"):
            if name=="weak" and cooling=="weak_external":
                continue
            if cooling=="weak_external":
                g = net.g - np.diag(net.g.sum(axis=1)*net.external*.5)
                variant = replace(net,g=g)
                try:
                    variant.test()
                except ValueError as exc:
                    contexts.append(dict(model=name,ambient_C=ambient,flow=flow,entry=entry,
                                         length_s=length,cooling=cooling,model_rejected=str(exc)))
                    continue
            else:
                variant=net
            plant=Plant(base,variant,ambient)
            take=(flow=="mix_forward" and ambient==50 and entry in ("cold","frozen_high_pressure")
                  and length==300 and cooling=="native")
            y,lo,carry,z,loz,reset,hist,start,wave=simulate(plant,ledger,offset,seams,take)
            meta=dict(model=name,ambient_C=ambient,flow=flow,entry=entry,length_s=length,
                      candidate=candidate,cooling=cooling,slack_s=slack,
                      history_deadline_slack_s=hist_slack,target_deadline_slack_s=target_slack,
                      history_s=offset, history_common_status=hist.get("status"),
                      history_native_status=hist.get("native_status"), history_peak_C=hist.get("hot_hi_c"),
                      start_gpu_C=float(start[1]),start_dla_C=float(start[2]))
            for boundary,row,bounds,end in (("carry",carry,lo,y),("reset",reset,loz,z)):
                row=value(row,bounds,end,meta|dict(boundary=boundary))
                if target_slack < -1e-9:
                    row["thermal_only_status"]=row["status"]
                    row["status"]="deadline"
                contexts.append(row)
            if wave is not None:
                t,p=wave
                look=np.unique(np.r_[np.arange(0.,length+.01,.5),length+.3,seams-offset])
                cols=[np.interp(look,t-offset,p[:,i]) for i in range(3)]
                plate=np.interp(look,t-offset,p@net.plate) if net.plate is not None else np.full(len(look),np.nan)
                wave_rows.extend(meta|dict(t_s=float(time),CPU_C=float(c),GPU_C=float(g),DLA_C=float(d),
                                 plate_C=float(tp)) for time,c,g,d,tp in zip(look,*cols,plate))
        if entry==entries[-1] and length==REG["long_s"][-1]:
            print("long",name,ambient,flow,flush=True)
    save(OUT/"long_runs.csv.gz",contexts)
    save(OUT/"long_traces.csv.gz",wave_rows)


if __name__=="__main__":
    run()
