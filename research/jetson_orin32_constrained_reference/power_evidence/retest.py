"""Re-enumerate frozen load and thermal grids against 32 GB module anchors."""

import argparse
from collections import Counter
from itertools import product
import json

from power import OUT, FAMILIES, POWER_LABELS, CONTROL, electrical, write_evidence

import numpy as np
from audit import csv_rows
from platform32 import EPS, LIMIT, REG, RESULTS, TREF, heat_net, save
from steady import choices, electrothermal, scope_mask

DOMAINS=("full","low_fixed","middle_fixed","high_fixed")
BOUNDARY=("mode","power","timing","fallback","b_per_s","thermal","bypass","ambient_c","rpa")
OLD_MATRIX={mode:dict(zip(("full",*(f"{g}/{d}" for g,d in REG["modes"][mode]["fixed"])),DOMAINS))
            for mode in REG["modes"]}


def row_key(row):
    return (row["mode"],row["power"],row["timing"],int(row["fallback"]),int(row["b_per_s"]),
            row["thermal"],float(row["bypass"]),float(row["ambient_c"]),float(row["rpa"]),row["domain"])


def old_evidence():
    all_rows={}
    for mode,label in product(REG["modes"],POWER_LABELS):
        for row in csv_rows(RESULTS/f"steady_{mode}_{label}.csv.gz"):
            row["domain"]=OLD_MATRIX[mode][row["scope"]]
            all_rows[row_key(row)] = row
    assert len(all_rows)==31104
    assert sum(row["domain"]=="full" and row["category"]=="B" for row in all_rows.values())==32
    assert sum(row["domain"]=="full" and row["category"]=="B" and float(row["rpa"])==0.75
               for row in all_rows.values())==8
    return all_rows


def summarize(grid,ids,en,t,mask):
    row=dict(capacity=int(np.count_nonzero(grid["cap"] & mask)),admissible=len(ids),safe_quotas=0)
    if not len(ids):
        return row|dict(category="D",d_reason="power" if row["capacity"] else "capacity")
    hot,margin,_,cold,safe,ties,best,safest=choices(en,t)
    row.update(category="A" if margin[best]<=EPS else "B" if len(safe) else "C",
               safe_quotas=len(safe),safe_fraction=len(safe)/len(ids),
               tied=len(ties),tied_safe=int(np.sum(margin[ties]<=EPS)),
               tied_hot_spread_c=float(np.ptp(hot[ties])),best_margin_k=-margin[best],
               lowest_hot_c=hot[cold[0]],highest_margin_k=-margin[safest],
               best_hot_99_category=("A" if (hot[best]<=99+EPS and t[best,4]<=80+EPS) else
                                     "B" if np.any((hot<=99+EPS)&(t[:,4]<=80+EPS)) else "C"),
               extra_j=en[safe[0]]-en.min() if len(safe) else None)
    for label,i in (("energy",best),("safe",safe[0] if len(safe) else None)):
        if i is not None:
            j=ids[i]
            row.update({label+"_"+field:value for field,value in (
                ("j",en[i]),("hot_c",hot[i]),("ttp_c",t[i,4]),("gpu",grid["gpu"][j]),
                ("dla",grid["dla"][j]),("a_dla",grid["a"][j]),("b_dla",grid["b"][j]),
                ("estimated_envelope_w",grid["envelope"][j]))})
    return row


def source_audit(el,grid,valid,net,bypass,en,t):
    sampled=valid[::359]
    if not len(sampled):
        return 0.
    p=el.heat(grid,sampled,bypass)
    x=t[::359]
    module_per_node=p*(1+el.alpha*(x-TREF))
    rpa=np.linalg.inv(net.g)[4,4]
    plate=net.ambient+rpa*module_per_node.sum(axis=1)
    inner=plate+REG["heat"]["common"]*module_per_node[:,:4].sum(axis=1)
    ideal=inner[:,None]+net.local_r*module_per_node[:,:3]
    error=max(np.max(abs(en[::359]-module_per_node.sum(axis=1))),
              np.max(abs(plate-x[:,4])), np.max(abs(ideal-x[:,:3])))
    assert error<1e-8
    return float(error)


def result_note(old,new):
    if old=="B":
        return "retained" if new=="B" else "disappeared"
    return "new" if new=="B" else "neither"


