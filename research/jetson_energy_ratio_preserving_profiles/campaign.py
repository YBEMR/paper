"""Capacity, dual energy bounds, and shared finite-domain certificates."""

import argparse
from collections import Counter, defaultdict
from hashlib import sha256
from itertools import product
from pathlib import Path
from time import perf_counter, process_time
import gzip
import json

import model as M
from model import np, linprog
from plant import stage

HERE=M.HERE
R=M.REG
LEVELS=tuple(R["case_rules"]["load_fractions"])
MODES=R["case_rules"]["models"]


def density(p,phy,legal,subset):
    use,task,heat=M.lp_geometry(p,subset)
    enabled=legal.copy()
    enabled[[k for k in range(p.k) if k not in subset],:]=False
    return use,task,heat,enabled.ravel()


def capacity(p,phy,allowed,subset,fixed):
    use,task,heat,enabled=density(p,phy,allowed,subset)
    selected=enabled.nonzero()[0]
    n=len(subset)
    base=p.base(1 if fixed else 0)
    idle=phy.net.dc@base
    heat=heat.copy()
    heat[1]+=np.c_[p.beta*p.duration[:,:2]*M.TICK*idle[1],np.zeros(p.k)].ravel()
    caprows=(phy.net.dc @ heat)[M.NODES,:]
    res={}
    for thermal in (False,True):
        coeff=use[:,selected]
        rhs=np.ones(4)
        if thermal:
            coeff=np.vstack((coeff,caprows[:,selected]))
            rhs=np.r_[rhs,80-p.ambient-idle[M.NODES]]
        answer=linprog(np.r_[np.zeros(len(selected)),-1.],
            A_eq=np.c_[task[:,selected],-np.ones(n)],b_eq=np.zeros(n),
            A_ub=np.c_[coeff,np.zeros(len(rhs))],b_ub=rhs,method="highs")
        assert answer.success
        y=np.minimum(0.,answer.ineqlin.marginals)
        z=answer.eqlin.marginals.copy()
        z+=max(0.,1-z.sum())/n+1e-12
        residual=np.max(y@coeff+z@task[:,selected])
        y[:4]-=max(0.,residual)/np.min(use[:,selected].sum(axis=0))+1e-9
        assert np.max(y@coeff+z@task[:,selected])<0 and z.sum()>=1
        res["thermal_reference_rps" if thermal else "compute_rps"]=-float(y@rhs)
    return res


def register(root):
    payloads,histories=M.heat_modes(root)
    write_rows=[]
    rates={}
    for mode,names in R["case_rules"]["profiles"].items():
        for name in names:
            p=M.profile(mode,name)
            allow=M.legal(mode,name)
            subset=tuple(np.flatnonzero(allow.any(axis=1)).tolist())
            for model in MODES:
                _,phy=M.model_instance(mode,name,payloads[model])
                values=capacity(p,phy,allow,subset,mode=="15W")
                cap=.95*min(values.values())
                levels={key:int(cap*f) for key,f in R["case_rules"]["load_fractions"].items()}
                rates[mode,name,model]=levels
                write_rows.append({"mode":mode,"profile":name,"model":model,
                     "tasks_with_legal_route":len(subset),"tasks_without_legal_route":len(p.tasks)-len(subset),
                     "full_five_task_compute_rps":values["compute_rps"] if len(subset)==5 else 0.,
                     "full_five_task_thermal_rps":values["thermal_reference_rps"] if len(subset)==5 else 0.,
                     **values,"rate_after_release_adjustment":cap,**levels})
    cases=[]
    for mode,names in R["case_rules"]["profiles"].items():
        for model in MODES:
            common=min(rates[mode,name,model]["critical"] for name in names)
            for name in names:
                p=M.profile(mode,name)
                subset=np.flatnonzero(M.legal(mode,name).any(axis=1)).tolist()
                for level,n in list(rates[mode,name,model].items())+[("shared",common)]:
                    preferred="H600L" if level in ("light","medium") else "Hnear"
                    hname=preferred if histories[model].get(preferred,{}).get("admitted") else "H600L"
                    h=histories[model][hname]
                    assert h["admitted"] and h["drained"] and max(np.asarray(h["history_hi_C"])[M.NODES])<=80
                    case={"id":f"{mode}-{name}-{model}-{level}","mode":mode,"profile":name,"model":model,
                          "level":level,"subset":subset,"tasks":[p.tasks[k] for k in subset],
                          "counts":[n],"seconds":[M.HORIZON],"history":hname,
                          "history_elapsed_s":h["elapsed_s"],"temperature_C":h["temperature_C"],
                          "history_hash":h["light_hash"],"history_heavy_hash":h["heavy_hash"],
                          "frozen_history_clock":h["clock"],"clock":1 if mode=="15W" else h["clock"],
                          "deadline_ms":35,"precision":"INT8 synthetic same-service contract","requests":n*len(subset)*M.HORIZON}
                    if n:
                        job=M.jobs(p,[n],case["seconds"],subset)
                        case["release_sha256"]=sha256(np.array(job[:2],dtype="<i8").tobytes()).hexdigest()
                    cases.append(case)
    infeasible=[]
    for name in R["case_rules"]["profiles"]["15W"]:
        p=M.profile("15W",name)
        for k in np.flatnonzero(~M.legal("15W",name).any(axis=1)):
            infeasible.append({"mode":"15W","profile":name,"task":p.tasks[k],
                               "GPU_ms_including_CPU":(p.duration[k,1]+p.pre[k]+p.post[k])*.1,
                               "DLA_ms_including_CPU":(p.duration[k,2]+p.pre[k]+p.post[k])*.1,
                               "deadline_ms":35,"full_five_task_positive_demand":"timing_infeasible"})
    M.write_csv("capacity.csv",write_rows)
    M.write_csv("timing_exclusions.csv",infeasible)
    M.write_json("cases.json",cases)
    return cases


