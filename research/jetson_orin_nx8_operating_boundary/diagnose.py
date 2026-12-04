"""Reproduce C2 and trace the frozen low-energy witness through the adapter."""
from hashlib import sha256
import inspect
import json
from statistics import median
from textwrap import dedent

import numpy as np

import campaign
from candidates import rows_by_clock
from continuous import unpack
from frequency import gate
from thermal_replay import event_power,intervals,make_schedule,status

from boundary_core import CENTRAL,FLOW,PAIR,parent
from data_boundary import OUT,PRE,pack,read,save,write,digest

def prepared():
    s=parent()
    c=next(x for x in json.loads((PRE/"results/algorithm_selection.json").read_text(encoding="utf8"))["cases"]
           if x["case"]=="C2")
    p=campaign.Planner(s,c)
    refs={role:next(r for r in s.recipes if r["id"]==c[field])
          for role,field in (("unsafe_minimum","energy_id"),("safe_witness","safe_id"))}
    phases,acts=unpack(refs["safe_witness"])
    seq=tuple(a for a,(_,span) in zip(acts,phases) for _ in range(span))
    return s,c,p,refs,seq

def timeline(schedule,planner):
    data=event_power(intervals(schedule,planner.el.clocks),planner.el)
    h=sha256()
    for v in data[:4]:
        h.update(np.round(v,10).tobytes())
    return data,h.hexdigest()

def diagnostic():
    s,c,p,refs,seq=prepared()
    receipts=[]
    menu=[]
    for role,r in refs.items():
        phases,acts=unpack(r)
        expanded=tuple(a for a,(_,span) in zip(acts,phases) for _ in range(span))
        from_pool=make_schedule(PAIR,phases,acts,"joint")
        from_adapter=make_schedule(PAIR,p.phases,expanded,"joint")
        q1,h1=timeline(from_pool,p)
        q2,h2=timeline(from_adapter,p)
        a1,_,_=p.replay.result(q1,p.initial,p.ambient)
        a2,_,_=p.replay.result(q2,p.initial,p.ambient)
        archived=next(a for a in read(PRE/"results/certificates.csv.gz") if
           (a["id"],a["setting"],a["entry"],a["ambient_C"])==(r["id"],"combined_strong","history60","50"))
        assert abs(a1["energy_J"]-float(archived["energy_J"]))<1e-8
        assert abs(a1["hot_hi_C"]-float(archived["hot_hi_C"]))<1e-8
        assert abs(a1["energy_J"]-a2["energy_J"])<1e-8 and abs(a1["hot_hi_C"]-a2["hot_hi_C"])<1e-7
        receipts.append(dict(candidate=r["id"],role=role,source_energy_J=archived["energy_J"],
                             replay_energy_J=a1["energy_J"],adapter_energy_J=a2["energy_J"],
                             replay_peak_C=a1["hot_hi_C"],adapter_peak_C=a2["hot_hi_C"],
                             status=status(a2,80),request_slack_ms=from_adapter[3]*1000,
                             tasks=from_adapter[4],switches=pack(from_adapter[1]),
                             integration_end_s=q1[1][-1],ledger_same_hash=h1==h2,
                             initial_C=pack(p.initial.tolist()),action=pack(acts)))
        if role!="safe_witness":
            continue
        for i,(a,(rate,span)) in enumerate(zip(acts,phases),1):
            matches=[r for r in s.stage if (r["pair"],r["permission"],int(r["A"]),int(r["B"]))==
                       (PAIR,"joint",*rate)]
            distinct=list(dict.fromkeys(tuple(json.loads(x["action"])) for x in matches))
            eligible=any(a[:2]==clock and any(np.all(z==a,axis=1))
                for clock,_,z,*_ in rows_by_clock(PAIR,rate,"joint"))
            menu.append(dict(phase=i,A=rate[0],B=rate[1],s=span,action=pack(a),
                          analytic_admitted=eligible,frozen_menu_rank=distinct.index(a)+1 if a in distinct else None,
                          planner_has_action=any(q[0]==a for q in p.proposals[rate]),
                          matching_roles="|".join(r["role"] for r in matches if tuple(json.loads(r["action"]))==a)))
    save("C2_replay.csv",receipts)
    save("C2_quota_menu.csv",menu)
    trace_rows=[]
    outcomes=[]
    for repeat in (1,2,3):
        observed=inspect.getsource(campaign.Planner.beam)
        instrument=dedent(observed).replace("prefixes=list(chosen.values())",
                 "observer(window,children,chosen,width,methods)\n        prefixes=list(chosen.values())")
        assert instrument!=dedent(observed)
        def observer(window,children,chosen,width,methods):
            wanted=seq[:window+1]
            match=next((n for n in children if n.recipe==wanted),None)
            ranks=[next((i+1 for i,x in enumerate(sorted(children,key=m)) if x.recipe==wanted),None) for m in methods]
            trace_rows.append(dict(repeat=repeat,window=window+1,arrived=match is not None,
               retained=wanted in chosen,width=width,competitors=len(children),role_ranks=pack(ranks),
               best_role_rank=min((i for i in ranks if i is not None),default=None),
               predicted_peak_C=max(match.x[:3]) if match is not None else None,
               frozen_risk_field=match.risk if match is not None else None,
               frozen_drain_field=match.drain if match is not None else None))
        ns=vars(campaign).copy()
        ns["observer"]=observer
        exec(instrument,ns)
        a,_=ns["beam"](p,True,repeat,lambda:0)
        b,_=campaign.Planner.beam(p,True,repeat,lambda:0)
        assert [x.recipe for x in a]==[x.recipe for x in b]
        first=next((r["window"] for r in trace_rows if r["repeat"]==repeat and r["arrived"] and not r["retained"]),None)
        outcomes.append(dict(repeat=repeat,first_lost_window=first,final_retained=any(x.recipe==seq for x in a)))
    save("C2_beam_trace.csv",trace_rows)
    save("C2_first_loss.csv",outcomes)

    # Quantify event-level prediction accuracy on the known route without changing its queues.
    _,tr,_=p.certificate(seq,trace=True)
    time,trajectory=tr
    x=p.initial
    pred=[]
    for j,(rate,act) in enumerate(zip(p.counts,seq),1):
        opt=next(z for z in p.proposals[rate] if z[0]==act)
        x=opt[3]@x+opt[4]
        actual=np.array([np.interp(j,np.r_[0,time],np.r_[p.initial[k],trajectory[:,k]]) for k in range(6)])
        pred.append(dict(window=j,estimated_hot_C=max(x[:3]),event_hot_C=max(actual[:3]),
                         max_node_error_C=max(abs(x-actual)),estimate_DLA_C=x[2],event_DLA_C=actual[2]))
    save("C2_prediction.csv",pred)

    archived=read(PRE/"results/algorithm_runs.csv")
    result=[dict(arm=arm,archived_trials=3,archived_median_J=median(float(r["energy_J"]) for r in archived
                       if r["case"]=="C2" and r["arm"]==arm)) for arm in campaign.ARMS]
    save("C2_archived_algorithms.csv",result)
    write("C2_protocol_evidence.json",dict(initial_history=p.entry,clock_permission=p.permission,
          el_profile=p.v.profile,gamma=p.v.gamma,feedback=p.v.feedback,input=pack(p.phases),
          source_hashes={n:digest(PRE/"results"/n) for n in ("algorithm_selection.json","algorithm_runs.csv",
                                   "histories.csv.gz","certificates.csv.gz","stage_menus.csv","new_candidates.csv.gz")}))
    print("C2 exact replay and beam loss validated",outcomes,flush=True)

