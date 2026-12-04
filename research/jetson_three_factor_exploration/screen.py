"""Shared fixed receipts and steady-state capacity screening."""

from collections import defaultdict
from itertools import combinations, product
import sys

import numpy as np

from physics import HERE, OUT, REG, RPA, Plant, catalog, key
from cross_validation import (LIMITS, Replay, csv_rows, decode, model_data, phase_book,
                              recipe_text, save, weak_nonthermal_proof, action)
from thermal import verify_schedule

ARCHIVE=HERE.parent/"jetson_task_thermal_cross_validation"/"results"
ROLES=("nominal","r3","t055","freq","joint","r976")


def representative():
    settings,h=catalog()
    return {n:settings[k] for n,k in zip(ROLES,[key(.96,h,"zero"),key(3,h,"zero"),
        key(.96,.55,"zero"),key(.96,h,"resnet_mean008"),key(3,.55,"resnet_mean008"),key(9.76,h,"zero")])}


def stock():
    data=defaultdict(dict)
    for r in csv_rows(ARCHIVE/"events.csv.gz"):
        if r["power_family"]!="uniform" or r["rpa"]!=RPA or not r["recipe"]:
            continue
        if r["status"] not in {"safe","hot","power"}:
            continue
        group=data[r["pair"],r["mode"],r["flow"]]
        group.setdefault(r["recipe"],set()).update(r["roles"].split("|"))
    return data


def static(plant, grid, a,b,meta):
    idx=np.flatnonzero(grid.capacity)
    q=grid.heat[idx]
    peak=grid.peak[idx].copy()
    temperature=np.zeros_like(q)
    energy=q.sum(1)
    for j,f in enumerate(plant.f):
        mask=grid.quota[idx,0]==f
        temperature[mask]=plant.steady(q[mask],j)
        extra=plant.beta[j]*(temperature[mask,1]-70)
        peak[mask]+=extra
        energy[mask]+=extra
    margin=np.max(temperature-LIMITS,axis=1)
    valid=np.flatnonzero(peak<=40+1e-8)
    safe=valid[margin[valid]<=1e-8]
    data=meta|dict(a=a,b=b,capacity=len(idx),admissible=len(valid),safe=len(safe),category="no_capacity_or_power")
    if not len(valid):
        return data
    opt=valid[np.lexsort((margin[valid],energy[valid]))[0]]
    hot=valid[np.lexsort((energy[valid],temperature[valid,:3].max(1)))[0]]
    data["category"]="lowest_safe" if margin[opt]<=1e-8 else "alternative" if len(safe) else "no_constant_safe"
    groups=[("lowest",opt),("coolest",hot)]
    if len(safe):
        groups.append(("lowest_safe",safe[np.argmin(energy[safe])]))
    for tag,n in groups:
        data.update({tag+"_action":action(grid.quota[idx[n]]).text,tag+"_avg_w":energy[n],
                     tag+"_peak_c":max(temperature[n,:3]),tag+"_plate_c":temperature[n,4],
                     tag+"_gpu_w":q[n,1]+plant.beta[plant.index(grid.quota[idx[n],0])]*(temperature[n,1]-70),
                     tag+"_dla_w":q[n,2]})
    return data


def windows(plant,replay,plan,initial,meta,length):
    rows=[]
    for start in np.arange(0,replay.horizon,length):
        led=plant.slices(replay,plan,start,start+length)
        finish, verdict,lo,hi,_=plant.calc(led,initial)
        a,b,q,k=led
        avg=(b-a)@q/length
        expected=np.zeros(6)
        beta=(b-a)@plant.beta[k]/length
        g=plant.g.copy()
        g[1,1]-=beta
        avg[1]+=beta*(plant.ambient-70)
        steady=np.linalg.solve(g,avg)
        rates,v=np.linalg.eigh(-g/np.outer(plant.root,plant.root))
        expected=(steady+((((initial-plant.ambient-steady)*plant.root)@v)*np.exp(length*rates))@v.T/plant.root)+plant.ambient
        rows.append(meta|dict(window_s=length,start_s=start,endpoint_error_c=np.max(abs(expected-finish)),
            signed_gpu_error_c=expected[1]-finish[1],underestimate_gpu_peak_c=hi[1]-max(expected[1],initial[1]),
            true_margin_c=np.max(hi-LIMITS),forecast_margin_c=np.max(np.maximum(expected,initial)-LIMITS),status=verdict["status"]))
        initial=finish
    return rows


