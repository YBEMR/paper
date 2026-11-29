"""Trace map selection, physical outcomes, and strict common-start comparisons."""
from collections import defaultdict
from statistics import mean,median
from ablation_data import CASES, OUT, change, interval_outcome, read, records, unit, write


def groups(rows):
    result=defaultdict(list)
    for row in rows:
        result[unit(row)].append(row)
    return result


def by_event(rows, kind, task=None):
    return [r for r in rows if r.get("event")==kind and (task is None or r.get("task")==task)]


def extract(cell, events):
    case,arm,rep=unit(cell)
    folder=OUT/"audit"/case/f"r{rep}-{arm}"
    end=float(cell["charged_s"])
    refine=[r for r in records(folder/"refine.jsonl.gz") if r["t"]<=end]
    select=by_event(refine,"end","selection")
    selection=select[-1] if select else {}
    started={int(r.get("rank",1)):r for r in by_event(refine,"map_start")}
    eligible=[e for e in events if int(e["eligible"])]
    search={e["plan"]:e for e in events if e["stream"]=="search"}
    search.update({e["plan"]:e for e in eligible if e["stream"]=="search"})
    plans=selection.get("seeds",[])
    if not plans and started:
        plans=[r["seed"] for _,r in sorted(started.items())]
    if not plans and by_event(refine,"begin","handoff"):
        plans=[by_event(refine,"begin","handoff")[0]["plan"]]
    assert len(plans)==len(set(plans))<=4
    if arm=="Single-Safe-Map":
        assert len(plans)<=1
    if arm=="No-Global-DVFS":
        assert not plans and not refine
    displaced=selection.get("displaced") or {}
    forecasts=[]
    attempts=[]
    optimizer=[r for r in records(folder/"optimization.jsonl.gz") if r["t"]<=end]
    for position,plan in enumerate(plans,1):
        seed=search[plan]
        source=seed["status"]
        matching_start=next((r for r in started.values() if r["seed"]==plan),{})
        rank=int(matching_start.get("rank",4 if source=="HOT" else position))
        if arm in ("Single-Safe-Map","Safe-Maps-Only"):
            assert source=="SAFE"
        def same_rank(r):
            return int(r.get("rank",1))==rank
        rank_rows=[r for r in refine if same_rank(r)]
        start=started.get(rank,{})
        handoff=by_event(rank_rows,"begin","handoff")
        opened=bool(start or handoff)
        finished=by_event(rank_rows,"map_end")
        if not started and not finished:
            finished=by_event(rank_rows,"natural")
        local_ledger=[e for e in eligible if e["stream"]=="refine" and int(e.get("rank") or 1)==rank]
        local=seed if source=="SAFE" else {}
        for e in local_ledger:
            assert e["device_map_sha256"]==seed["device_map_sha256"],(case,arm,rep,rank)
            if e["status"]=="SAFE" and (not local or float(e["hi"])<float(local["lo"])):
                local=e
        mapdir=folder/f"map{rank}"
        evfile=mapdir/"events.jsonl.gz"
        if not evfile.exists() and len(plans)==1:
            evfile=folder/"events.jsonl.gz"
        optimization=[e for e in records(evfile) if e["t"]<=end]
        dps=[e for e in optimization if e["kind"]=="dp"]
        phys=[e for e in optimization if e["kind"]=="physical"]
        assert all(e["thermal"]==(arm!="No-Thermal-DVFS") for e in dps+phys)
        obs=[e for e in optimizer if e["rank"]==f"map{rank}"]
        launches=[e for e in obs if e["event"]=="solve_begin"]
        finishes=[e for e in obs if e["event"]=="solve_end"]
        for attempt in launches:
            reserve=attempt["reserve_ticks"]
            done=next((v for v in finishes if v["reserve_ticks"]==reserve and v["t"]>=attempt["t"]),{})
            dp=next((v for v in dps if v["reserve"]==reserve and v["t"]>=attempt["t"]),{})
            assert attempt["thermal"]==(arm!="No-Thermal-DVFS")
            attempts.append(dict(case=case,arm=arm,rep=rep,rank=rank,seed_plan=plan,
                reserve_ticks=reserve,retry=int(reserve>0),thermal=int(attempt["thermal"]),begin_t=attempt["t"],
                end_t=done.get("t"),completed=int(bool(done)),elapsed_s=done.get("elapsed"),
                observed_s=(done.get("t",end)-attempt["t"]),objective=dp.get("objective"),
                delivered_dp_return=int(bool(dp)),illegal_post=int(any(e["kind"]=="illegal_post" and
                    e.get("reserve")==reserve for e in optimization))))
        actual=next((e for e in reversed(local_ledger) if e["status"]=="SAFE"),{})
        forecasts.append(dict(case=case,arm=arm,rep=rep,rank=rank,seed_plan=plan,source_status=source,
            nomination_position=position,seed_delivered_in_time=int(seed["eligible"]),seed_observed_t=seed["t"],
            seed_trace_sha256=seed["trace_sha256"],device_map_sha256=seed["device_map_sha256"],
            seed_frequency_sha256=seed["frequency_sha256"],seed_J=seed["J"],seed_lo=seed["lo"],seed_hi=seed["hi"],
            nomination_t=selection.get("t"),started=int(opened),start_t=start.get("t",handoff[0]["t"] if handoff else None),
            completed=int(bool(finished)),end_t=finished[-1]["t"] if finished else None,
            optimization_started=int(any(e["event"]=="begin" for e in obs)),
            optimization_returned=int(any(e["event"]=="end" for e in obs)),
            dp_started=len(launches),dp_returned=len(finishes),retry_started=sum(e["reserve_ticks"]>0 for e in launches),
            dp_completed=len(dps),thermal_dp_completed=sum(e["thermal"] for e in dps),
            nonthermal_dp_completed=sum(not e["thermal"] for e in dps),
            retry_completed=sum(e["reserve"]>0 for e in dps),dp_elapsed_s=sum(e["elapsed_s"] for e in dps),
            certified=len(local_ledger),safe_certified=sum(e["status"]=="SAFE" for e in local_ledger),
            hot_recovered=int(source=="HOT" and bool(actual)),local_safe_J=local.get("J"),
            local_safe_lo=local.get("lo"),local_safe_hi=local.get("hi"),local_safe_plan=local.get("plan"),
            certified_result_J=actual.get("J"),certified_result_plan=actual.get("plan"),
            certified_result_lo=actual.get("lo"),certified_result_hi=actual.get("hi"),
            local_improved=int(source=="SAFE" and bool(local) and float(local["hi"])<float(seed["lo"])),
            local_saving_pct=change(local["J"],seed["J"]) if source=="SAFE" and local else None,
            mapping_preserved=int(bool(local_ledger)) if local_ledger else None,
            won=int(bool(actual) and any(e["plan"]==cell["plan"] for e in local_ledger) and
                    cell["stage"] in {e["stage"] for e in local_ledger if e["plan"]==cell["plan"]}),
            displaced_safe_plan=displaced.get("plan") if source=="HOT" else None))
    if len(plans)>1:
        assert len({r["device_map_sha256"] for r in forecasts})==len(plans)
    early=[e for e in eligible if e["stream"]=="search" and float(e["t"])<=55.]
    safe_maps={e["device_map_sha256"] for e in early if e["status"]=="SAFE"}
    hot_maps={e["device_map_sha256"] for e in early if e["status"]=="HOT"}
    stat=dict(case=case,arm=arm,rep=rep,selection_observed=int(bool(select)),nominated=len(plans),
        started=sum(r["started"] for r in forecasts),completed=sum(r["completed"] for r in forecasts),
        safe_mapping_candidates=selection.get("safe_count"),hot_exclusive_mapping_candidates=selection.get("hot_only"),
        shared_mapping_candidates=selection.get("shared"),hot_eligible=selection.get("eligible"),
        observed_safe_maps_by_55=len(safe_maps),observed_hot_maps_by_55=len(hot_maps),
        observed_shared_maps_by_55=len(safe_maps & hot_maps),observed_hot_only_maps_by_55=len(hot_maps-safe_maps),
        hot_nominated=sum(r["source_status"]=="HOT" for r in forecasts),
        hot_recovered=sum(r["hot_recovered"] for r in forecasts),winning_rank=next((r["rank"] for r in forecasts if r["won"]),None),
        fourth_safe_plan=displaced.get("plan"),fourth_safe_J=displaced.get("J"))
    return forecasts,stat,attempts


