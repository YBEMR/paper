"""Capacity-only fixed-frequency fallback and additional matched resistance controls."""
from dataclasses import replace
import numpy as np

from network import (OUT, PROXY, REG, TEMPERATURE_MATCH, WEIGHT, Plant,
                     response_times, shared_with_branches, topology, tune_half)
from replay_study import attach, electrical, freeze_pool, prepared, summarize
from cross_validation import save


def run():
    base,capacity,phases=electrical()
    # The registered mid-frequency pair cannot serve both transition flows.
    # Choose the highest frozen legal pair by frequency, independent of temperatures.
    high=(max(base.gpus),max(base.dlas))
    pool=OUT/"candidate_pool_fixed_max.csv.gz"
    freeze_pool(fixed_pair=high,output=pool)
    receipts,plans=prepared(pool)
    nets=topology()
    group=[net for net in nets.values()]
    half=response_times(nets["nominal"])[0]
    details=[]
    for r in REG["transfer_K_W"]:
        reference=REG["reference_r_sink_K_W"]
        g=shared_with_branches(r,reference)
        difference=WEIGHT @ np.linalg.solve(g,PROXY)[:3]-TEMPERATURE_MATCH
        trial=reference-difference
        used=max(.02,trial)
        net=replace(nets["nominal"],name=f"matched_scan_R{r:g}",
                    g=shared_with_branches(r,used),target_r=r)
        net=tune_half(net,half,group="matched_scan")
        net.test()
        group.append(net)
        details.append(dict(model=net.name,target_R_K_W=r,actual_R_K_W=net.transfer,
                            r_sink_exact_match_K_W=trial,r_sink_used_K_W=used,
                            proxy_K_W=net.balanced,proxy_error_K_W=net.balanced-TEMPERATURE_MATCH,
                            half_s=response_times(net)[0],G_W_K=repr(net.g.tolist()),C_J_K=repr(net.c.tolist())))
    outcomes=[]
    allrows=[]
    allocations={k:v[-1] for k,v in plans.items()}
    baseline,met=prepared()
    for net in group:
        scan=net.group=="matched_scan"
        for temp in REG["ambient_C"]:
            plant=Plant(base,net,temp)
            for flow in REG["flows"]:
                for domain,menu,index in [("fixed_max",receipts,plans)]+(
                       [("free",baseline,met)] if scan else []):
                    rows=[]
                    for r in menu:
                        if r["flow"]!=flow or r["timing_legal"]!="True":
                            continue
                        if domain=="free" and r["pool"]!="free":
                            continue
                        _,_,ledger,mapping=index[r["candidate"]]
                        _,measurement,_,_,_=plant.qualify(attach(net,ledger))
                        row=dict(model=net.name,flow=flow,pool=domain,ambient_C=temp,
                                 candidate=r["candidate"],gpu_count=mapping.count(0))|measurement
                        rows.append(row)
                    alloc=allocations if domain=="fixed_max" else {k:v[-1] for k,v in met.items()}
                    allrows.extend(rows)
                    outcomes.append(summarize(rows,alloc,dict(model=net.name,flow=flow,pool=domain,ambient_C=temp)))
    save(OUT/"matched_resistance.csv",details)
    save(OUT/"fixed_supplement.csv.gz",allrows)
    save(OUT/"screening_supplement.csv.gz",outcomes)


if __name__=="__main__":
    run()
