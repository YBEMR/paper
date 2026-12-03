"""Summarize paired finite-flow results and export runtime model coefficients."""

from collections import Counter
from itertools import product
import json
from statistics import median

import numpy as np

from model import (NOMINAL, OUT, PHYS, REG, VariableReplay, configure, csv_rows, save)


def present(seq,fn):
    return fn(seq) if seq else ""


def reduce_rows(rows):
    feasible=[r for r in rows if r["status"]]
    safe=[r for r in rows if r["delivered"]=="1"]
    read=lambda rs,k:[float(r[k]) for r in rs if r.get(k)]
    return dict(cells=len(rows),event_feasible=len(feasible),safe=len(safe),
        unconstrained_safe=sum(r["unrestricted_thermal"]=="safe" for r in rows),
        unconstrained_hot=sum(r["unrestricted_thermal"]=="hot" for r in rows),
        posterior99_safe=sum(r["posterior99"]=="safe" for r in feasible),
        first_safe_median_s=present(read(safe,"first_safe_s"),median),
        solve_median_s=present(read(rows,"total_s"),median),
        solve_max_s=present(read(rows,"total_s"),max),
        hotspot_max_c=present(read(safe,"hot_hi"),max),ttp_max_c=present(read(safe,"ttp_hi"),max),
        power_max_w=present(read(safe,"power_w"),max),minimum_slack_ms=present(read(safe,"minimum_slack_ms"),min),
        max_carried=present(read(feasible,"maximum_carried"),max),tried_max=present(read(rows,"tried"),max),
        dp_proposals=sum(read(rows,"dp_proposals")),
        dp_wins=sum(r.get("stage")=="independent_window_dp" for r in safe))


def paired(r,s,step,method):
    a,b=r["delivered"]=="1",s["delivered"]=="1"
    both=a and b
    return dict(comparison=step,method=method,before=r["variant"],after=s["variant"],
        case=s["case"],entry=s["entry"],flow=s["flow"],safe_before=int(a),safe_after=int(b),
        unrestricted_before=r["unrestricted_thermal"],unrestricted_after=s["unrestricted_thermal"],
        common_energy_delta_j=float(s["energy_common_16p30_j"])-float(r["energy_common_16p30_j"]) if both else "",
        own_energy_delta_j=float(s["energy_j"])-float(r["energy_j"]) if both else "",
        deadline_slack_delta_ms=float(s["minimum_slack_ms"])-float(r["minimum_slack_ms"]) if both else "",
        hotspot_delta_c=float(s["hot_hi"])-float(r["hot_hi"]) if both else "",
        ttp_delta_c=float(s["ttp_hi"])-float(r["ttp_hi"]) if both else "",
        recipe_before=r["recipe"],recipe_after=s["recipe"])


def export_models(variants):
    resolved={}
    for v in variants:
        p=VariableReplay(v,((60,2),),None)
        c=v["case"]
        heat=p.net
        if v["stage"]=="nominal":
            assert list(p.gpus)==NOMINAL["opp_mhz"][c["mode"]]["gpu"]
            assert list(p.dlas)==NOMINAL["opp_mhz"][c["mode"]]["dla"]
            assert p.el.power["background"]==NOMINAL["background_W"]
            assert heat.c.tolist()==NOMINAL["thermal_c_j_per_k_by_node"]
        datum=dict(inputs={k:c[k] for k in PHYS},cadence=v["window"],deadline_s=v["deadline"],
            opp_mhz=dict(gpu=p.gpus,dla=p.dlas),idle_clock_mhz=p.initial,activity_feedback=p.el.alpha,
            node_names=["cpu","gpu","dla","internal","ttp","sink"],capacity_j_per_k=heat.c.tolist(),
            thermal_conductance_w_per_k=heat.g.tolist(),reference_heat_shares=heat.balanced_shares.tolist(),
            asymptotic_idle_deg_c=p.thermal.to_temp(p.thermal.initial).tolist(),actions=[])
        for (g,d),(i,j) in p.lookup.items():
            datum["actions"].append(dict(gpu_mhz=g,dla_mhz=d,base_w_by_node=p.el.base_w(g,d,p.bypass).tolist(),
                stage_second=p.dt[i,j].tolist(),increment_w=p.w[i,j].tolist(),lane=p.lane.tolist()))
        resolved[v["label"]]=datum
    (OUT/"resolved_models.json").write_text(json.dumps(resolved,separators=(",",":"),default=lambda x:x.item())+"\n",
                                           encoding="utf8",newline="\n")


def run():
    data=csv_rows(OUT/"finite_results.csv")
    variants=configure()
    lookup={(r["variant"],r["entry"],r["flow"],r["method"]):r for r in data}
    assert len(lookup)==len(data)
    details=[]
    pairs=[]
    dp=[]
    for v in variants:
        label=v["label"]
        for entry in ("all","idle","warm"):
            for method in ("ordinary","greedy","chapter3"):
                rows=[r for r in data if r["variant"]==label and r["method"]==method and
                       (entry=="all" or r["entry"]==entry)]
                if rows:
                    details.append(dict(variant=label,stage=v["stage"],entry=entry,method=method,**reduce_rows(rows)))
        groups={
            "no_fallback":("base","no_fallback"),"window_1s":("no_fallback","window_1s"),
            "deadline_300ms":("window_1s","deadline_300ms"),"power_nom":("deadline_300ms","power_nom"),
            "timing_nom":("power_nom","timing_nom"),"thermal_nom":("timing_nom","thermal_nom")}
        if v["stage"] in groups:
            a,b=groups[v["stage"]]
            for entry,flow in product(("idle","warm"),REG["flows"]):
                keys=tuple((f"{x}_{v['anchor']}",entry,flow,"ordinary") for x in (a,b))
                pairs.append(paired(*(lookup[k] for k in keys),v["stage"],"ordinary"))
        if v["stage"]=="nominal":
            for entry,flow in product(("idle","warm"),REG["flows"]):
                for x,y in (("ordinary","greedy"),("ordinary","chapter3"),("greedy","chapter3")):
                    pairs.append(paired(lookup[label,entry,flow,x],lookup[label,entry,flow,y],
                                        f"{x}_to_{y}",y))
                r=lookup[label,entry,flow,"chapter3"]
                before=r["before_refinement_j"]
                dp.append(dict(variant=label,entry=entry,flow=flow,
                    stage=r["stage"],dp_runs=r.get("dp_runs",""),dp_proposals=r.get("dp_proposals",""),
                    joint_rejected=r.get("dp_joint_rejected",""),
                    pool_rejected=r.get("dp_nominal_envelope_reject",""),
                    relaxation_infeasible=r.get("dp_relaxation_infeasible",""),
                    before_j=before,after_j=r["energy_j"],before_status=r["before_refinement_status"],
                    after_status=r["status"],delta_j=float(r["energy_j"])-float(before) if before else "",
                    before_recipe=r["before_refinement_recipe"],after_recipe=r["recipe"]))
    save(OUT,"summary",details)
    save(OUT,"paired_effects",pairs)
    save(OUT,"dp_effects",dp)
    export_models(variants)
    for stage in dict.fromkeys(v["stage"] for v in variants):
        labels={v["label"] for v in variants if v["stage"]==stage}
        for m in ("ordinary","greedy","chapter3"):
            r=[r for r in data if r["variant"] in labels and r["method"]==m]
            if r:
                print(stage,m,reduce_rows(r))


if __name__=="__main__":
    run()