def matches(forecasts,stage_rows=()):
    selections=groups(forecasts)
    pre={unit(r):r for r in stage_rows}
    result,costs=[],[]
    for obj in CASES:
        c=obj["id"]
        for rep in (1,2,3):
            full=selections[c,"Full",rep]
            thermal_free=selections[c,"No-Thermal-DVFS",rep]
            def signature(r):
                return r["seed_plan"],r["seed_trace_sha256"],r["device_map_sha256"],r["seed_frequency_sha256"]
            left={signature(r):r for r in full}
            right={signature(r):r for r in thermal_free}
            for ident in sorted(set(left)|set(right)) or [None]:
                a,b=left.get(ident,{}),right.get(ident,{})
                common=bool(a and b)
                comparable=bool(common and a["certified_result_plan"] and b["certified_result_plan"])
                result.append(dict(case=c,rep=rep,seed_plan=ident[0] if ident else None,
                    seed_trace_sha256=ident[1] if ident else None,device_map_sha256=ident[2] if ident else None,
                    seed_frequency_sha256=ident[3] if ident else None,common_start=int(common),
                    retained_rank=a.get("rank"),removed_rank=b.get("rank"),
                    retained_seed_delivered_in_time=a.get("seed_delivered_in_time"),
                    removed_seed_delivered_in_time=b.get("seed_delivered_in_time"),
                    retained_completed=a.get("completed"),removed_completed=b.get("completed"),
                    retained_safe_certified=a.get("safe_certified"),removed_safe_certified=b.get("safe_certified"),
                    paired_safe_outputs=int(comparable),retained_local_J=a.get("local_safe_J"),
                    removed_local_J=b.get("local_safe_J"),retained_result_J=a.get("certified_result_J"),
                    removed_result_J=b.get("certified_result_J"),
                    retained_result_lo=a.get("certified_result_lo"),retained_result_hi=a.get("certified_result_hi"),
                    removed_result_lo=b.get("certified_result_lo"),removed_result_hi=b.get("certified_result_hi"),
                    output_interval_result=interval_outcome({"lo":a["certified_result_lo"],"hi":a["certified_result_hi"]},
                        {"lo":b["certified_result_lo"],"hi":b["certified_result_hi"]}) if comparable else None,
                    local_saving_pct=change(a["local_safe_J"],b["local_safe_J"]) if comparable else None,
                    output_saving_pct=change(a["certified_result_J"],b["certified_result_J"]) if comparable else None,
                    reason=("two delivered SAFE proposals" if comparable else "common start, missing paired SAFE proposal"
                            if common else "no nominations" if ident is None else "initial state not matched")))
            safe_only=selections[c,"Safe-Maps-Only",rep]
            for hot in [r for r in full if r["source_status"]=="HOT"]:
                fourth=next((r for r in safe_only if r["seed_plan"]==hot["displaced_safe_plan"]),{})
                observed=bool(fourth and fourth["certified_result_plan"])
                both=bool(observed and hot["certified_result_plan"])
                alternatives=[dict(local_safe_J=r["certified_result_J"],local_safe_lo=r["certified_result_lo"],
                                   local_safe_hi=r["certified_result_hi"]) for r in safe_only
                              if r["rank"]!=fourth.get("rank") and r["certified_result_plan"]]
                safe_pre=pre.get((c,"Safe-Maps-Only",rep),{})
                if safe_pre.get("pre_plan"):
                    alternatives.append(dict(local_safe_J=safe_pre["pre_J"],local_safe_lo=safe_pre["pre_lo"],
                                             local_safe_hi=safe_pre["pre_hi"]))
                reference=min(alternatives,key=lambda p:float(p["local_safe_J"])) if alternatives else {}
                costs.append(dict(case=c,rep=rep,hot_seed=hot["seed_plan"],displaced_safe_plan=hot["displaced_safe_plan"],
                    safe_only_rank=fourth.get("rank"),safe_only_started=fourth.get("started"),
                    safe_only_completed=fourth.get("completed"),safe_only_matched=int(bool(fourth)),
                    displaced_observed=int(observed),hot_recovered=hot["hot_recovered"],
                    displaced_local_J=fourth.get("local_safe_J") if observed else None,hot_local_J=hot["local_safe_J"],
                    safe_only_best_without_fourth_refinement_J=reference.get("local_safe_J") if observed else None,
                    displaced_improved_safe_only_incumbent=int(float(fourth["local_safe_hi"])<float(reference["local_safe_lo"]))
                        if observed and reference else None,
                    displaced_incremental_J=max(0.,float(reference["local_safe_J"])-float(fourth["local_safe_J"]))
                        if observed and reference and float(fourth["local_safe_hi"])<float(reference["local_safe_lo"])
                        else 0. if observed and reference else None,
                    hot_vs_displaced_saving_pct=change(hot["local_safe_J"],fourth["local_safe_J"]) if both else None))
    return result,costs


