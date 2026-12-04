"""Screen literature-anchored task changes on the frozen Orin event model."""

import argparse
import copy
import csv
from fractions import Fraction
from itertools import permutations, product
import io
import json
from pathlib import Path
import subprocess
import sys

import numpy as np
from scipy.optimize import linprog

HERE = Path(__file__).resolve().parent
OUT = HERE / "results"
sys.path.insert(0, str(HERE.parent / "jetson_orin32_service_envelope"))
from envelope import CASES, CapacityModel, choices, summarize, write_json
from evidence import Action, Physical, Replay, csv_rows, period, save
from power import BACKGROUND, EVIDENCE, duty_components

META = {"ResNet50": (4.2,"3x224x224"), "MobileNetV2": (.39,"3x224x224"),
        "ResNet34-SSD": (216.8,"3x1200x1200"), "MobileNet-SSD": (1.3,"3x300x300"),
        "UNet": (10.6,"3x128x128")}
FAMILIES = ("uniform", "literature_relative")
OLD = "be641ce06a4f496d2b1f233a09bdfc3776738668"
CONFIG = "research/cross_scene_taskflow_diagnostic/config/"
ORIGINAL = (("ResNet50",1),("ResNet34-SSD",1))
TOL = 1e-9


def archive(filename):
    data = subprocess.check_output(["git","--no-lazy-fetch","show",f"{OLD}:{CONFIG}{filename}"],cwd=HERE)
    return data.decode("utf8")


def p1():
    gpu = list(csv.DictReader(io.StringIO(archive("gpu_profiles.csv"))))
    npu = [r for r in csv.DictReader(io.StringIO(archive("cpu_npu_profiles.csv"))) if r["domain"]=="npu"]
    rows = []
    for domain, deck, freq, unit in (("GPU",gpu,"MHz",1),("NPU",npu,"GHz",1000)):
        for row in deck:
            val = lambda k: float(Fraction(row[k]))
            active = val("busy_W")-val("idle_W")
            rows.append(dict(task=row["stage"][0],device=domain,mhz=val(freq)*unit,
                compute_ms=val("compute_ms"),frozen_main_ms=val("ticks")*.1,
                activity_w_35c=active,activity_mj_35c=active*val("compute_ms"),
                scheduled_activity_mj_35c=active*val("ticks")*.1,
                source="EdgeEngine Calibrated GPU" if domain=="GPU" else "synthetic P1 NPU"))
    thermal = json.loads(archive("p1_frozen.json"))
    return rows, thermal


def literature():
    data = csv_rows(HERE/"sources/archet_table_iv.csv")
    assert len(data)==100 and sum(bool(r["latency_ms"]) for r in data)==90
    assert all(r["network"] in META for r in data)
    records = []
    for r in data:
        gmac, shape = META[r["network"]]
        output = r | dict(gmac=gmac,input_shape=shape,precision="INT8",batch="unreported",repetitions=500,
            provenance="latency measured on emulated target; power estimated",power_boundary="module-equivalent, rail unspecified",
            fallback="layer placement and GPU fallback flag unreported",shared_resources="single GPU or one DLA target; no concurrent measurement",
            citation="Archet 2023 Tables III-IV")
        if r["latency_ms"]:
            ms, eta = float(r["latency_ms"]),float(r["efficiency_gmac_s_w"])
            output.update(module_equiv_mj=1000*gmac/eta,module_equiv_w=1000*gmac/eta/ms)
        records.append(output)
    pairs=[]
    for a in records:
        if a["target"]!="GPU":
            continue
        b=next(r for r in records if r["target"]=="DLA" and all(r[k]==a[k] for k in ("network","board","memory_gb","power_mode")))
        pairs.append({key:a[key] for key in ("network","board","memory_gb","power_mode")} | dict(
            gpu_ms=a["latency_ms"],dla_ms=b["latency_ms"],gpu_energy_mj=a["module_equiv_mj"],
            dla_energy_mj=b.get("module_equiv_mj",""),
            dla_over_gpu_time=float(b["latency_ms"])/float(a["latency_ms"]) if b["latency_ms"] else "",
            gpu_over_dla_module_energy=a["module_equiv_mj"]/b["module_equiv_mj"] if b["latency_ms"] else ""))
    save(OUT,"archet_profiles",records)
    save(OUT,"archet_paired",pairs)
    high = {(r["network"],r["target"].lower()):r for r in records if (r["board"],r["memory_gb"],r["power_mode"])==("AGX","32","MAXN")}
    low = {(r["network"],r["target"].lower()):r for r in records if (r["board"],r["memory_gb"],r["power_mode"])==("AGX","32","15W")}
    return high,low


