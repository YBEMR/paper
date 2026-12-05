"""Replay fixed positive pairs with the registered electrical and thermal perturbations."""

import argparse
from collections import Counter
from dataclasses import replace
import gzip
import json
from pathlib import Path
from time import perf_counter, process_time

import model as M
from model import np
from numba import njit
from scipy.linalg import eigh, expm
import campaign as C
from mechanisms import read_pool


@njit
def two_feedback(when, watts, state, initial, dc, rates, vec, inv, feedback, limits, tick):
    x=initial.copy()
    upper=x.copy()
    lower=x.copy()
    energy=0.
    for i in range(len(state)):
        key=state[i]
        dt=(when[i+1]-when[i])*tick
        eq=dc[key]@watts[i]
        theta=inv[key]@(x-eq)
        lam=rates[key]
        z=np.exp(-lam*dt)
        stop=eq+vec[key]@(theta*z)
        area=eq*dt+vec[key]@(theta*(-np.expm1(-lam*dt))/lam)
        energy+=watts[i].sum()*dt+feedback[key,0]*area[1]+feedback[key,1]*area[2]
        for j in range(len(x)):
            endmax=max(x[j],stop[j])
            term=vec[key,j]*theta
            bound=eq[j]+np.maximum(term,term*z).sum()
            lower[j]=max(lower[j],endmax)
            if bound>limits[j] and endmax<=limits[j]:
                bound=-np.inf
                for u in range(32):
                    a=term*np.exp(-lam*(dt*u/32))
                    b=term*np.exp(-lam*(dt*(u+1)/32))
                    bound=max(bound,eq[j]+np.maximum(a,b).sum())
                    lower[j]=max(lower[j],eq[j]+a.sum())
            upper[j]=max(upper[j],bound)
        x=stop
    return energy,lower,upper+1e-9,x


def replay_dla(p,phy,case,job,who,f,fraction):
    data,slack,error=M.reconstruct(p,case,job,who,f)
    if not data:
        return {"status":"timing","reason":error,"slack_ms":slack}
    (when,q,groups),(start,end,*_)=data
    kind=job[1]
    ids=np.flatnonzero(who==1)
    v=np.zeros(len(when),dtype=np.int64)
    np.add.at(v,np.searchsorted(when,start[ids,1]),kind[ids]+1)
    np.add.at(v,np.searchsorted(when,end[ids,1]),-kind[ids]-1)
    state=groups*(p.k+1)+v.cumsum()[:-1]
    pair=np.array([(g,d) for g in phy.beta for d in np.r_[0.,p.watts[:,2]*fraction]])
    dc,lam,vec,inv=[],[],[],[]
    for a,b in pair:
        k=phy.net.k.copy()
        k[1,1]-=a
        k[2,2]-=b
        val,u=eigh(k/np.outer(phy.net.root,phy.net.root))
        assert val.min()>0
        dc.append(np.linalg.inv(k))
        lam.append(val)
        vec.append(u/phy.net.root[:,None])
        inv.append(u.T*phy.net.root)
    initial=np.asarray(case["temperature_C"])-p.ambient
    args=(np.asarray(dc),np.asarray(lam),np.asarray(vec),np.asarray(inv),pair,M.old.R.LIMIT-p.ambient,M.TICK)
    e,l,h,_=two_feedback(when,q,state,initial,*args)
    error=0.
    for i in np.unique(np.linspace(0,len(state)-1,3,dtype=int)):
        x=initial if i==0 else two_feedback(when[:i+1],q[:i],state[:i],initial,*args)[3]
        a,b=pair[state[i]]
        k=phy.net.k.copy()
        k[1,1]-=a
        k[2,2]-=b
        op=np.zeros((10,10))
        op[:8,:8]=-k/phy.net.c[:,None]
        op[:8,8]=q[i]/phy.net.c
        op[9,1],op[9,2],op[9,8]=a,b,q[i].sum()
        witness=expm(op*(when[i+1]-when[i])*M.TICK)@np.r_[x,1.,0.]
        actual=two_feedback(when[i:i+2],q[i:i+1],state[i:i+1],x,*args)
        error=max(error,float(np.max(np.abs(witness[:8]-actual[3]))),abs(witness[9]-actual[0]))
    assert error<=1e-8
    reference=np.diff(when)@(q.sum(axis=1)+p.external)*M.TICK
    return {"status":M.old.R.classify(l+p.ambient,h+p.ambient),"reference_J":reference,
            "complete_J":e+when[-1]*M.TICK*p.external,"slack_ms":slack,
            "margin_C":float(min(M.old.R.LIMIT-p.ambient-h)),"independent_residual":error}


def variants(p,case,payloads,histories):
    mode,name=case["mode"],case["profile"]
    yield "nominal",p,case,0.
    for factor in (.95,1.05):
        scale=np.array([factor,factor,1.])
        yield f"GPU_relative_{factor}",replace(p,watts=p.watts*scale,
                                     beta=p.beta*(factor if name=="R2" else 1.)),case,0.
    spec=M.definition(mode,name)
    t=np.array(spec["unrounded_model_duration_ms"]) / 1000
    offset=spec["shared_source_offset_stress_W"]
    watts=p.watts-offset*t/(p.duration*M.TICK)
    assert np.min(watts)>0
    beta=p.beta if name!="R2" else p.beta*watts[:,:2]/p.watts[:,:2]
    yield "common_source_offset",replace(p,watts=watts,beta=beta),case,0.
    for factor in (.5,1.5):
        yield f"GPU_beta_{factor}",replace(p,beta=p.beta*factor),case,0.
    yield "DLA_beta_relative_0.004619",p,case,.004619
    yield "GPU_duration_plus_tick",replace(p,duration=p.duration+np.array([1,1,0])),case,0.
    yield "DLA_duration_plus_tick",replace(p,duration=p.duration+np.array([0,0,1])),case,0.
    yield "contention_upper_5pct",replace(p,duration=np.ceil(p.duration*1.05).astype(np.int64)),case,0.
    yield "switch_plus_tick",replace(p,switch_ticks=p.switch_ticks+1),case,0.
    for alt in payloads:
        if alt not in ("gpu_hot_B","symmetric_B","symmetric_A") or alt==case["model"]:
            continue
        hx=histories[alt]
        tag=case["history"] if hx.get(case["history"],{}).get("admitted") else "H600L"
        row=hx[tag]
        assert row["admitted"] and row["drained"]
        c=case|{"model":alt,"history":tag,"temperature_C":row["temperature_C"],
                "clock":row["clock"] if mode=="MAXN" else 1}
        yield f"thermal_{alt}_own_history",p,c,0.


