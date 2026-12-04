"""Predeclared independent flows, matched permission pools, and frozen timed arms."""
from collections import defaultdict
from functools import lru_cache
from types import SimpleNamespace
import json

import numpy as np

import campaign
from electrics import electric
from frequency import gate

from boundary_core import (CENTRAL,FLOW,LIMITS,PAIR,Engine,build,classify,
                           coefficients,history,linear_result,parent,tape_power,with_history)
from data_boundary import HERE,OUT,PRE,R,digest,pack,read,save,write
from pool_boundary import pool
from sensitivity import near_reference

class AdaptedInputs:
    """Use fresh per-permission proposal rows, keeping the frozen 24-action cap."""
    def __init__(self,case,model,profile,gamma,feedback):
        self.case=case
        self.model=model
        self.profile=profile
        self.gamma=gamma
        self.feedback=feedback
        self.variants={model.id:SimpleNamespace(name=model.id,profile=profile,gamma=gamma,feedback=feedback)}
        pair,p=case["pair"],case["permission"]
        phases,rows,_,_=pool(pair,case["flow"],p)
        self.recipes=[dict(pair=pair,flow=case["flow"],permission=p,s="16",common="True",
                           phases=pack(phases),actions=pack(r["seq"])) for r in rows if r["timing_legal"]]
        from pool_boundary import stage_proposals
        self.stage=list(parent().stage)
        for count,_ in phases:
            menu,_=stage_proposals(pair,p,count)
            self.stage.extend(dict(pair=pair,permission=p,A=str(count[0]),B=str(count[1]),
                           role="fresh_"+role,action=pack(a)) for role,a in sorted(menu.items()))

    @lru_cache(maxsize=8)
    def engine(self,pair,permission,name):
        return Engine(self.model,pair,permission,self.profile,self.gamma,self.feedback)

    @lru_cache(maxsize=8)
    def entry(self,pair,p,name,ambient,warm):
        if not warm:
            return np.full(6,float(ambient)),{}
        e=self.engine(pair,p,name)
        theta,rec=history(e,pair,p,self.profile,self.gamma,ambient)
        return theta,dict(history_hot_hi_C=rec["hot_hi_C"],history_pcb_C=rec["pcb_C"])

def condition(name,pair,flow,permission,spec,stratum,ambient=50,limit=80,inlet="history60",topology=None):
    route,t,f,e=spec
    model=build(t,f,e,route,topology)
    return dict(pair=pair,flow=flow,s="16",permission=permission,setting=model.id,route=route,
       ambient_C=int(ambient),limit_C=int(limit),entry=inlet,model_kind=name,stratum=stratum,
       spec=pack(spec),topology=topology or "")

def get_model(c):
    route,t,f,e=json.loads(c["spec"])
    return build(t,f,e,route,c["topology"] or None)

def probe(c):
    m=get_model(c)
    temp=int(c["ambient_C"])
    perm,pair=c["permission"],c["pair"]
    gamma,fb=coefficients(c["stratum"])
    study=AdaptedInputs(c,m,CENTRAL,gamma,fb)
    eng=study.engine(pair,perm,m.id)
    init,proof=history(eng,pair,perm,CENTRAL,gamma,temp)
    if c["entry"]=="cold":
        proof=None
        init=np.full(6,float(temp))
    phases,seqs,counts,_=pool(pair,c["flow"],perm)
    bank=[]
    for row in seqs:
        if not row["timing_legal"]:
            continue
        data,s=tape_power(pair,perm,phases,row["seq"],CENTRAL,gamma)
        if fb=="zero":
            rec,_,_=linear_result(eng,data,init,temp)
        else:
            rec,_,_=eng.result(data,init,temp)
        z=with_history(rec,proof,"exact")
        bank.append(dict(candidate=row["candidate"],actions=pack(row["seq"]),slack_ms=s*1000,
                          timing_switch_frame_s=float(data[1][-1]),**z))
    rank=[c|classify(bank,k) for k in LIMITS]
    return rank,[c|b for b in bank],seqs,counts