def experiment(kind,rep=1):
    s,c,p,refs,seq=prepared()
    gate()
    if kind=="forced_path":
        instrument=dedent(inspect.getsource(campaign.Planner.beam)).replace("prefixes=list(chosen.values())",
                  "chosen=keep(window,children,chosen)\n        prefixes=list(chosen.values())")
        def keep(window,children,chosen):
            wanted=seq[:window+1]
            if wanted not in chosen:
                match=next(x for x in children if x.recipe==wanted)
                chosen=dict(chosen)
                chosen.pop(next(reversed(chosen)))
                chosen[wanted]=match
            return chosen
        ns=vars(campaign).copy()
        ns["keep"]=keep
        exec(instrument,ns)
        p.beam=ns["beam"].__get__(p)
    if kind=="forced_nomination":
        code=dedent(inspect.getsource(campaign.Planner.trial)).replace(
               "for seq,r,trace,schedule in order:","for seq,r,trace,schedule in [witness(self)]+order:")
        ns=vars(campaign).copy()
        def witness(self):
            r,tr,s=self.certificate(seq,trace=True)
            return seq,r,tr,s
        ns["witness"]=witness
        exec(code,ns)
        p.trial=ns["trial"].__get__(p)
    if kind=="force_quota":
        assert all(any(z[0]==a for z in p.proposals[n]) for n,a in zip(p.counts,seq))
    if kind=="direct":
        r,tr,s=p.certificate(seq,trace=True)
        chosen,routes,trans,score=p.frequency(seq,tr,True)
        after=p.certificate(seq,chosen)[0] if chosen else None
        path=pack(routes) if routes else None
        write("C2_witness_DP_detail.json",dict(before=r,after=after,transitions=trans,
             objective_J=score if score is not None and np.isfinite(score) else None,OPP_routes=path))
        rows=[dict(intervention="direct",safe=True,energy_J=r["energy_J"],peak_C=r["hot_hi_C"],
                   slack_ms=r["slack_ms"],source="direct_replay",
                   witness_DP_status=after["status"] if after else None,witness_DP_J=after["energy_J"] if after else None)]
        save("C2_intervention_direct.csv",rows)
        return
    arm=kind if kind in campaign.ARMS else "full"
    r,layers,dp=p.trial(arm,rep)
    save(f"C2_intervention_{kind}_{rep}.csv",[dict(intervention=kind,repeat=rep,arm=arm,**r)])
    save(f"C2_dp_{kind}_{rep}.csv.gz",dp)
    print(kind,rep,r.get("energy_J"),r["source"],flush=True)

