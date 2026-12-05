"""Call the frozen trial with audited state; archive observations without steering it."""
from itertools import product
import platform
from time import perf_counter

import numpy as np

from common import C, Physics, TEMP, background, inputs, make, read, table, write

ARMS={"H120":("Full","Load-risk"),"H240":("Full","Load-risk"),
      "Hnear":("Full","Load-risk","Ref-DP")}


def observed_trial(physics,state,windows,menus,scope,arm):
    stages={"seed":[],"search":[],"DP":[]}
    retained=[]
    native_certify,native_promote,native_beam=C.certify,C.promote,C.beam
    phase="seed"

    def observe_certificate(*args,**kwargs):
        nonlocal phase
        keep=kwargs.get("keep", args[6] if len(args)>6 else False)
        if not keep and phase!="DP":
            phase="witness"
        r=native_certify(*args,**kwargs)
        if phase in stages:
            stages[phase].append(r[0])
        return r

    def observe_dp(*args,**kwargs):
        nonlocal phase
        previous=phase
        phase="DP"
        try:
            r=native_promote(*args,**kwargs)
            if r[0] is None:
                stages["DP"].append({"status":"no_dp_path"})
            return r
        finally:
            phase=previous

    def observe_beam(*args,**kwargs):
        nonlocal phase
        r=native_beam(*args,**kwargs)
        phase="search"
        return r

    def selector(ordered,closed):
        selected=scope["diverse"](ordered,closed)
        retained.append([{"recipe":p["config"],"risk":p["risk"],"drain":p["drain"]}
                         for p in selected[:C.RULE["beam_width"]]])
        return selected

    try:
        C.certify,C.promote,C.beam=observe_certificate,observe_dp,observe_beam
        out,dp,witness=C.trial(physics,state,windows,menus,{"diverse":selector},arm)
    finally:
        C.certify,C.promote,C.beam=native_certify,native_promote,native_beam
    return out,dp,witness,{"certificates":stages,"retained":retained}


def main():
    start=perf_counter()
    scope,menus,payloads,hashes=inputs()
    histories=read("histories.json")
    # The study worker accepts only frozen menus and inherited state. It
    # does not read independent-pool records or use their candidates.
    C.frequency_gate()
    models={key:Physics(value) for key,value in payloads.items()}
    # Common compilation fixture outside all timed trials.
    name=next(iter(models))
    fixture=make((C.LIGHT,),((1,0,0),),1)
    models[name].walk(fixture.events,np.asarray(histories[name]["H0"]["temperature_C"])-TEMP,True)
    case=[(m,h) for m,v in histories.items() for h in ARMS if h in v]
    assert sum(2*3*len(ARMS[h]) for _,h in case)==198
    rows, stages, routes={}, {}, {}
    compact=[]
    total=0
    for r,(m,h),(flow,windows) in product(range(3),case,C.FLOWS.items()):
        data=histories[m][h]
        physics=models[m]
        age=np.asarray(data["temperature_C"])-TEMP
        initial=data["clock"]
        current=(age,physics.dc[0]@background(initial),initial,data)
        order=ARMS[h]
        for i in range(len(order)):
            arm=order[(r+i)%len(order)]
            key=f"{m}/{h}/{flow}/{r+1}/{arm}"
            if not data["admitted"]:
                out={"admission":"excluded","reason":data["reason"]}
            else:
                out,dp,witness,diag=observed_trial(physics,current,windows,menus,scope,arm)
                assert out["time_s"] <= C.RULE["budget_s"]+.01
                total+=out["time_s"]
                out["admission"]="run"
                stages[key]=diag|{"dp":dp}
                if witness:
                    digest,record=witness
                    routes[f"{m}/{h}/{flow}/{digest}"]=record
            rows[key]=out
            cert=out.get("selected",{})
            reset=out.get("reset",{})
            counts=stages.get(key,{}).get("certificates",{})
            compact.append({"model":m,"history":h,"flow":flow,"repeat":r+1,"arm":arm,
               "admission":out["admission"],"safe":out.get("safe"),"time_s":out.get("time_s"),
               "first_safe_s":out.get("first_safe_s"),"stage":out.get("stage"),
               "witness":out.get("witness"),"seed":out.get("seed_status"),
               "status":cert.get("status"),"energy_J":cert.get("energy_J"),
               "hot_hi_C":cert.get("hot_hi_C"),"reset_hi_C":reset.get("hot_hi_C"),
               "reset_status":reset.get("status"),
               **{stage+"_"+s:sum(x["status"]==s for x in items) for stage,items in counts.items()
                  for s in ("safe","hot","unresolved","deadline","no_dp_path")}})
        print(m,h,flow,r+1,[rows[f"{m}/{h}/{flow}/{r+1}/{a}"].get("safe") for a in order],flush=True)
    assert len(rows)==198 and total<=11880
    write("runs.json.gz",rows)
    write("stage_trace.json.gz",stages)
    write("schedules.json.gz",routes)
    table("runs.csv",compact)
    write("formal_timing.json",{"host_platform":platform.system(),"campaign_wall_s":perf_counter()-start,
          "ordered_sequential_host":True,"sum_timed_s":total,"max_nominal_s":11880,
          "runs":len(stages),"excluded":len(rows)-len(stages),"frozen_sha256":hashes})


if __name__=="__main__":
    main()