def actual_baseline(p,case):
    return p.base(1 if case["mode"]=="15W" else 0)


def floor_and_lp(p,phy,case):
    ends=np.cumsum(case["seconds"])
    start=np.r_[0,ends[:-1]]
    intervals=list(zip(start,np.minimum(ends[-1],ends+p.deadline_ticks*M.TICK)))
    floor=M.heat_floor(p,phy,case["temperature_C"],intervals,case["mode"]=="15W")
    use,task,heat,enabled=density(p,phy,M.legal(case["mode"],case["profile"],p),case["subset"])
    use,task=use[:,enabled],task[:,enabled]
    cost=p.costs.ravel()[enabled]
    slope=(np.c_[p.beta*p.duration[:,:2]*M.TICK,np.zeros(p.k)]).ravel()[enabled]
    k=len(case["counts"])
    # Each release phase contributes exactly its task multiplicities. The resource
    # rows account for the whole horizon, plus the larger release-to-deadline span
    # during which each phase's jobs may use each resource.
    all_use=np.vstack((np.tile(use,k),np.kron(np.eye(k),use)))
    capacity_rhs=np.r_[np.full(4,ends[-1]),np.repeat(np.array([b-a for a,b in intervals]),4)]
    all_task=np.kron(np.eye(k),task)
    demand=np.repeat(np.asarray(case["counts"])*np.asarray(case["seconds"]),len(case["subset"]))
    cpu_increment=(p.pre*p.cpu_pre_W+p.post*p.cpu_post_W)*M.TICK
    fixed=ends[-1]*(actual_baseline(p,case).sum()+p.external)+demand@np.tile(cpu_increment[case["subset"]],k)
    costs={"reference":np.tile(cost,k),"complete":np.concatenate([cost+slope*item[1] for item in floor])}
    values={}
    for name,c in costs.items():
        answer=linprog(c,A_eq=all_task,b_eq=demand,A_ub=all_use,b_ub=capacity_rhs,method="highs")
        assert answer.success
        y=np.minimum(0.,answer.ineqlin.marginals)
        z=answer.eqlin.marginals.copy()
        raw_slack=c-y@all_use-z@all_task
        z+=min(0.,float(raw_slack.min()))-1e-11
        test=c-y@all_use-z@all_task
        assert np.min(test)>0 and np.max(y)<=0
        values[name]={"lower_J":float(fixed+capacity_rhs@y+demand@z),"fixed_J":float(fixed),
                      "dual_y":y.tolist(),"dual_z":z.tolist(),"min_dual_slack_J":float(test.min()),
                      "temperature_floor_C":(floor+p.ambient).tolist(),"primal_cost_J":float(fixed+answer.fun)}
    return values


