"""Check provenance, exact thermal equivalence, and frozen-budget trial joins."""
from collections import Counter,defaultdict
from statistics import median
import json

import numpy as np

from boundary_core import CENTRAL,Engine,build,classify,existing_models,linear_result
from data_boundary import HERE,OUT,PRE,R,ROOT,digest,pack,read,save,write
from diagnose import prepared
from electrics import electric
from long_run import fast_intervals
from thermal_replay import event_power,intervals,make_schedule

def tab(name):
    return read(OUT/name)

def number(rows,k):
    vals=[float(r[k]) for r in rows if r.get(k) not in (None,"")]
    return vals

def region_structure(screen,exact,physical):
    books=defaultdict(dict)
    keys=("stage","route","permission","stratum","ambient_C","inlet","limit_C")
    axes=[R["grid"][k] for k in ("dla_K_W","local_chip_fraction","external_K_W")]
    for r in (*screen,*exact):
        if r["state"]!="II":
            continue
        index=tuple(a.index(float(r[k])) for k,a in zip(("dla_K_W","local_fraction","external_K_W"),axes))
        books[tuple(r[k] for k in keys)][index]=r
    components=[]
    for key,region in sorted(books.items()):
        left=set(region)
        while left:
            seed=min(left)
            pending=[seed]
            left.remove(seed)
            group=[]
            while pending:
                point=pending.pop()
                group.append(point)
                for i in range(3):
                    for step in (-1,1):
                        n=tuple(x+step if j==i else x for j,x in enumerate(point))
                        if n in left:
                            left.remove(n)
                            pending.append(n)
            nodes=[region[x] for x in group]
            components.append(dict(zip(keys,key),count=len(nodes),
               min_transfer=min(float(r["dla_K_W"]) for r in nodes),
               max_transfer=max(float(r["dla_K_W"]) for r in nodes),
               min_local=min(float(r["local_fraction"]) for r in nodes),
               max_local=max(float(r["local_fraction"]) for r in nodes),
               models=pack([r["model"] for r in nodes])))
    save("region_components.csv",components)

    physical={x["model"]:x for x in physical}
    candidates={}
    for r in exact:
        if r["state"]!="II" or r["history_legal"]!="True":
            continue
        v=physical[r["model"]]
        key=tuple(float(v[k]) for k in ("top_absolute_deviation","board_absolute_deviation","local_fraction"))
        previous=candidates.get(key)
        if previous is None or float(r["width_C"])>float(previous["width_C"]):
            candidates[key]=r|{k:v[k] for k in ("top_peak_K_W","top_absolute_deviation","board_peak_K_W",
                                                "board_absolute_deviation","dla_background_W")}
    pareto=[]
    for key,r in sorted(candidates.items()):
        dominated=any(o!=key and all(u<=v for u,v in zip(o,key)) for o in candidates)
        pareto.append(r|dict(Pareto=not dominated))
    save("region_pareto.csv",pareto)

