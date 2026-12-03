"""Enumerate all registered integer quotas and model-permitted frequencies."""

import argparse
from collections import Counter
from itertools import product
import json

import numpy as np

from platform32 import (Electrical, EPS, LIMIT, NODE, REG, RESULTS, TREF, describe,
                        electrical_specs, heat_net, save)


def scope_mask(grid, scope):
    if scope is None:
        return np.ones(len(grid["a"]),dtype=bool)
    return (grid["gpu"]==scope[0]) & (grid["dla"]==scope[1])


def electrothermal(el, grid, selected, net, bypass):
    watts = el.heat(grid, selected, bypass)
    t, q = net.steady(watts,el.alpha)
    residual = np.max(abs((t-net.ambient) @ net.g - q))
    assert residual < 1e-7
    assert np.all(t >= net.ambient-EPS) and np.all(q >= 0)
    assert np.max(abs((t-net.ambient) @ net.g.sum(axis=1) - q.sum(axis=1)))<1e-8
    assert np.all(t[:,:3]>=t[:,3,None]-EPS)
    assert np.all(t[:,3]>=t[:,4]-EPS) and np.all(t[:,4]>=t[:,5]-EPS)
    if el.alpha:
        assert np.linalg.eigvalsh(net.g-np.diag(el.alpha*watts.max(axis=0)))[0]>0
    return q.sum(axis=1), t, float(residual)


def choices(energy,t):
    hot = t[:,:3].max(axis=1)
    margin = np.max(t-LIMIT,axis=1)
    e_order = np.lexsort((hot,margin,energy))
    cool_order = np.lexsort((energy,t[:,4],hot))
    safe_order = e_order[margin[e_order] <= EPS]
    ties = np.flatnonzero(energy-energy.min()<=REG["steady"]["tied_energy_j_abs"])
    best = ties[np.argmin(margin[ties])]
    safest = int(np.argmin(margin))
    return hot,margin,e_order,cool_order,safe_order,ties,int(best),safest


def point(grid, i, e, t, prefix=""):
    info = describe(grid,i)
    info.update(energy_j=e, hotspot_c=max(t[:3]), margin_to_limit_k=-max(t-LIMIT))
    info.update({name+"_c":v for name,v in zip(NODE,t)})
    info.update({name+"_util":v for name,v in zip(("pre","gpu","dla","post"),grid["u"][i])})
    return {prefix+k:v for k,v in info.items()}


def summarize(key, grid, scope, selected, energy, temp, residual):
    in_scope = scope_mask(grid,scope)
    count = int(in_scope.sum())
    feasible = int((grid["cap"] & in_scope).sum())
    row = dict(**key,total_quotas=count,capacity_quotas=feasible,power_rejected=feasible-len(selected),
               admissible=len(selected))
    if not len(selected):
        row.update(category="D",safe_quotas=0,
                   d_reason="power" if feasible else "capacity")
        return row,[]
    hot,margin,e_order,cool_order,safe_order,ties,best,safest = choices(energy,temp)
    n_safe = len(safe_order)
    row.update(category=("A" if margin[best]<=EPS else "B" if n_safe else "C"),
               safe_quotas=n_safe,safe_fraction=n_safe/len(selected),residual_w=residual,
               tied_energy_count=len(ties),tied_safe_count=int(np.sum(margin[ties]<=EPS)),
               tied_hot_min_c=min(hot[ties]),tied_hot_max_c=max(hot[ties]),
               tied_ttp_min_c=min(temp[ties,4]),tied_ttp_max_c=max(temp[ties,4]),
               safe_count_at_official99=int(np.sum((hot<=99+EPS)&(temp[:,4]<=80+EPS))),
               min_energy_increase_j=energy[safe_order[0]]-energy.min() if n_safe else None,
               potential_hot_reduction_k=hot[best]-hot[cool_order[0]])
    for label,i in (("energy_",best),("cool_",cool_order[0]),("margin_",safest)):
        row.update(point(grid,selected[i],energy[i],temp[i],label))
    if n_safe:
        i = safe_order[0]
        row.update(point(grid,selected[i],energy[i],temp[i],"safe_"))
    front = []
    best_temp = float("inf")
    # Collapse equal objective pairs to one representative, preferring lower TTP.
    for i in np.lexsort((temp[:,4],hot,energy)):
        if hot[i] < best_temp-EPS:
            front.append(selected[i])
            best_temp = hot[i]
    return row,front