def quota(p,phy,case,n,source,cap,paths):
    use,task,heat,enabled=density(p,phy,M.legal(case["mode"],case["profile"],p),case["subset"])
    enabled=enabled.reshape(-1,3) & np.isin(np.arange(3),paths)[None,:]
    indices=enabled.ravel().nonzero()[0]
    if not len(indices):
        return None
    base=p.costs.ravel()
    hot=(phy.net.dc@heat)[1]
    if source=="floor":
        rise=max(0,case["temperature_C"][1]-p.ambient)
        base=base+np.c_[p.beta*p.duration[:,:2]*M.TICK*rise,np.zeros(p.k)].ravel()
    if source=="cool":
        base=base+.15*hot
    if source=="very_cool":
        base=base+.60*hot
    if source=="lower_duty":
        base=base+.4*np.sum(use,axis=0)
    result=linprog(base[indices],A_eq=task[:,indices],b_eq=np.full(len(case["subset"]),n),
                   A_ub=use[:,indices],b_ub=np.full(4,cap),method="highs")
    if not result.success:
        return None
    exact=np.zeros(3*p.k)
    exact[indices]=result.x
    exact=exact.reshape(p.k,3)
    alloc=np.floor(exact+1e-7).astype(int)
    for k in case["subset"]:
        missing=n-alloc[k].sum()
        for path in np.argsort(-(exact[k]-alloc[k]))[:missing]:
            alloc[k,path]+=1
    assert np.all(alloc[np.logical_not(enabled)]==0)
    return stage(alloc[:,2],alloc[:,1])


def proposals(p,phy,case,n):
    registry={}
    for cap in (.90,.95,1.):
        for paths in ((0,1,2),(0,2),(1,2)):
            if case["mode"]=="15W" and paths!=(0,1,2):
                continue
            act=quota(p,phy,case,n,"ref",cap,paths)
            if act:
                for pat in range(2):
                    registry.setdefault(stage(act.dla,act.high,pat),set()).add("ordinary")
    for objective in ("floor","cool","very_cool","lower_duty"):
        for cap in (.88,.95,1.):
            act=quota(p,phy,case,n,objective,cap,(0,1,2))
            if act:
                for pat in (0,1,2,3) if any(act.high) else (0,):
                    registry.setdefault(stage(act.dla,act.high,pat),set()).add(objective)
    return registry


def unique_records(rows):
    unique={}
    for row in rows:
        key=row.get("event_sha256") or json.dumps(row.get("plan"),sort_keys=True)
        if key not in unique:
            unique[key]=row
        else:
            unique[key]["generators"]=sorted(set(unique[key].get("generators",[]))|set(row.get("generators",[])))
    return list(unique.values())


def summarize(rows):
    valid=[r for r in rows if r["status"]!="timing"]
    safe=[r for r in valid if r["status"]=="safe"]
    turn=lambda seq,key:min(seq,key=key,default=None)
    return {"ref":turn(valid,lambda r:(r["reference_J"],r["event_sha256"])),
            "ref_safe":turn(safe,lambda r:(r["reference_J"],r["event_sha256"])),
            "complete":turn(valid,lambda r:(r["complete_J"],r["event_sha256"])),
            "safe":turn(safe,lambda r:(r["complete_J"],r["event_sha256"])),
            "cool":turn(valid,lambda r:max(np.asarray(r["upper_C"])[M.NODES])),
            "ordinary_safe":turn([r for r in safe if "ordinary" in r.get("generators",[])],lambda r:r["complete_J"])}


def significance(best):
    return max(1e-7,1e-9*best)


def witnesses(w):
    s=w["safe"]
    if not s:
        return {"A":False,"B":False,"C":False,"A_safe_ref_J":None,"B_safety_cost_J":None,"C_menu_gap_J":None}
    eps=significance(s["complete_J"])
    # Reference ties are handled explicitly in the caller.
    a=w["ref_safe"]["complete_J"]-s["complete_J"]
    b=s["complete_J"]-w["complete"]["complete_J"]
    c=w["ordinary_safe"]["complete_J"]-s["complete_J"] if w["ordinary_safe"] else None
    return {"A":a>eps,"B":w["complete"]["status"]=="hot" and b>=-eps,
            "C":c is not None and c>eps,"A_safe_ref_J":a,"B_safety_cost_J":b,"C_menu_gap_J":c}


def window_ratios(p,phy,case,job,seed):
    out=[]
    n=case["counts"][0]
    allowed=M.legal(case["mode"],case["profile"],p)
    for k in case["subset"]:
        if not allowed[k,1] or not allowed[k,2]:
            continue
        two=[]
        for path in (1,2):
            a,b=list(seed.dla),list(seed.high)
            a[k]=n if path==2 else 0
            b[k]=n if path==1 else 0
            replay=M.evaluate(p,phy,case,job,(stage(a,b,seed.pattern),))
            two.append(replay)
        a,b=two
        out.append({"case":case["id"],"task":p.tasks[k],"gpu_window_status":a["status"],"dla_window_status":b["status"],
                    "gpu_window_J":a.get("complete_J"),"dla_window_J":b.get("complete_J"),
                    "gpu_to_dla_whole_window":a["complete_J"]/b["complete_J"] if a["status"]==b["status"]=="safe" else None,
                    "gpu_feedback_J":a.get("feedback_J"),"dla_feedback_J":b.get("feedback_J")})
    return out