def timing(point, device, f, high, low):
    network,k = point
    lo_f, hi_f = (408.,930.75) if device=="gpu" else (614.4,1408.)
    # Retain the role-dependent floor and shared-clock transfer of the frozen
    # nominal Orin timing model, but refit each new network's frequency exponent.
    label = "B" if network=="ResNet34-SSD" else "A"
    from platform32 import Electrical
    old = Electrical("maxn","nominal","nominal",False)
    floor, variable, _, _, tpc_exp, emc_exp = old.timing_model(label,device)
    frac=floor/(floor+variable)
    hi=float(high[network,device]["latency_ms"])
    lo=float(low[network,device]["latency_ms"])
    influence=(7/3)**tpc_exp*(3200/2133)**emc_exp
    exponent=np.log((lo-frac*hi)/((1-frac)*hi*influence))/np.log(hi_f/lo_f)
    assert exponent>0,(network,device,exponent)
    return k*hi*(frac+(1-frac)*(hi_f/f)**exponent)


def power_weight(network,device,high,family):
    if family=="uniform":
        return 1.
    background_scale=np.mean([high[n,device]["module_equiv_w"] for n,_ in ORIGINAL])
    return high[network,device]["module_equiv_w"]/background_scale


def power_and_matches(high,low,legacy):
    rows=[]
    matches=[]
    p1_ref={(v["task"],v["device"]):v for v in sorted(legacy,key=lambda x:x["mhz"])}
    points=[]
    for name in META:
        obs=[float(high[name,d]["latency_ms"]) for d in ("gpu","dla")]
        found=next((k for k in range(1,101) if 10<=k*obs[0]<=20 and 20<=k*obs[1]<=40),None)
        if found:
            points.append((name,found))
        for d,f in (("gpu",918.),("dla",1408.)):
            observed=high[name,d]
            dt=float(observed["latency_ms"])
            p=observed["module_equiv_w"]
            for split in EVIDENCE["compare_scenarios"]:
                idle,active,_,_=duty_components(split,d,f)
                residual=p-BACKGROUND-idle
                rows.append(dict(network=name,device=d,reference_mhz=f,power_split=split,source_equivalent_w=p,
                    source_energy_mj=observed["module_equiv_mj"],enabled_idle_module_w=BACKGROUND+idle,
                    anchor_activity_w=active,required_activity_w_if_no_other_sources=residual,
                    conditional_activity_mj=residual*dt,required_anchor_fraction=residual/active,
                    minimum_extra_nonengine_w=max(0.,residual-active),
                    compatibility="below_idle" if residual<0 else "above_busy" if residual>active else "inside_span"))
    save(OUT,"power_compatibility",rows)
    nominal={(r["network"],r["device"]):r for r in rows if r["power_split"]=="nominal"}
    other=[]
    gpu,dla=(nominal["UNet",d] for d in ("gpu","dla"))
    gd,dd=(float(high["UNet",d]["latency_ms"]) for d in ("gpu","dla"))
    required_dla=gpu["conditional_activity_mj"]/dd
    other.append(dict(network="UNet",gpu_activity_if_zero_unmeasured_w=gpu["required_activity_w_if_no_other_sources"],
        dla_min_nonengine_w_for_anchor=dla["minimum_extra_nonengine_w"],
        dla_max_nonengine_w_to_preserve_gpu_advantage=dla["required_activity_w_if_no_other_sources"]-required_dla,
        dla_break_even_activity_w=required_dla,gpu_nominal_w=gpu["anchor_activity_w"],dla_nominal_w=dla["anchor_activity_w"],
        observed_dla_ms=dd,observed_gpu_ms=gd))
    save(OUT,"unet_conditional_break_even",other)
    for point in dict.fromkeys([*((n,1) for n in META),*points]):
        for (mode,r),case in CASES.items():
            if r!="1":
                continue
            for family in FAMILIES:
                for action in case["actions"]:
                    f=[action[d+"_mhz"] for d in ("gpu","dla")]
                    dt=[timing(point,d,rate,high,low) for d,rate in zip(("gpu","dla"),f)]
                    e=[dt[j]*duty_components("nominal",d,rate)[1]*power_weight(point[0],d,high,family)
                       for j,(d,rate) in enumerate(zip(("gpu","dla"),f))]
                    matches.append(dict(network=point[0],repeat=point[1],mode=mode,family=family,gpu_mhz=f[0],dla_mhz=f[1],
                        gpu_ms=dt[0],dla_ms=dt[1],dla_over_gpu_time=dt[1]/dt[0],gpu_activity_mj=e[0],dla_activity_mj=e[1],
                        gpu_over_dla_activity=e[0]/e[1],gpu_activity_advantage=int(e[0]<e[1]),
                        latency_band=int(10<=dt[0]<=20 and 20<=dt[1]<=40),same_energy_order=int(1/3<=e[0]/e[1]<=3)))
    save(OUT,"orin_opp_profiles",matches)
    score=[]
    for p in permutations(points,2):
        times=[timing(x,d,f,high,low) for x in p for d,f in (("gpu",918.),("dla",1408.))]
        ref=[p1_ref[t,d]["compute_ms"] for t in ("A","B") for d in ("GPU","NPU")]
        dist=sum(abs(np.log(x/y)) for x,y in zip(times,ref))
        score.append((float(dist),p,times))
    score.sort()
    selected={"frozen":ORIGINAL,
        "timing_match":next(p for v,p,t in score if all(x[0]!="UNet" for x in p)),
        "unet_match":next(p for v,p,t in score if p[1][0]=="UNet")}
    save(OUT,"pair_similarity",[dict(a_network=p[0][0],a_repeat=p[0][1],b_network=p[1][0],b_repeat=p[1][1],
        timing_distance=v,a_gpu_ms=t[0],a_dla_ms=t[1],b_gpu_ms=t[2],b_dla_ms=t[3],
        finite_selection=next((name for name,x in selected.items() if x==p),"")) for v,p,t in score])
    return selected


