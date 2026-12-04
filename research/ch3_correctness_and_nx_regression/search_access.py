"""Locate persistent, directly certified search gaps and change one mechanism once."""
from contextlib import contextmanager
import json
import sys

from adapter import CorrectedPlanner, traced_beam
from nx_trial import OUT, OLD, campaign, pack, planner_for, read, trial_row, write

@contextmanager
def rule_override(**changes):
    saved = {name:campaign.RULE[name] for name in changes}
    campaign.RULE.update(changes)
    try:
        yield
    finally:
        campaign.RULE.update(saved)

def source_candidate(case, ref):
    original = case in ("L1","L2")
    filename = ("original_C2_permissions_certificates.csv.gz" if original
                else "independent_candidate_certificates.csv.gz")
    permission = "fixed" if case == "L1" else "joint"
    return next(r for r in read(OLD/filename) if r["candidate"]==ref and
        (r["permission"]==permission if original else r["case"]==case))

def inspect_witness(planner, seq, repetitions):
    first = []
    for repeat in repetitions:
        arrived=[]
        def observe(window, children, chosen,width,keys,sat):
            prefix = seq[:window+1]
            match = next((p for p in children if p.recipe==prefix),None)
            arrived.append((window+1,match is not None,prefix in chosen,width,sat,
                match.risk if match is not None else None,
                match.drain if match is not None else None))
        paths,_ = traced_beam(planner,True,repeat,observe)
        stages = [row for row in arrived if not row[2]]
        first.append(dict(repeat=repeat, first_loss=stages[0][0] if stages else None,
            first_loss_arrived=stages[0][1] if stages else None,
            loss_width=stages[0][3] if stages else None,
            loss_saturation=stages[0][4] if stages else None,
            loss_risk=stages[0][5] if stages else None,
            loss_drain=stages[0][6] if stages else None,
            exact_terminal=any(x.recipe==seq for x in paths),
            mapping_terminal=any(tuple(a[2:] for a in x.recipe)==tuple(a[2:] for a in seq) for x in paths)))
    return first

def scan():
    manifest = json.loads((OUT/"protocol_evidence.json").read_text(encoding="utf8"))
    by_case = {c["case"]:c for c in manifest["cases"]}
    summary = read(OUT/"margin_candidates.csv")
    rows=[]
    eligible=[]
    for r in summary:
        if r["planned"]!="True":continue
        case_id,limit=r["case"],float(r["limit_C"])
        name=f"parts/{case_id}_{limit:g}_rebuilt"
        if not (OUT/(name+"_complete.json")).exists():
            continue
        full=[x for x in read(OUT/(name+"_runs.csv")) if x["arm"]=="full"]
        safe=[float(x["energy_J"]) for x in full if x["safe"]=="True"]
        if len(full)!=3 or (safe and min(safe)<=float(r["safe_energy_J"])+1e-6):
            continue
        case=by_case[case_id] | {"limit_C":limit}
        ref=source_candidate(case_id,r["safe_id"])
        planner=planner_for(case)
        phases=planner.study.recipes[0]["phases"]
        actions=[tuple(x) for x in json.loads(ref["actions"])]
        seq=tuple(a for a,(_,span) in zip(actions,json.loads(phases),strict=True) for _ in range(span))
        direct,_,_=planner.certificate(seq)
        assert direct["status"]=="safe" and abs(direct["energy_J"]-float(ref["energy_J"]))<1e-8
        missing=[j for j,(count,action) in enumerate(zip(planner.counts,seq),1)
                 if action not in {x[0] for x in planner.proposals[count]}]
        baseline_dp=read(OUT/(name+"_dp.csv.gz"))
        sig=pack(tuple(a[2:] for a in seq))
        trace=inspect_witness(planner,seq,(1,2,3))
        for t in trace:
            nominated=[x for x in baseline_dp if x["arm"]=="full" and int(x["repeat"])==t["repeat"]
                       and x["mapping"]==sig]
            rows.append(dict(case=case_id,limit_C=limit,witness_id=ref["candidate"],
               witness_J=direct["energy_J"], witness_peak_C=direct["hot_hi_C"],
               best_full_J=min(safe) if safe else None,missing_menu_windows=pack(missing),
               nominated=bool(nominated),nominated_ranks=pack([int(x["nomination"]) for x in nominated]),**t))
        policy=("quota" if missing else "beam" if not all(t["mapping_terminal"] for t in trace)
                else "nomination" if not all(t["nominated"] for t in rows[-3:]) else "trace_variants")
        eligible.append((case,planner,seq,policy))
    return rows,eligible

def main():
    rows,eligible=scan()
    if "--scan" in sys.argv:
        print(json.dumps(rows,indent=2),flush=True)
        return
    write("persistent_witness_traces.csv",rows)
    if (OUT / "mechanism_diagnostic.json").exists():
        return
    # The earliest positive margin where a fixed-clock pooled reference is
    # cheaper than every delivered full trial, independent of its algorithm arm.
    choices=sorted(eligible,key=lambda x:(80-x[0]["limit_C"],x[0]["permission"]!="fixed",x[0]["case"]))
    if not choices:
        write("mechanism_diagnostic.json",{"reason":"No certified pool witness was cheaper than every delivered full trial."})
        return
    c,p,seq,policy=choices[0]
    if policy=="quota":
        stage = list(p.study.stage)
        n=len(stage)
        from candidates import action
        greatest=campaign.RULE["proposal_max"]
        for count,recipe in dict.fromkeys(zip(p.counts,seq)):
            matching=[r for r in stage if (r["pair"],r["permission"],int(r["A"]),int(r["B"]))==
                      (p.pair,p.permission,*count)]
            menu=list(dict.fromkeys(action(json.loads(r["action"])) for r in matching))
            if recipe not in menu:
                stage.append(dict(pair=p.pair,permission=p.permission,A=str(count[0]),B=str(count[1]),action=pack(recipe)))
                menu.append(recipe)
            greatest=max(greatest,menu.index(recipe)+1)
        p.study.stage=stage
        with rule_override(proposal_max=greatest):
            target=CorrectedPlanner(p.study,c)
            outcome,_,dp=trial_row(target,c,"full",1,"quota_diagnostic")
        change={"previous_cap":campaign.RULE["proposal_max"],"new_cap":greatest,"new_entries":len(stage)-n}
    elif policy=="beam":
        start=campaign.RULE["beam_start"]
        with rule_override(beam_start=start+8):
            outcome,_,dp=trial_row(p,c,"full",1,"beam_diagnostic")
            widened=inspect_witness(p,seq,(1,))
        change={"previous_beam_start":start,"new_beam_start":start+8,"maximum_unchanged":campaign.RULE["beam_max"],
                "new_trace":widened}
    elif policy=="nomination":
        cap=campaign.RULE["mapping_nominations"]
        # These runs use the frozen seed and unchanged search, with one more mapping slot.
        with rule_override(mapping_nominations=cap+1):
            outcome,_,dp=trial_row(p,c,"full",1,"nomination_diagnostic")
        change={"previous_nomination_cap":cap,"new_nomination_cap":cap+1}
    else:
        write("mechanism_diagnostic.json",{"case":c,"reason":"Mapping already nominated; diagnose its representative trajectory."})
        return
    write("mechanism_diagnostic.json",{"case":c,"intervention":policy,"change":change,"outcome":outcome})
    write("mechanism_diagnostic_dp.csv.gz",dp)

if __name__=="__main__":
    main()