def scheduled_pair(p,case,job,base,test,frequency=None):
    if frequency is None:
        return [M.routes(p,case,M.from_row(rec),job) for rec in (base,test)]
    whom,clock=M.routes(p,case,M.from_row({"plan":frequency["nominal_plan"]}),job)
    outcomes=[]
    for rec in (base,test):
        new=clock.copy()
        new[frequency["free_job_ids"]]=rec["frequency_bits"]
        outcomes.append((whom,new))
    return outcomes


def all_pairs(cases,pool,dp,cross):
    seen=set()
    for case in cases:
        w=pool[case["id"]]["winners"]
        flag=C.witnesses(w)
        for name,field in (("A","ref_safe"),("B","complete"),("C","ordinary_safe")):
            if flag[name]:
                key=(name,case["mode"],case["profile"],case["model"],case["counts"][0],case["history"],
                     w[field]["event_sha256"],w["safe"]["event_sha256"])
                if key not in seen:
                    seen.add(key)
                    yield name,case,w[field],w["safe"],None
    by={r["id"]:r for r in cases}
    for r in dp:
        base=r.get("reference_DP")
        exact=r.get("exact_safe")
        if base and base["status"]=="safe" and exact and base["complete_J"]-exact["complete_J"]>C.significance(exact["complete_J"]):
            yield "DP",by[r["case"]],base,exact,r
    for r in cross:
        if r["gain_J"] is not None and r["gain_J"]>C.significance(r["joint"]["complete_J"]):
            yield "cross",r["case"],r["greedy"],r["joint"],None


def run(root):
    begin,cpu=perf_counter(),process_time()
    payloads,histories=M.heat_modes(root)
    cases=M.load(M.HERE/"cases.json")
    pool=read_pool()
    dp,cross=[read_diagnostic(name) for name in ("frequency_dp.json.gz","cross_phase.json.gz")]
    out,gate=[] , []
    for name,case,baseline,winner,freq in all_pairs(cases,pool,dp,cross):
        results=[]
        p=M.profile(case["mode"],case["profile"])
        job=M.jobs(p,case["counts"],case["seconds"],case["subset"])
        permissions=scheduled_pair(p,case,job,baseline,winner,freq)
        for tag,q,sc,dla in variants(p,case,payloads,histories):
            _,phy=M.model_instance(sc["mode"],sc["profile"],payloads[sc["model"]],q)
            if dla:
                a,b=(replay_dla(q,phy,sc,job,who,f,dla) for who,f in permissions)
            else:
                a,b=(M.evaluate(q,phy,sc,job,who=who,f=f) for who,f in permissions)
            if tag=="nominal":
                assert abs(a["complete_J"]-baseline["complete_J"])<1e-8
                assert abs(b["complete_J"]-winner["complete_J"])<1e-8
            gain=(a["complete_J"]-b["complete_J"] if a["status"]==b["status"]=="safe" else None)
            row={"case":case["id"],"mechanism":name,"perturbation":tag,"template":sc["model"],"history":sc["history"],
                 "baseline_status":a["status"],"witness_status":b["status"],"baseline_J":a.get("complete_J"),
                 "witness_J":b.get("complete_J"),"safe_gain_J":gain,"baseline_margin_C":a.get("margin_C"),
                 "witness_margin_C":b.get("margin_C"),"baseline_slack_ms":a["slack_ms"],"witness_slack_ms":b["slack_ms"],
                 "independent_DLA_residual":max(a["independent_residual"],b["independent_residual"])
                      if "independent_residual" in a and "independent_residual" in b else None}
            results.append(row)
            out.append(row)
        nominal=results[0]
        counts=Counter("survives" if r["safe_gain_J"] is not None and r["safe_gain_J"]>C.significance(r["witness_J"])
                       else "infeasible_pair" if r["safe_gain_J"] is None else "lost_or_reversed" for r in results[1:])
        by={r["perturbation"]:r for r in results}
        gate.append({"case":case["id"],"mechanism":name,"nominal_gain_J":nominal["safe_gain_J"],
                     "dla_stress_gain_J":by["DLA_beta_relative_0.004619"]["safe_gain_J"],
                     "background_stress_gain_J":by["common_source_offset"]["safe_gain_J"],"outcomes":dict(counts)})
        print(case["id"],name,nominal["safe_gain_J"],gate[-1]["dla_stress_gain_J"],dict(counts),flush=True)
    M.write_csv("robustness.csv",out)
    M.write_json("robustness_summary.json",{"cases":gate,"wall_s":perf_counter()-begin,"cpu_s":process_time()-cpu})
    return gate


def read_diagnostic(name):
    with gzip.open(M.HERE/name,"rt",encoding="utf-8") as src:
        return json.load(src)


if __name__=="__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("source_root",type=Path)
    run(cli.parse_args().source_root.resolve())