def resolved(key,pair,family,high,low):
    record=copy.deepcopy(CASES[key])
    for action in record["actions"]:
        for i,p in enumerate(pair):
            for j,d in enumerate(("gpu","dla")):
                f=action[d+"_mhz"]
                action["stage_second"][i][j][1]=timing(p,d,f,high,low)/1000
                action["increment_w"][i][j][1]*=power_weight(p[0],d,high,family)
    return record


def event_platform(key,record):
    p=Physical(CASES[key])
    for action in record["actions"]:
        g,d=p.lookup[action["gpu_mhz"],action["dla_mhz"]]
        p.dt[g,d]=action["stage_second"]
        p.w[g,d]=action["increment_w"]
    return p


def maximum_mix(model,ratio):
    upper=0
    for freq,usage,*_ in model.coefficients:
        coeff=np.column_stack((ratio[0]*usage[0]+ratio[1]*usage[2],usage[1]-usage[0],usage[3]-usage[2]))
        lhs=np.vstack((coeff,[-ratio[0],1,0],[-ratio[1],0,1]))
        run=linprog([-1,0,0],A_ub=lhs,b_ub=[1,1,1,1,0,0],bounds=(0,None),method="highs")
        assert run.success,freq
        upper=max(upper,int(np.floor(run.x[0]+1e-8)))
    for k in range(upper,0,-1):
        if model.grid(k*ratio[0],k*ratio[1]).allowed.any():
            return k
    return 0


def make_action(values):
    g,d,a,b=values
    return Action(float(g),float(d),int(a),int(b))


def check_static(model,key,rates,record):
    grid=model.grid(*rates)
    ids,p,t,m,q=choices(grid,key[1],record)
    flat=summarize(grid,ids,p,t,m,q,len(grid.quota),int(grid.capacity.sum()))
    if not len(ids):
        return flat,{}
    options={}
    for name,mask,order in (("energy",np.ones(len(ids),bool),np.lexsort((m,p))),
                            ("thermal",np.ones(len(ids),bool),np.lexsort((p,m))),
                            ("safe_energy",m<=TOL,np.lexsort((m,p)))):
        i=next((index for index in order if mask[index]),None)
        if i is not None:
            options[name]=make_action(grid.quota[ids[i]])
    return flat,options


def fallback_screen(model,fraction):
    model=copy.deepcopy(model)
    for f,u,en,w,base,cpu in model.coefficients:
        for gpu,dla in ((0,1),(2,3)):
            shift=u[dla,2]*fraction
            u[dla,2]-=shift
            u[dla,1]+=shift
            en[dla,2]*=1-fraction
            en[dla,1]+=shift*w[gpu,0]
            w[dla,0]=w[gpu,0]
    return model