def main():
    events=groups(read("certificates"))
    maps,stats,attempts=[],[],[]
    for cell in read("cells"):
        selected,summary,solves=extract(cell,events[unit(cell)])
        maps.extend(selected)
        stats.append(summary)
        attempts.extend(solves)
    write("nominations",maps,("case","arm","rep","rank","seed_plan","started","completed","hot_recovered","won"))
    write("map_cells",stats,("case","arm","rep","nominated","started","completed","hot_nominated","hot_recovered"))
    write("dp_attempts",attempts,("case","arm","rep","rank","seed_plan","reserve_ticks","thermal","begin_t","end_t","completed"))
    common,costs=matches(maps,read("stages"))
    write("matched_starts",common)
    flows=[]
    for obj in CASES:
        same=[m for m in common if m["case"]==obj["id"] and m["common_start"]]
        safe=[m for m in same if m["paired_safe_outputs"]]
        rep_means=[mean(m["output_saving_pct"] for m in safe if m["rep"]==rep) for rep in (1,2,3)
                   if any(m["rep"]==rep for m in safe)]
        flows.append(dict(case=obj["id"],matched_seeds=len(same),paired_safe_outputs=len(safe),
            distinct_safe_initial_plans=len({m["seed_plan"] for m in safe}),observed_repeats=len(rep_means),
            median_over_repeat_mean_saving_pct=median(rep_means) if rep_means else None))
    write("matched_flow_effects",flows)
    write("fourth_opportunity",costs,("case","rep","hot_seed","displaced_safe_plan","safe_only_matched",
                                      "displaced_observed","hot_recovered","hot_vs_displaced_saving_pct"))


if __name__=="__main__":
    main()