def frozen_pick():
    ref=near_reference()
    hypotheses=[]
    for name,pair,flow,p in R["confirmation"]["cases"]:
        if name=="C2":
            c=condition(name,pair,flow,p,("open",8.,.5,.6),"C2_electrical")
        elif name=="compatible":
            c=condition(name,pair,flow,p,("compatible",.25,0.,1.),"central",topology="symmetric")
        else:
            if not ref:
                continue
            spec=(ref["route"],float(ref["dla_K_W"]),float(ref["local_fraction"]),float(ref["external_K_W"]))
            c=condition(name,pair,flow,p,spec,ref["stratum"],int(ref["ambient_C"]),int(ref["limit_C"]),
                        ref["inlet"])
        hypotheses.append(c)
    # A paired comparison uses a common inlet policy. Histories are generated separately under each permission.
    bad={}
    for c in hypotheses:
        if c["entry"]=="history60":
            m=get_model(c)
            gamma,fb=coefficients(c["stratum"])
            y=AdaptedInputs(c,m,CENTRAL,gamma,fb)
            _,h=y.entry(c["pair"],c["permission"],m.id,c["ambient_C"],True)
            key=(c["model_kind"],c["pair"],c["flow"])
            bad[key]=bad.get(key,False) or h["history_hot_hi_C"]>c["limit_C"] or h["history_pcb_C"]>R["grid"]["pcb_C"]
    selected=[]
    evals=[]
    candidates=[]
    menus=[]
    integer_rows=[]
    for c in hypotheses:
        if bad.get((c["model_kind"],c["pair"],c["flow"]),False):
            c=c|dict(entry="cold")
        rr,raw,seqs,counts=probe(c)
        primary=next(r for r in rr if r["limit_C"]==c["limit_C"])
        optional=c["model_kind"] not in ("compatible","C2")
        added=(not optional or primary["state"]=="II")
        c=c|dict(case=("A"+str(len(selected)+1)) if added else "omitted_nearest",
                 physical_state=primary["state"],scope_pool_size=primary["candidates"])
        evals.extend(x|dict(case=c["case"],registered=added) for x in rr)
        candidates.extend(x|dict(case=c["case"],registered=added) for x in raw)
        menus.extend(dict(case=c["case"],pair=c["pair"],flow=c["flow"],permission=c["permission"],
                          **{**b,"seq":pack(b["seq"])}) for b in seqs)
        integer_rows.extend(dict(case=c["case"],**row) for row in counts)
        if added:
            selected.append(c)
    assert len(selected)<=6
    save("independent_permission_boundaries.csv",evals)
    save("independent_candidate_certificates.csv.gz",candidates)
    save("independent_candidate_domain.csv.gz",menus)
    save("independent_integer_domains.csv",integer_rows)
    c2=[condition("original_C2",PAIR,FLOW,p,("open",8.,.5,.6),"C2_electrical") for p in ("fixed","joint")]
    summary=[]
    data=[]
    for case in c2:
        _,proof=AdaptedInputs(case,get_model(case),CENTRAL,*coefficients(case["stratum"])).entry(
                         PAIR,case["permission"],case["setting"],50,True)
        if proof["history_hot_hi_C"]>80 or proof["history_pcb_C"]>R["grid"]["pcb_C"]:
            c2=[z|dict(entry="cold") for z in c2]
            break
    for case in c2:
        rr,cc,_,_=probe(case)
        summary.extend(rr)
        data.extend(cc)
    save("original_C2_permissions.csv",summary)
    save("original_C2_permissions_certificates.csv.gz",data)
    write("independent_selection.json",dict(cases=selected,rule_sha256=digest(HERE/"REGISTRATION.json"),
       selection_evidence={n:digest(OUT/n) for n in ("region_exact.csv.gz","independent_permission_boundaries.csv",
                                              "independent_candidate_domain.csv.gz","original_C2_permissions.csv")}))
    print("Registered independent conditions",[(c["case"],c["permission"],c["physical_state"]) for c in selected],
          flush=True)
    return selected

def run_case(c):
    m=get_model(c)
    g,f=coefficients(c["stratum"])
    s=AdaptedInputs(c,m,CENTRAL,g,f)
    p=campaign.Planner(s,c)
    rr=[]
    layers=[]
    dp=[]
    for i in range(R["confirmation"]["repeats"]):
        for shift in range(len(campaign.ARMS)):
            arm=campaign.ARMS[(i+shift)%len(campaign.ARMS)]
            a,b,d=p.trial(arm,i+1)
            z=c|dict(arm=arm,repeat=i+1)
            if a.get("actions"):
                aa=json.loads(a["actions"])
                nDLA=sum(x[2]+x[3] for x in aa)
                nGPU=sum(sum(x) for x in p.counts)-nDLA
                a.update(requests_DLA=nDLA,requests_GPU=nGPU)
            rr.append(z|a)
            layers.extend(z|q for q in b)
            dp.extend(z|q for q in d)
            save(f"algorithm_{c['case']}.csv",rr)
            save(f"algorithm_layers_{c['case']}.csv.gz",layers)
            save(f"algorithm_dp_{c['case']}.csv.gz",dp)
            print(c["case"],c["permission"],arm,i+1,a["safe"],a.get("energy_J"),round(a["total_s"],2),flush=True)

def merge():
    raw=json.loads((OUT/"independent_selection.json").read_text(encoding="utf8"))
    assert digest(HERE/"REGISTRATION.json")==raw["rule_sha256"]
    assert all(digest(OUT/k)==v for k,v in raw["selection_evidence"].items())
    cases=raw["cases"]
    for name,ext in (("algorithm",".csv"),("algorithm_layers",".csv.gz"),("algorithm_dp",".csv.gz")):
        rows=[r for c in cases for r in read(OUT/(name+"_"+c["case"]+ext))]
        if name=="algorithm":
            assert len(rows)==len(cases)*R["confirmation"]["repeats"]*3<=54
        save(name+"_independent"+ext,rows)

if __name__=="__main__":
    import sys
    if "--select" in sys.argv:
        frozen_pick()
    elif "--merge" in sys.argv:
        merge()
    else:
        save("native_dp_gate.csv",gate())
        raw=json.loads((OUT/"independent_selection.json").read_text(encoding="utf8"))
        assert digest(HERE/"REGISTRATION.json")==raw["rule_sha256"]
        assert all(digest(OUT/k)==v for k,v in raw["selection_evidence"].items())
        for c in raw["cases"]:
            if "--case" not in sys.argv or c["case"]==sys.argv[-1]:
                run_case(c)