def main(root,do_freeze=False):
    if do_freeze:
        M.build(root)
        M.analytic()
        register(root)
        return
    payloads,_=M.heat_modes(root)
    cases=M.load(HERE/"cases.json")
    out,pool,bounds,verifications,ratios=[],{},[],[],[]
    cache={}
    begin,cpu=perf_counter(),process_time()
    for case in cases:
        mode,name,model=case["mode"],case["profile"],case["model"]
        p,phy=M.model_instance(mode,name,payloads[model])
        n=case["counts"][0]
        if not n:
            out.append({"case":case["id"],"status":"no_positive_registered_load"})
            continue
        cachekey=(mode,name,model,n,case["history"])
        if cachekey not in cache:
            job=M.jobs(p,case["counts"],case["seconds"],case["subset"])
            bound=floor_and_lp(p,phy,case)
            menu=proposals(p,phy,case,n)
            rows=unique_records([M.evaluate(p,phy,case,job,(q,))|{"generators":sorted(g)} for q,g in menu.items()])
            w=summarize(rows)
            if w["ref_safe"]:
                r0=w["ref_safe"]["reference_J"]
                w["ref_safe"]=min((r for r in rows if r["status"]=="safe" and
                                  r["reference_J"]<=r0+significance(r0)),key=lambda r:r["complete_J"])
            if w["safe"]:
                witness=w["safe"]
                assert bound["complete"]["lower_J"]<=witness["complete_J"]+1e-8
                plan=M.from_row(witness)
                re,event,_=M.evaluate(p,phy,case,job,plan,trace=True)
                assert re["event_sha256"]==witness["event_sha256"]
                err=M.spot_check(p,phy,event,case["temperature_C"])
            else:
                err=None
            cache[cachekey]=rows,w,bound,err,job
        rows,w,bound,err,job=cache[cachekey]
        result=witnesses(w)
        count=Counter(r["status"] for r in rows)
        good=w["safe"]
        status=("safe_witness" if good else "finite_all_hot" if count.get("hot") and
                not count.get("unresolved") else "thermal_unresolved" if count.get("unresolved")
                else "finite_no_timing_valid")
        U=good["complete_J"] if good else None
        L=bound["complete"]["lower_J"]
        out.append({"case":case["id"],"mode":mode,"profile":name,"model":model,"level":case["level"],
             "requests":case["requests"],"prehistory":case["history"],"n_per_task_s":n,"status":status,
             "domain_count":len(rows),"safe":count["safe"],"hot":count["hot"],"timing":count["timing"],
             "unresolved":count["unresolved"],"reference_bound_J":bound["reference"]["lower_J"],
             "complete_bound_J":L,"safe_U_J":U,"max_remaining_fraction":((U-L)/U) if U else None,
             "feedback_fraction_of_U":good["feedback_J"]/U if U else None,
             "safe_margin_C":good["margin_C"] if U else None,"complete_opt_status":w["complete"]["status"] if w["complete"] else None,
             **result})
        pool[case["id"]]={"winners":w,"records":rows}
        bounds.append({"case":case["id"],**bound})
        if err is not None:
            verifications.append({"case":case["id"],"event_sha256":good["event_sha256"],"independent_error":err})
        if case["level"]=="light" and model=="gpu_hot_B" and good:
            ratios.extend(window_ratios(p,phy,case,job,M.from_row(good)[0]))
        print(case["id"],status,len(rows),f"gap={((U-L)/U):.6f}" if U else "",flush=True)
    M.write_csv("diagnostics.csv",out)
    M.write_csv("window_device_ratios.csv",ratios)
    M.write_json("finite_domain.json.gz",pool)
    M.write_json("dual_bounds.json.gz",bounds)
    M.write_json("independent_checks.json",verifications)
    M.write_json("diagnostic_budget.json",{"formal_runs":0,"diagnostic_cases":len(out),"wall_s":perf_counter()-begin,
                                           "process_cpu_s":process_time()-cpu,"distinct_case_configurations":len(cache)})


if __name__=="__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("phase",choices=("freeze","diagnose"))
    cli.add_argument("source_root",type=Path)
    args=cli.parse_args()
    main(args.source_root.resolve(),args.phase=="freeze")