def run(output):
    write_evidence(output)
    olds=old_evidence()
    all_new={}
    matched_focus=[]
    contrasts=Counter()
    maxima=Counter()
    count=Counter()
    heat = REG["heat"]
    model_combos=list(product(heat["local"],heat["background_ttp_fraction"],
                              REG["ambient_c"],REG["external_resistance"]))
    nets={(family,ambient,rpa):heat_net(family,rpa,ambient) for family,_,ambient,rpa in model_combos}
    nmax=0.
    for family,mode in product((*FAMILIES,CONTROL),REG["modes"]):
        matched=[]
        for power,timing,fb,load in product(POWER_LABELS,REG["latency_cases"],(False,True),REG["loads_b"]):
            el=electrical(mode,family,power,timing,fb)
            grid=el.capacity(load)
            valid=np.flatnonzero(grid["cap"] & grid["budget"])
            scopes=dict(zip(DOMAINS,[None,*el.op["fixed"]]))
            masks={name:scope_mask(grid,freq) for name,freq in scopes.items()}
            subsets={n:m[valid] for n,m in masks.items()}
            for thermal,bypass,ambient,rpa in model_combos:
                net=nets[thermal,ambient,rpa]
                if len(valid):
                    en,t,res=electrothermal(el,grid,valid,net,bypass)
                    nmax=max(nmax,res,source_audit(el,grid,valid,net,bypass,en,t))
                else:
                    en,t,res=np.empty(0),np.empty((0,6)),0.
                for domain,scope in scopes.items():
                    keep=subsets[domain]
                    key=(mode,power,timing,int(fb),load,thermal,bypass,ambient,rpa,domain)
                    old=olds[key]
                    row=summarize(grid,valid[keep],en[keep],t[keep],masks[domain])
                    prefix=dict(zip((*BOUNDARY,"domain"),key))
                    changes=dict(old_category=old["category"],old_scope=old["scope"],
                                 new_scope="full" if scope is None else f"{scope[0]}/{scope[1]}",
                                 change=result_note(old["category"],row["category"]))
                    new=prefix|changes|row
                    matched.append(new)
                    all_new[family,key]=row
                    count[family,mode,domain,row["category"]] += 1
                    contrasts[family,mode,domain,old["category"],row["category"],rpa] += 1
                    if "best_margin_k" in row and domain=="full":
                        k=(family,rpa)
                        maxima[k]=max(maxima.get(k,-np.inf),-row["best_margin_k"])
                    if domain=="full" and (old["category"]=="B" or row["category"]=="B"):
                        matched_focus.append(dict(family=family,**new,
                            old_hot_c=old["energy_hotspot_c"],old_ttp_c=old["energy_ttp_c"],
                            old_energy_j=old["energy_energy_j"],old_safe_quotas=old["safe_quotas"]))
        save(output,f"matched_{family}_{mode}",matched,True)
        print(family,mode,len(matched),dict(Counter(r["category"] for r in matched if r["domain"]=="full")),flush=True)
    save(output,"full_positive_changes",matched_focus)
    save(output,"transitions",
         [dict(family=f,mode=m,domain=d,old=o,new=n,rpa=r,count=c)
          for (f,m,d,o,n,r),c in sorted(contrasts.items())])
    cross=[]
    for key,old in olds.items():
        if old["domain"]!="full" or old["category"]!="B":
            continue
        for family,case in product(FAMILIES,POWER_LABELS):
            new_key=(key[0],case,*key[2:])
            row=all_new[family,new_key]
            cross.append(dict(family=family,old_power=key[1],**dict(zip((*BOUNDARY,"domain"),new_key)),
                              is_matched_power=int(case==key[1]),rpa_boundary=int(key[8]==0.75),**row))
    save(output,"original_32_crossed_power",cross)
    info=dict(old_rows=len(olds),comparisons=len(all_new),original_positive_cases=32,original_design_boundary_cases=8,
              independent_steady_residual_max=nmax,
              full_counts=[dict(family=k[0],mode=k[1],category=k[3],count=v)
                           for k,v in sorted(count.items()) if k[2]=="full"],
              max_energy_only_exceedance_k=[dict(family=f,rpa=r,violation_k=v)
                                           for (f,r),v in sorted(maxima.items())])
    (output/"retest_checks.json").write_text(json.dumps(info,indent=2,sort_keys=True)+"\n",
                                            encoding="utf-8",newline="\n")
    assert len(all_new)==len(olds)*4
    proof=next(r for r in cross if r["rpa_boundary"])
    assert proof["b_per_s"]==60


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--output",type=lambda s:OUT.parent/s,default=OUT)
    run(p.parse_args().output)
