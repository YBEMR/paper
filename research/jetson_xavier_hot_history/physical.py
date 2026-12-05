"""Reproduce the frozen histories and certify all long-run menu actions."""
from time import perf_counter

import numpy as np

from common import (C, HIGH, LOW, OLD, SOURCE, Cycle, Physics, TEMP, TICK, LIMIT, background,
                    classify, cycles, inputs, make, read, table, write)


def frontier(rows):
    ranked=sorted((r for r in rows if "energy_J" in r),key=lambda r:(r["energy_J"],r["hot_hi_C"],r["id"]))
    best=float("inf")
    ids=[]
    for r in ranked:
        if r["hot_hi_C"]<best-1e-10:
            best=r["hot_hi_C"]
            ids.append(r["id"])
    return ids


def main():
    start=perf_counter()
    scope,menus,models,hashes=inputs()
    old=read("xavier_long_conditions.json",SOURCE)
    pref=read("xavier_preflight.json",SOURCE)["per_model"]
    assert tuple(old["recipe"])==HIGH and min(menus[C.HEAVY],key=lambda a:(a.score_j,a.drain,a.key)).key==LOW
    plan_ref={a.key:a.score_j for a in menus[C.HEAVY]}
    assert round(plan_ref[HIGH],5)==14.79518 and round(plan_ref[LOW],5)==13.52539
    references, hist, periods, curves = {}, {}, [], []
    for name,model in models.items():
        phy=Physics(model)
        warm,reset,initial,proof=C.history(phy,menus)
        np.testing.assert_allclose(warm+TEMP,pref[name]["temperature_C"],atol=1e-8,rtol=0)
        light=make((C.LIGHT,), (tuple(proof["recipe"]),),initial)
        lc=Cycle(phy,light)
        light_end=lc.at(phy.idle,600)
        assert np.allclose(light_end[:8],warm,atol=1e-8,rtol=0)
        assert np.all(lc.at(phy.idle,1)[:8]>=phy.idle-1e-10)
        light_peak=lc.walk(lc.at(phy.idle,599)[:8])
        assert classify(light_peak[1],light_peak[2])=="safe"
        history_base={"clock":initial,"drained":True,"light_hash":light.digest,
                      "model_hash":hashes["five_family_models.json"],"electrical_hash":hashes["XAVIER_STUDY.json"]}

        def entry(x,elapsed,joules,upper,admitted=True,reason=None,heavy_hash=None):
            return history_base|{"temperature_C":(x+TEMP).tolist(),"elapsed_s":elapsed,
                "history_J":joules,"history_hi_C":list(upper),"admitted":admitted,"reason":reason,
                "heavy_hash":heavy_hash,"margin_C":float(np.min(LIMIT-x-TEMP))}
        hist[name]={"H0":entry(reset,0,0.,reset+TEMP),
                   "H600L":entry(warm,600,float(light_end[8]),light_peak[2])}
        references[name]={}
        for action in (HIGH,LOW):
            first=make((C.HEAVY,), (action,),initial)
            steady=make((C.HEAVY,), (action,),action[0])
            assert first.events and steady.events and first.timing[3]==action[0]
            assert np.count_nonzero(first.timing[2][:,0]>=0)==int(action[0]!=initial)
            assert np.count_nonzero(steady.timing[2][:,0]>=0)==0
            sequence,fixed=cycles(phy,first,steady,warm)
            key="balanced_high" if action==HIGH else "minimum_reference"
            crossing=next((r["period"] for r in sequence if r["status"]=="hot"),None)
            if action==HIGH:
                compare=old["conditions"][name+"/carry"]
                assert crossing==compare["first_cycle_certified_hot"]
                assert abs(max(sequence[-1]["high_C"][:5])-compare["cycle_600_peak_hi_C"])<1e-7
                assert abs(sequence[-1]["high_C"][6]-compare["cycle_600_TTP_hi_C"])<1e-7
                assert abs(first.slack*TICK*1000-old["min_deadline_slack_ms"])<1e-9
                first_bad=next((r for r in sequence if r["status"]!="safe"),None)
                candidates={"H120":120,"H240":240}
                if name.endswith("_B"):
                    assert crossing is not None and first_bad is not None
                    candidates["Hnear"]=first_bad["period"]-1
                for label,n in candidates.items():
                    assert n>0
                    prefix=sequence[:n]
                    bad=next((r for r in prefix if r["status"]!="safe"),None)
                    end=prefix[-1]
                    hi=np.max([light_peak[2],*[x["high_C"] for x in prefix]],axis=0)
                    hist[name][label]=entry(np.array(end["end_C"])-TEMP,600+n,
                        float(light_end[8]+end["system_J"]),hi,bad is None,
                        f"cycle {bad['period']} {bad['status']}" if bad else None,first.digest)
            references[name][key]={"action":action,"reference_J_per_s":plan_ref[action],
                "periodic":fixed,"first_hot_s":crossing,
                "first_unresolved_s":next((r["period"] for r in sequence if r["status"]=="unresolved"),None),
                "first_hash":first.digest,"steady_hash":steady.digest,"slack_ms":first.slack*TICK*1000,
                "incoming_clock":initial,"outgoing_clock":first.timing[3],
                "first_switches":int(np.count_nonzero(first.timing[2][:,0]>=0)),
                "steady_switches":int(np.count_nonzero(steady.timing[2][:,0]>=0)),
                "cycle_600":sequence[-1]}
            references[name][key]["prefix_600_hot_hi_C"]=max(max(r["high_C"][:5]) for r in sequence)
            references[name][key]["prefix_600_TTP_hi_C"]=max(r["high_C"][6] for r in sequence)
            curves.extend({"model":name,"action":key,**r} for r in sequence)
        for a in menus[C.HEAVY]:
            plan=make((C.HEAVY,), (a.key,),a.key[0])
            r={"model":name,"id":str(a.key),"clock":a.key[0],"A_DLA":a.key[1],
               "B_DLA":a.key[2],"menu_reference_J":a.score_j,"schedule_sha256":plan.digest,
               "slack_ms":plan.slack*TICK*1000}
            if plan.events is None:
                periods.append(r|{"status":"deadline" if plan.slack<0 else "cross_cycle_pending"})
                continue
            _,cert=Cycle(phy,plan).periodic()
            when,q,groups=plan.events
            s,e,_,_=plan.timing
            node=np.diff(when)@q*TICK
            node[1]+=cert["temperature_J"]
            assert abs(node.sum()+C.E["external_W"]-cert["energy_J"])<1e-8
            periods.append(r|cert|{"GPU_duty":float(np.sum((e-s)[plan.who==0,1])*TICK),
                "DLA_duty":float(np.sum((e-s)[plan.who==1,1])*TICK),
                **{f"{node_name}_J":float(v) for node_name,v in zip(("CPU","GPU","DLA","PVA","DRAM"),node)}})
        print(name,"high crossing",references[name]["balanced_high"]["first_hot_s"],
              "low crossing",references[name]["minimum_reference"]["first_hot_s"],flush=True)
    for model in models:
        front=set(frontier([r for r in periods if r["model"]==model]))
        for r in periods:
            if r["model"]==model:
                r["frontier"]=r["id"] in front
    table("periodic_menu.csv",periods)
    write("physical_curves.json.gz",curves)
    write("histories.json",hist)
    write("physical.json",{"frozen":OLD,"frozen_file_sha256":hashes,"references":references,
          "light_certificates":"Positive cycle map, idle dominated by periodic fixed point; all 600 periods safe.",
          "elapsed_s":perf_counter()-start})


if __name__=="__main__":
    main()