def run():
    source_high,source_low=literature()
    legacy,old_network=p1()
    save(OUT,"original_p1_profiles",legacy)
    pair_selection=power_and_matches(source_high,source_low,legacy)
    write_json(OUT/"selected_pairs.json",pair_selection)
    static, caps, events, fallback, histories=[],[],[],[],[]
    for (mode,r),label in product(CASES,pair_selection):
        key=mode,r
        pair=pair_selection[label]
        defaults=resolved(key,pair,"uniform",source_high,source_low)
        native=CapacityModel(defaults)
        mx=maximum_mix(native,(1,1))
        rates={f"raw_b{n}":(40,n) for n in (20,40,60)}
        rates.update({f"norm_{n}":(int(mx*n/100),)*2 for n in (65,85,95)})
        if r=="0.75":
            for a,b in ((2,1),(1,1),(2,3)):
                k=mx if (a,b)==(1,1) else maximum_mix(native,(a,b))
                caps.append(dict(pair=label,mode=mode,a_ratio=a,b_ratio=b,scale_max=k,a_max=a*k,b_max=b*k))
        for family in FAMILIES:
            records=defaults if family=="uniform" else resolved(key,pair,family,source_high,source_low)
            model=CapacityModel(records)
            problem=event_platform(key,records)
            meta=dict(mode=mode,rpa=r,pair=label,power_family=family)
            if label=="frozen" and family=="uniform":
                for original,new in zip(CASES[key]["actions"],records["actions"]):
                    assert np.allclose(original["stage_second"],new["stage_second"],atol=1e-12,rtol=0)
            opts={}
            for case,rate in rates.items():
                row,opts[case]=check_static(model,key,rate,records)
                static.append(meta | dict(case=case,a=rate[0],b=rate[1]) | row)
            for frac,target in product((.05,.10),("raw_b40","norm_95")):
                rate=rates[target]
                row,_=check_static(fallback_screen(model,frac),key,rate,records)
                fallback.append(meta | dict(case=target,fallback_time_share=frac,a=rate[0],b=rate[1]) | row)
            warm=None
            for name in ("norm_65","raw_b20"):
                for candidate in dict.fromkeys(opts[name].values()):
                    checked=period(problem,rates[name],candidate,startup=True)
                    if "temperature" in checked:
                        warm=checked
                        break
                if warm:
                    break
            if warm:
                histories.append(meta | (warm | {"action":warm["action"].__dict__}))
            else:
                histories.append(meta | dict(status="no_certified_history_in_menu"))
            flows={"norm85":(("norm_85",16),),"norm95":(("norm_95",16),),
                   "norm_switch":(("norm_65",8),("norm_95",8)),"raw_b40":(("raw_b40",16),)}
            for flow,parts in flows.items():
                for entry,h in (("idle",None),("warm",warm)):
                    if entry=="warm" and h is None:
                        events.append(meta | dict(flow=flow,entry=entry,status="history_unavailable"))
                        continue
                    p=Replay(problem,tuple((*rates[name],seconds) for name,seconds in parts),h)
                    recipes={}
                    for policy in ("energy","thermal","safe_energy"):
                        keys=[opts[name].get(policy) for name,_ in parts]
                        if all(keys):
                            q=tuple(a for a,(_,n) in zip(keys,parts) for _ in range(n))
                            recipes.setdefault(q,[]).append(policy)
                    if not recipes:
                        events.append(meta | dict(flow=flow,entry=entry,status="no_static_candidate"))
                    for recipe,roles in recipes.items():
                        outcome,_=p.check(p.make(recipe),certify=True)
                        if outcome.get("independent"):
                            assert outcome["independent"]==outcome["status"]
                        events.append(meta | dict(flow=flow,entry=entry,roles="|".join(roles),
                                                  recipe="|".join(a.text for a in recipe)) | outcome)
            print(mode,r,label,family,"completed",flush=True)
    save(OUT,"static_envelope",static)
    save(OUT,"capacity_normalization",caps)
    save(OUT,"event_certificates",events)
    save(OUT,"fallback_heat_sensitivity",fallback)
    write_json(OUT/"histories.json",histories)
    write_json(OUT/"thermal_comparison.json",{"P1":{"C":old_network["C"],"G":old_network["G"]},
        "Orin":{f"{m}_{r}":{"C":x["capacity_j_per_k"],"G":x["thermal_conductance_w_per_k"]} for (m,r),x in CASES.items()}})


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("stage",choices=("profiles","screen"))
    if p.parse_args().stage=="profiles":
        hi,lo=literature()
        raw,_=p1()
        print(power_and_matches(hi,lo,raw))
    else:
        run()