def run(pair,mode):
    settings,h=catalog()
    roles={s.name:n for n,s in representative().items()}
    _,capacity,platforms=model_data(pair,"uniform",mode,RPA)
    platform=platforms["frozen"]
    book=phase_book(pair,mode)
    recipes=stock()
    electrical={}
    missing={}
    for flow in REG["flows"]:
        phases=book[flow]
        replay=Replay(platform,phases)
        bound=weak_nonthermal_proof(platform,phases)
        plans=[]
        for recipe,tags in sorted(recipes[pair,mode,flow].items()):
            plan=replay.make(decode(recipe))
            slack=float(verify_schedule(plan,deadline_relevant=False))
            plans.append((recipe,"|".join(sorted(tags)),plan,slack))
        electrical[flow]=(replay,plans)
        missing[flow]=bound
    rates={tuple(p[:2]) for f in REG["flows"] for p in book[f]}
    grids={rate:capacity.grid(*rate) for rate in rates}
    fixed,static_rows,summary,trace,independent,approx=[],[],[],[],[],[]
    bycase={}
    for case,ambient in product(settings.values(),REG["ambient_C"]):
        plant=Plant(platform,case,mode,ambient)
        meta=dict(model=case.name,role=roles.get(case.name,""),r=case.r_target,half_s=case.half_target,
                  feedback=case.beta,pair=pair,mode=mode,ambient_C=ambient)
        for (a,b),grid in sorted(grids.items()):
            static_rows.append(static(plant,grid,a,b,meta))
        for flow,(replay,plans) in electrical.items():
            ctx=meta|dict(flow=flow)
            available=[]
            for j,(recipe,tags,plan,slack) in enumerate(plans):
                row=ctx|dict(recipe=recipe,roles=tags,slack_s=slack)
                if slack<-1e-9:
                    fixed.append(row|dict(status="deadline"))
                    continue
                L=plant.slices(replay,plan,0,replay.horizon+replay.tail)
                is_trace=(mode=="maxn" and ambient==35 and flow.endswith("forward") and case.name in roles and j==0)
                z,result,lo,hi,trajectory=plant.qualify(L,trace=is_trace)
                nominal=float((L[1]-L[0])@L[2].sum(1))
                if case.beta=="zero":
                    assert abs(nominal-result["energy_j"])<1e-7
                row.update(result,nominal_j=nominal)
                if len(book[flow])>1:
                    seam=book[flow][0][-1]
                    _,reset,_,_,_=plant.qualify(plant.slices(replay,plan,seam,replay.horizon+replay.tail))
                    _,prefix,_,_,_=plant.qualify(plant.slices(replay,plan,0,seam))
                    row.update(reset_hot_c=max(prefix["hot_hi_c"],reset["hot_hi_c"]),
                        reset_energy_j=prefix["energy_j"]+reset["energy_j"],
                        reset_class=(prefix["status"] if prefix["status"]!="safe" else reset["status"]))
                available.append(row)
                fixed.append(row)
                if is_trace:
                    t,p=trajectory
                    for tick in np.r_[np.arange(0,16.01,.05),16.3]:
                        v=p[np.argmin(abs(t-tick))]
                        trace.append(ctx|dict(time_s=tick,gpu=v[1],dla=v[2],plate=v[4],recipe=recipe))
                if case.name in roles and ambient==35 and j==0 and flow.endswith("forward"):
                    check=plant.independent(L)
                    err=abs(check["independent_energy_j"]-row["energy_j"])
                    assert err<2e-6 and check["independent"]==row["status"],(ctx,err,result,check)
                    independent.append(ctx|check|dict(recipe=recipe,error_j=err))
                if (case.beta=="zero" and case.r_target==.96 and flow.endswith("forward") and
                    mode=="maxn" and ambient==50 and j==0):
                    for l in (.25,1.):
                        approx.extend(windows(plant,replay,plan,plant.initial,ctx,l))
            power=[v for v in available if v["status"]!="power"]
            safe=[v for v in power if v["status"]=="safe"]
            row=ctx|dict(menu_size=len(plans),deadline_pass=len(available),power_pass=len(power),safe=len(safe),
                         capacity_proof=bool(missing[flow]["proved_nonthermal_infeasible"]))
            row["category"]="proved_nonthermal_infeasible" if row["capacity_proof"] else "no_menu_witness"
            if power:
                low=min(power,key=lambda d:d["energy_j"])
                cool=min(power,key=lambda d:d["hot_hi_c"])
                row["category"]="lowest_safe" if low["status"]=="safe" else "alternative" if safe else "no_menu_safe"
                row.update(lowest_recipe=low["recipe"],lowest_j=low["energy_j"],lowest_c=low["hot_hi_c"],
                           coolest_recipe=cool["recipe"],coolest_j=cool["energy_j"],coolest_c=cool["hot_hi_c"])
                if safe:
                    best=min(safe,key=lambda d:d["energy_j"])
                    row.update(best_recipe=best["recipe"],best_safe_j=best["energy_j"],best_safe_c=best["hot_hi_c"])
            summary.append(row)
            bycase[case.name,ambient,flow]=available
    order=[]
    for case in settings.values():
        zero=key(case.r_target,case.half_target,"zero")
        if case.beta=="zero" or zero not in settings:
            continue
        for ambient,flow in product(REG["ambient_C"],REG["flows"]):
            prev={r["recipe"]:r for r in bycase[zero,ambient,flow]}
            changed={r["recipe"]:r for r in bycase[case.name,ambient,flow]}
            assert prev.keys()==changed.keys()
            turns=[]
            for a,b in combinations(prev,2):
                d=prev[a]["energy_j"]-prev[b]["energy_j"]
                e=changed[a]["energy_j"]-changed[b]["energy_j"]
                if d*e<0 and min(abs(d),abs(e))>REG["ranking_tolerance_J"]:
                    turns.append((a,b,d,e))
            ids=dict(pair=pair,mode=mode,model=case.name,baseline=zero,feedback=case.beta,ambient_C=ambient,flow=flow)
            edges=sum(prev[r]["status"]!=changed[r]["status"] for r in prev)
            witness=max(turns,key=lambda row:abs(row[2]-row[3])) if turns else ("","","","")
            order.append(ids|dict(n=len(prev),inversions=len(turns),status_changes=edges,a=witness[0],b=witness[1],
                                  delta_before=witness[2],delta_after=witness[3]))
    for name,data in dict(steady=static_rows,fixed=fixed,screen=summary,trajectories=trace,
                          independent=independent,ranks=order,predictor=approx).items():
        save(OUT/f"{name}_{pair}_{mode}.csv.gz",data)
    print(pair,mode,len(static_rows),len(fixed),len(summary),flush=True)


if __name__=="__main__":
    if len(sys.argv)>1:
        run(*sys.argv[1:])
    else:
        for axes in product(REG["profiles"],REG["modes"]):
            run(*axes)