def validate(physical_only=False):
    sep=prepared()[2]
    # Re-evaluate the faster linear convolution and vectorized event builder on the C2 witness.
    _,_,_,_,seq=prepared()
    el=electric("MobileNet-SSD",CENTRAL,"joint","equal")
    s=make_schedule("MobileNet-SSD",sep.phases,seq,"joint")
    a=event_power(intervals(s,el.clocks),el)
    b=event_power(fast_intervals(s,el.clocks),el)
    n=build(.25,0,1.4,"compatible","symmetric")
    e=Engine(n,"MobileNet-SSD","joint",CENTRAL,"equal","zero")
    reference,ref_end,_=e.result(a,e.idle(35),35)
    trial,end,_=linear_result(e,b,e.idle(35),35)
    errors={k:abs(reference[k]-trial[k]) for k in ("energy_J","hot_hi_C","hot_lo_C","pcb_C")}
    errors["end_C"]=max(abs(end-ref_end))
    assert max(errors.values())<1e-8,errors
    write("fast_replay_check.json",errors)
    hashes=json.loads((PRE/"results/frozen_hashes.json").read_text(encoding="utf8"))
    assert all(digest(ROOT/k)==v for k,v in hashes.items())
    expected=json.loads((PRE/"results/algorithm_selection.json").read_text(encoding="utf8"))["hashes"]
    assert all(digest(PRE/"results"/k)==v for k,v in expected.items())
    frozen_names=("campaign.py","continuous.py","candidates.py","thermal_replay.py","electrics.py",
                  "results/new_candidates.csv.gz","results/algorithm_runs.csv","results/enumeration.csv")
    write("reused_input_hashes.json",{k:digest(PRE/k) for k in frozen_names})

    ensemble=[dict(candidate="hot",energy_J=10.,hot_hi_C=81.,hot_lo_C=81.,pcb_C=40.,pcb_lo_C=40.),
              dict(candidate="cool",energy_J=10.+R["tie_J"]*.5,hot_hi_C=79.,hot_lo_C=79.,pcb_C=40.,pcb_lo_C=40.)]
    tie=classify(ensemble,80)
    assert tie["state"]=="I" and tie["width_C"]==0 and tie["minimum"]=="cool"
    screen=tab("region_screen.csv.gz")
    exact=tab("region_exact.csv.gz")
    cert=tab("region_certificates.csv.gz")
    hy=tab("physics.csv")
    selected=json.loads((OUT/"region_exact_selection.json").read_text(encoding="utf8"))
    assert len(hy)==390 and len(screen)==390*2*2*2*2*3
    assert len(exact)==len(selected)*2*2*3
    assert all(r["history_legal"]=="True" for r in exact if r["state"]=="II")
    assert all(float(r["hot_hi_C"])>=float(r["hot_lo_C"]) and abs(float(r["balance_J"]))<3e-6 for r in cert)
    assert all(float(r["min_closed_K"])>0 for r in hy)
    assert all(float(r["top_absolute_deviation"])<2e-6 and float(r["board_absolute_deviation"])<2e-6
               for r in hy if r["route"]=="compatible")
    region_structure(screen,exact,hy)
    long=tab("long_exact.csv.gz")
    stages=tab("long_plans.csv.gz")
    assert {r["duration_s"] for r in long}=={"16","60","120","300"}
    assert {r["topology"] for r in long}==set(R["long"]["models"])
    assert all(int(r["candidates"])>=2 for r in long)
    assert all(r["timing_legal"]=="True" for r in stages)
    internal=defaultdict(list)
    for r in tab("long_physics.csv"):
        internal[r["topology"]].append(r)
    for items in internal.values():
        n=existing_models()[items[0]["topology"]][0]
        for x in items:
            g=np.array(json.loads(x["G"]))
            c=np.array(json.loads(x["C"]))
            g[n.top,n.top]-=1/float(x["external_K_W"])-1/n.external
            assert np.allclose(g,n.g) and np.array_equal(c,n.c)
    replay=tab("C2_replay.csv")
    assert all(abs(float(x["adapter_energy_J"])-float(x["source_energy_J"]))<1e-8 for x in replay)
    assert all(r["planner_has_action"]=="True" for r in tab("C2_quota_menu.csv"))
    assert all(r["final_retained"]=="False" for r in tab("C2_first_loss.csv"))
    if physical_only:
        print("Confirmed physical and C2 artifact checks",flush=True)
        return

    select=json.loads((OUT/"independent_selection.json").read_text(encoding="utf8"))
    runs=tab("algorithm_independent.csv")
    raw=tab("algorithm_dp_independent.csv.gz")
    assert all(digest(OUT/k)==v for k,v in select["selection_evidence"].items())
    assert digest(HERE/"REGISTRATION.json")==select["rule_sha256"]
    assert len(runs)==len(select["cases"])*9<=54
    assert all(float(x["budget_s"])==60 and (not x["first_s"] or float(x["first_s"])<=60) for x in runs)
    for c in tab("independent_candidate_domain.csv.gz"):
        act=json.loads(c["seq"])
        assert all(a[0] in (408,612,765) and a[1] in (153.6,614.4) for a in act)
        assert c["permission"]!="fixed" or all(a[1]==614.4 for a in act)
    groups=defaultdict(list)
    flds=("case","model_kind","pair","flow","permission","entry","ambient_C","limit_C","physical_state","arm")
    for r in runs:
        groups[tuple(r[k] for k in flds)].append(r)
    summary=[]
    for key,x in sorted(groups.items()):
        safe=[r for r in x if r["safe"]=="True"]
        f=lambda k:median(number(safe,k)) if safe else None
        summary.append(dict(zip(flds,key),trials=len(x),safe=len(safe),median_J=f("energy_J"),
              median_first_s=f("first_s"),median_peak_C=f("peak_C"),median_slack_ms=f("slack_ms"),
              median_GPU_requests=f("requests_GPU"),median_DLA_requests=f("requests_DLA"),
              median_total_s=median(number(x,"total_s")),overrun_n=sum(float(r["budget_overrun_s"])>0 for r in x)))
    save("algorithm_summary.csv",summary)
    grouped=defaultdict(dict)
    for r in raw:
        if r["arm"] in ("full","ordinary_dp") and r["counted_within_budget"]=="True":
            grouped[r["case"],r["repeat"],r["mapping"]][r["arm"]]=r
    pairs=[]
    for (case,rep,mapping),p in grouped.items():
        if len(p)!=2:
            continue
        u,v=p["ordinary_dp"],p["full"]
        pairs.append(dict(case=case,repeat=rep,mapping=mapping,ordinary_status=u["dp_status"],
                          thermal_status=v["dp_status"],path_changed=u["paths"]!=v["paths"],
                          delta_thermal_minus_ordinary_J=float(v["dp_J"])-float(u["dp_J"])
                                         if u.get("dp_J") and v.get("dp_J") else None))
    save("independent_same_mapping_DP.csv",pairs)
    binding=tab("binding_diagnostic_runs.csv")
    permission_binding=tab("C2_binding_permissions.csv")
    assert len(binding)==2*(1+sum(c["model_kind"]=="C2" for c in select["cases"]))
    assert len(permission_binding)==4
    bset=defaultdict(dict)
    for r in binding:
        bset[r["case"],r["flow"],r["permission"]][r["arm"]]=r
    for r in permission_binding:
        bset["C2_rebuilt","load_40_78",r["permission"]][r["arm"]]=r
    binding_results=[]
    for (case,flow,permission),x in sorted(bset.items()):
        full=x["full"]
        abl=x["no_search_guide"]
        change=(float(full["energy_J"])/float(abl["energy_J"])-1.)*100. if full.get("energy_J") and abl.get("energy_J") else None
        binding_results.append(dict(case=case,flow=flow,permission=permission,repeats=1,
            full_safe=full["safe"],no_guide_safe=abl["safe"],full_J=full.get("energy_J"),
            no_guide_J=abl.get("energy_J"),relative_full_J_pct=change,
            full_first_s=full["first_s"],no_guide_first_s=abl["first_s"],
            full_slack_ms=full.get("slack_ms"),no_guide_slack_ms=abl.get("slack_ms")))
    save("binding_diagnostic_summary.csv",binding_results)
    finish=dict(screen_tuples=len(screen),exact_boundary_tuples=len(exact),event_replays=len(cert),
        max_continuous_width_C=max(float(x["hot_hi_C"])-float(x["hot_lo_C"]) for x in cert),
        long_exact_tuples=len(long),long_exact_candidate_trajectories=len(tab("long_certificates.csv.gz")),
        long_timed_recipes=len(stages),candidate_pool_conflict=Counter(x["state"] for x in exact),
        independent_conditions=len(select["cases"]),independent_runs=len(runs),paired_DP=len(pairs),
        corrected_binding_diagnostic_runs=len(binding)+len(permission_binding),
        independent_budget_overruns=sum(float(x["budget_overrun_s"])>0 for x in runs),
        figure_files=len(list((OUT/"figures").glob("*"))))
    write("validation.json",finish)
    print("Verified",finish,flush=True)

if __name__=="__main__":
    import sys
    validate("--physical" in sys.argv)
