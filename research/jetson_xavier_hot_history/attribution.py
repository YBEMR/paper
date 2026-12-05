"""Paired same-mapping frequency tests and longer certified selected replays."""
from time import perf_counter

import numpy as np

from common import C, Cycle, Physics, TEMP, TICK, classify, inputs, make, numeric, read, table, write


def fixed_dp():
    histories=read("histories.json")
    witnesses=read("pool_records.json.gz")
    _,_,models,_=inputs()
    result=[]
    for name,payload in models.items():
        if "Hnear" not in histories[name] or not histories[name]["Hnear"]["admitted"]:
            continue
        data=histories[name]["Hnear"]
        initial=data["clock"]
        x=np.array(data["temperature_C"])-TEMP
        phys=Physics(payload)
        for flow,windows in C.FLOWS.items():
            raw=witnesses[name]["Hnear/"+flow]
            possible=[r for r in raw if "reference_J" in r]
            original=min(possible,key=lambda r:(r["reference_J"],r["id"]))

            def mapping(r):
                return tuple(tuple(a[1:]) for a in (r["light"],r["heavy"]) if a is not None)
            distinct=[r for r in possible if mapping(r)!=mapping(original)]
            second=min(distinct,key=lambda r:(r["hot_hi_C"],r["id"]),default=None)
            for label,r in (("minimum_reference",original),("coolest_distinct",second)):
                if r is None:
                    continue
                sequence=((tuple(r["light"]),)*8 if r["light"] is not None else ())
                sequence+=(tuple(r["heavy"]),)*(16-len(sequence))
                plan=make(windows,sequence,initial)
                base=numeric(phys,plan,x)
                curve=phys.walk(plan.events,x,True)[-1]
                group={"model":name,"flow":flow,"selection":label,"initial_clock":initial,
                       "mapping":mapping(r),"base_hash":plan.digest,"base":base}
                for guided,arm in ((False,"reference"),(True,"guided")):
                    cert,n,freq=C.promote(phys,x,plan.job,plan.who,plan.clocks,plan.timing,
                                           plan.events,curve,initial,guided)
                    if cert is None:
                        group[arm]={"status":"no_dp_path"}
                    else:
                        rerun=make(windows,sequence,initial,C.clock_runs(freq[plan.who==0]))
                        outcome=numeric(phys,rerun,x)
                        assert outcome["status"]==cert["status"]
                        if "energy_J" in outcome:
                            assert abs(outcome["energy_J"]-cert["energy_J"])<1e-9
                        group[arm]=outcome|{"changed_requests":n,"hash":rerun.digest}
                result.append(group)
    assert len(result)<=12
    write("fixed_mapping_dp.json",result)


def extended():
    start=perf_counter()
    histories=read("histories.json")
    frozen=read("runs.json.gz")
    routes=read("schedules.json.gz")
    _,_,models,_=inputs()
    rows,cycles=[],{}
    groups={}
    represented=set()
    for k,r in frozen.items():
        m,h,flow,rep,arm=k.split("/")
        if h=="Hnear" and r.get("safe") and r.get("witness"):
            cell=(m,h,flow,arm)
            if cell in represented:
                continue
            represented.add(cell)
            prefix=(m,h,flow,r["witness"])
            groups.setdefault(prefix,[]).append(k)
    for tag,owners in groups.items():
        model,h,flow,dig=tag
        name="/".join(tag)
        physics=Physics(models[model])
        data=histories[model][h]
        x=np.array(data["temperature_C"])-TEMP
        windows=C.FLOWS[flow]
        witness=routes[name]
        seq=tuple(tuple(a) for a in witness["recipe"])
        initial=data["clock"]
        first=make(windows,seq,initial,witness["GPU_clock_runs"])
        assert first.events is not None
        options={"model":model,"flow":flow,"witness":dig,"representative_arms":[k.split("/")[-1] for k in owners],
                 "first_hash":first.digest}
        continuation=make(windows,seq,first.timing[3],witness["GPU_clock_runs"])
        if continuation.events is None or continuation.timing[3]!=continuation.initial:
            rows.append(options|{"scope_s":16,"status":"continuation_illegal",
                        "reason":"deadline/drain or GPU seam fails","continuation_slack_ms":continuation.slack*TICK*1000})
            continue
        # Legal release stream and all postprocessing are exhausted at each
        # seam. Recreate the repeated schedule using the actual entry clock.
        s=Cycle(physics,continuation)
        fixed,steady=s.periodic()
        energy=0.
        lo=hi=x+TEMP
        n=0
        detail=[]
        goal=(16,60,120,300,600)
        for horizon in goal:
            while n+16<=horizon:
                plan=first if n==0 else continuation
                v=physics.walk(plan.events,x)
                lo=np.maximum(lo,v[1])
                hi=np.maximum(hi,v[2])
                x=v[0]; energy+=v[3]+16*C.E["external_W"]
                n+=16
            rem=horizon-n
            l,h_=lo,hi
            spent=energy
            if rem:
                # All tasks in these complete 1 s windows finish before the
                # cut; freeze the same scheduled event ledger up to the cut.
                cut=round(rem/TICK)
                ticks,power,key=continuation.events
                i=np.searchsorted(ticks,cut)
                truncated=(np.r_[ticks[:i],cut],power[:i],key[:i])
                v=physics.walk(truncated,x)
                l,h_=np.maximum(lo,v[1]),np.maximum(hi,v[2])
                spent+=v[3]+rem*C.E["external_W"]
            r={"scope_s":horizon,"status":classify(l,h_),"energy_J":float(spent),
                "hot_lo_C":float(max(l[:5])),"hot_hi_C":float(max(h_[:5])),
                "TTP_hi_C":float(h_[6]),"periodic_status":steady["status"],
                "periodic_hot_hi_C":steady["hot_hi_C"]}
            detail.append(r)
            rows.append(options|r)
        assert detail[0]["status"]=="safe"
        expected=frozen[owners[0]]["selected"]
        assert abs(detail[0]["energy_J"]-expected["energy_J"])<1e-8
        cycles[name]=options|{"repeat_hash":continuation.digest,"incoming_clock":initial,
                     "repeating_clock":continuation.initial,"per_cycle_safe":steady,
                     "fixed_C":(fixed+TEMP).tolist(),"checkpoints":detail}
    write("selected_long.json",{"elapsed_s":perf_counter()-start,"witnesses":cycles,
          "eligible_selected":len(groups),"replayable":len(cycles)})
    if rows:
        table("selected_long.csv",rows)


if __name__=="__main__":
    fixed_dp()
    extended()