def binding_source():
    original=dedent(inspect.getsource(campaign.Planner.beam))
    before="children.append(Prefix(p.recipe+(a,),p.energy+e,max(p.drain,d),risk,x))"
    after="children.append(Prefix(p.recipe+(a,),p.energy+e,risk=risk,drain=max(p.drain,d),x=x))"
    assert list(campaign.Prefix.__dataclass_fields__)==["recipe","energy","risk","drain","x"]
    assert original.count(before)==1
    return original.replace(before,after),before,after

def check_binding():
    """Modify only the two incorrectly positional fields in an isolated diagnostic."""
    from confirmation import AdaptedInputs,coefficients,get_model
    s,c,baseline,refs,seq=prepared()
    corrected,before,after=binding_source()
    selection=json.loads((OUT/"independent_selection.json").read_text(encoding="utf8"))
    cases=[r for r in selection["cases"] if r["model_kind"]=="C2"]
    write("binding_diagnostic_registration.json",dict(problem="positional assignment exchanges risk and drain",
          before=before,after=after,baseline_file_sha256=digest(PRE/"campaign.py"),
          change="bind the two dataclass fields by name",cases=["C2",*[r["case"] for r in cases]],
          arms=["full","no_search_guide"],repeat=1,scope="deterministic wiring diagnostic; outside formal confirmation"))
    logs=[]
    def see(window,children,chosen,width):
        wanted=seq[:window+1]
        match=next((r for r in children if r.recipe==wanted),None)
        logs.append(dict(window=window+1,width=width,arrived=match is not None,retained=wanted in chosen,
                         corrected_risk=match.risk if match else None,corrected_drain=match.drain if match else None))
    tagged=corrected.replace("prefixes=list(chosen.values())",
             "observer(window,children,chosen,width)\n        prefixes=list(chosen.values())")
    traced=vars(campaign).copy()
    traced["observer"]=see
    exec(tagged,traced)
    traced["beam"](baseline,True,1,lambda:0)
    save("C2_binding_trace.csv",logs)
    operations=[(c|dict(case="C2",model_kind="C2"),baseline)]
    for rc in cases:
        m=get_model(rc)
        gamma,fb=coefficients(rc["stratum"])
        operations.append((rc,campaign.Planner(AdaptedInputs(rc,m,CENTRAL,gamma,fb),rc)))
    ns=vars(campaign).copy()
    exec(corrected,ns)
    gate()
    out=[]
    dp=[]
    for c,b in operations:
        b.beam=ns["beam"].__get__(b)
        for arm in ("full","no_search_guide"):
            r,_,options=b.trial(arm,1)
            row=dict(case=c["case"],flow=c["flow"],permission=c["permission"],entry=c["entry"],arm=arm)
            out.append(row|r)
            dp.extend(row|x for x in options)
            save("binding_diagnostic_runs.csv",out)
            save("binding_diagnostic_DP.csv.gz",dp)
            print("Corrected fields",c["case"],c["permission"],arm,r["safe"],r.get("energy_J"),flush=True)

def binding_permission():
    from confirmation import AdaptedInputs,coefficients,get_model
    cases=[r for r in read(OUT/"original_C2_permissions.csv") if r["limit_C"]=="80"]
    assert {r["permission"] for r in cases}=={"fixed","joint"}
    assert all(r["state"]=="II" for r in cases)
    corrected,before,after=binding_source()
    write("C2_binding_permissions_rule.json",dict(change=after,cases=[r["permission"] for r in cases],
          candidate_table_sha256=digest(OUT/"original_C2_permissions.csv"),
          phases="original C2; independently regenerated in each permission",
          arms=["full","no_search_guide"],repeat=1,scope="deterministic diagnostic"))
    ns=vars(campaign).copy()
    exec(corrected,ns)
    gate()
    rows=[]
    for c in cases:
        model=get_model(c)
        g,f=coefficients(c["stratum"])
        p=campaign.Planner(AdaptedInputs(c,model,CENTRAL,g,f),c)
        p.beam=ns["beam"].__get__(p)
        for arm in ("full","no_search_guide"):
            rec,_,_=p.trial(arm,1)
            rows.append(dict(permission=c["permission"],arm=arm,repeat=1,entry=c["entry"],**rec))
            save("C2_binding_permissions.csv",rows)
            print("C2 regenerated and corrected",c["permission"],arm,rec["safe"],rec.get("energy_J"),flush=True)

if __name__=="__main__":
    import sys
    if len(sys.argv)>1 and sys.argv[1]=="--run":
        experiment(sys.argv[2],int(sys.argv[3]) if len(sys.argv)>3 else 1)
    elif "--binding" in sys.argv:
        check_binding()
    elif "--binding-permissions" in sys.argv:
        binding_permission()
    elif "--batch" in sys.argv:
        experiment("direct")
        for rep in (1,2,3):
            for name in ("full","no_search_guide"):
                experiment(name,rep)
        for name in ("force_quota","forced_path","forced_nomination"):
            experiment(name)
    else:
        diagnostic()