def run(output):
    from pareto import pack
    references, anchor_rows = [], []
    for mode,power,timing,fb in electrical_specs():
        if mode!="maxn" or fb:
            continue
        for clock in ("r36","r35"):
            el = Electrical(mode,power,timing,fb,clock)
            low = REG["reference_low"]
            for ref in REG["anchors"]:
                task,dev = ref["task"],ref["engine"]
                for is_low in (False,True):
                    cfg = REG["modes"]["maxn"]
                    f_lo = low["gpu_r35"] if clock=="r35" and dev=="gpu" else low[dev]
                    f = f_lo if is_low else max(cfg[dev])
                    dt = el.latency(task,dev,f,low["tpc"] if is_low else cfg["tpc"],
                                    low["emc"] if is_low else cfg["emc"])
                    full,bg,idle,act = el.source_power(task,dev,f,is_low)
                    observed = ref["ms"][int(is_low)]
                    assert abs(dt-observed)<1e-10
                    anchor_rows.append(dict(task=task,device=dev,clock_hypothesis=clock,power=power,timing=timing,
                        mode="15W" if is_low else "MAXN",freq_mhz=f,measured_emulated_ms=observed,predicted_ms=dt,
                        latency_residual_ms=dt-observed,proxy_w=full,proxy_mj=ref["gmac"]/ref["efficiency"][int(is_low)]*1000,
                        conditional_background_w=bg,conditional_idle_w=idle,conditional_activity_w=act,
                        candidate_sum_w=bg+idle+act,power_proxy_residual_w=bg+idle+act-full,
                        freq_exponent=el.timing_model(task,dev)[3]))
    save(output,"anchor_residuals",anchor_rows)
    heat = REG["heat"]
    for family,rpa,scale in product(heat["local"],REG["external_resistance"],heat["capacity_scale"]):
        net = heat_net(family,rpa,50,scale)
        root = np.sqrt(net.c)
        eig = np.linalg.eigvalsh(net.g / np.outer(root,root))
        assert np.all(eig>0) and np.all(net.c>0) and np.all(net.balanced_shares>=0)
        target = [heat["reference_balanced"],heat["reference_concentrated"]]
        for index,source in enumerate([net.balanced_shares,*np.eye(6)[:3]]):
            temp,q = net.steady(40*source)
            effective = (max(temp[:3])-temp[4])/40
            assert np.isclose(temp[4],50+40*rpa) and np.isclose(q.sum(),40)
            assert np.isclose((temp-50) @ net.g.sum(axis=1),40)
            if index==0:
                assert np.isclose(effective,target[0])
            else:
                assert np.isclose(effective,heat["common"]+net.local_r[index-1])
            references.append(dict(family=family,rpa=rpa,capacity_scale=scale,
                reference=("balanced","cpu_only","gpu_only","dla_only")[index],
                effective_jp=effective,concentrated_max=heat["common"]+max(net.local_r),
                tau_fast_s=1/eig[-1],tau_slow_s=1/eig[0],Ctotal=net.c.sum(),
                **{f"power_{name}_share":s for name,s in zip(NODE,source)},
                **{f"{name}_c":t for name,t in zip(NODE,temp)}))
        assert np.isclose(heat["common"]+max(net.local_r),target[1])
    save(output,"thermal_reference_checks",references)

    summary = []
    model_combos = list(product(heat["local"],heat["background_ttp_fraction"],
                                REG["ambient_c"],REG["external_resistance"]))
    networks = {(family,ambient,rpa):heat_net(family,rpa,ambient)
                for family,_,ambient,rpa in model_combos}
    counting = Counter()
    for mode,power in product(REG["modes"],REG["power_cases"]):
        rows,fronts = [],[]
        for timing,fb,load in product(REG["latency_cases"],(False,True),REG["loads_b"]):
            el = Electrical(mode,power,timing,fb)
            grid = el.capacity(load)
            valid = np.flatnonzero(grid["cap"] & grid["budget"])
            scopes = [None,*el.op["fixed"]]
            subset = {str(s):scope_mask(grid,s)[valid] for s in scopes}
            for family,bypass,ambient,rpa in model_combos:
                if len(valid):
                    energy,temp,residual = electrothermal(el,grid,valid,networks[family,ambient,rpa],bypass)
                else:
                    energy,temp,residual = np.empty(0), np.empty((0,6)),0
                for s in scopes:
                    keep = subset[str(s)]
                    key = dict(mode=mode,power=power,timing=timing,fallback=int(fb),
                               b_per_s=load,thermal=family,bypass=bypass,ambient_c=ambient,rpa=rpa,
                               scope="full" if s is None else f"{s[0]}/{s[1]}")
                    row,front = summarize(key,grid,s,valid[keep],energy[keep],temp[keep],residual)
                    rows.append(row)
                    fronts.append(dict(**key,count=len(front),domain_size=len(grid['a']),
                                       mask=pack(front,len(grid['a']))))
                    counting[mode,power,s is None,row["category"]] += 1
        save(output,f"steady_{mode}_{power}",rows,True)
        # Archive every nondominated objective pair, partitioned by OPP scope.
        save(output,f"front_{mode}_{power}",fronts,True)
        summary.extend(rows)
        print(mode,power,len(rows),sum(f['count'] for f in fronts),flush=True)
    save(output,"steady_counts",[dict(mode=k[0],power=k[1],scope="full" if k[2] else "fixed",
                                      category=k[3],count=v) for k,v in counting.items()])
    print(json.dumps(dict(rows=len(summary),anchor_rows=len(anchor_rows),reference_rows=len(references))))
    return summary


if __name__=="__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--output",type=lambda s:RESULTS.parent/s,default=RESULTS)
    run(parser.parse_args().output)
