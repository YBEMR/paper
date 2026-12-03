"""Gate the replay on updated steady cases and frozen transient witnesses."""

import argparse
from collections import defaultdict, Counter
from itertools import product
import json

import numpy as np

from power import OUT, FAMILIES, EVIDENCE, electrical
from audit import IndependentTile, audit_tasks, csv_rows
from event import (TILE, CompiledTile, Flow, build_tile, classification, evaluate, greedy, idle_state,
                   menu, split_phases, window_history)
from platform32 import NODE, REG, RESULTS, heat_net, save

FLOWS = REG["event"]["flows"]


def archive_cases():
    policies=csv_rows(RESULTS/"event_selected.csv")
    keys={(r["case"],r["flow"]) for r in policies
          if r["case"].startswith("B") and r["policy"]=="energy" and
          r["verdict"]=="violates_temperature" and r["scope"]=="full"}
    wanted={"energy","joint"}
    groups=defaultdict(list)
    for row in csv_rows(RESULTS/"event_sections.csv"):
        key=(row["case"],row["flow"])
        if key in keys and row["policy"] in wanted:
            groups[(*key,row["policy"])].append(row)
    inputs={r["case"]:r for r in csv_rows(RESULTS/"event_menu.csv")}
    return groups,inputs


def common_case(row):
    return dict(mode=row["mode"],power=row["power"],timing=row["timing"],fallback=int(row["fallback"]),
                thermal=row.get("thermal",row.get("family")),ambient_c=float(row["ambient_c"]),
                rpa=float(row["rpa"]),bypass=float(row["bypass"]),c_scale=float(row.get("c_scale",1)))


def setup(case, power_family):
    el=electrical(case["mode"],power_family,case["power"],case["timing"],bool(case["fallback"]))
    net=heat_net(case["thermal"],case["rpa"],case["ambient_c"],case["c_scale"])
    return el,net,case["bypass"],Flow(net,el.alpha),{}


def make_archive_plan(flow_name,rows,el,bypass,tiles):
    phases=FLOWS[flow_name]
    ends = np.cumsum([duration for _,duration in phases])
    plan,sections=[],[]
    for row in sorted(rows,key=lambda r:float(r["time_s"])):
        time=float(row["time_s"])
        load=phases[np.searchsorted(ends,time,side="right")][0]
        g,d=float(row["gpu_mhz"]),float(row["dla_mhz"])
        if g==EVIDENCE["official"]["traditional_gpu_cap_maxn"]:
            g=918
        action=(g,d,int(row["a_dla_per_s"]),int(row["b_dla_per_s"]),load)
        if action not in tiles:
            tag="|".join(str(v) for v in action)
            tiles[action]=build_tile(tag,el,*action,bypass)
        tile=tiles[action]
        if tile is None:
            return None,None
        duration=int(float(row["duration_s"]))
        assert duration%TILE==0 and time+duration<=ends[np.searchsorted(ends,time,side="right")]
        plan.append(tile)
        sections.append((load,duration))
    assert sum(d for _,d in sections)==ends[-1]
    return plan,sections


def independent(plan,phases,el,net,bypass,first):
    state,prior=idle_state(el,net,bypass)
    low,high=np.full(6,-np.inf),np.full(6,-np.inf)
    energy,peak=0.,0.
    compiled,cache={},{}
    for tile,(_,duration) in zip(plan,phases):
        audit_tasks(tile,el,bypass)
        for _ in range(int(duration/TILE)):
            key=(tile.tag,prior)
            if key not in compiled:
                compiled[key]=IndependentTile(tile,prior,el,net,cache)
            state,e,l,h,p=compiled[key].step(state)
            energy+=e
            low,high,peak=np.maximum(low,l),np.maximum(high,h),max(peak,p)
            prior=tile.freq
    status=classification(low,high,peak)
    assert abs(energy-first["energy_j"])<1e-6
    assert abs(low[:3].max()-first["hotspot_lo_c"])<1e-7
    assert abs(low[4]-first["ttp_lo_c"])<1e-7
    assert {status,first["verdict"]}!={"violates_temperature","safe"}
    return dict(independent_verdict=status,energy_error_j=abs(energy-first["energy_j"]),
                independent_hottest_c=high[:3].max(),independent_ttp_c=high[4])


def screen(output):
    groups,inputs=archive_cases()
    screen_rows=[]
    cases={}
    pair=defaultdict(dict)
    for power_family in FAMILIES:
        for (label,flow_name,policy),rows in sorted(groups.items()):
            key=(power_family,label)
            if key not in cases:
                case=common_case(inputs[label])
                cases[key]=(case,setup(case,power_family),{})
            case,(el,net,bypass,flow,compiled),tiles=cases[key]
            plan,phases=make_archive_plan(flow_name,rows,el,bypass,tiles)
            if plan is not None:
                result,_,_=evaluate(plan,phases,el,net,bypass,flow,compiled)
                result.update(independent(plan,phases,el,net,bypass,result))
            else:
                result={"verdict":"deadline_infeasible"}
            pair[(power_family,label,flow_name)][policy]=result["verdict"]
            screen_rows.append(dict(power_family=power_family,archive_case=label,flow=flow_name,
                                    archive_policy=policy,**case,**result))
    save(output,"archive_witness_screen",screen_rows)
    triggers=[(f,label,flow_name,cases[f,label][0]) for (f,label,flow_name),v in pair.items()
              if v.get("energy")=="violates_temperature" and v.get("joint")=="safe"]
    return triggers,screen_rows


def choose_cases(output,triggers):
    groups={}
    for row in csv_rows(output/"full_positive_changes.csv"):
        fam=row["family"]
        if fam not in FAMILIES or row["category"]!="B":
            continue
        g=(fam,row["mode"],float(row["rpa"]))
        priority=(row["timing"]!="nominal",float(row["bypass"]),row["thermal"]!="symmetric",
                  float(row["ambient_c"]),row["power"],row["timing"],int(row["fallback"]),int(row["b_per_s"]))
        if g not in groups or priority<groups[g][0]:
            groups[g]=(priority,row)
    selected=[(fam,common_case(row),"steady_B",None)
              for (fam,_,_),(_,row) in sorted(groups.items())]
    named={(fam,tuple(case.items())) for fam,case,_,_ in selected}
    for fam,label,_,case in triggers:
        if (fam,tuple(case.items())) not in named:
            selected.append((fam,case,"archive_"+label,None))
            named.add((fam,tuple(case.items())))
    return selected


def periodic_diagnostic(output):
    focus=csv_rows(output/"full_positive_changes.csv")
    finite=csv_rows(output/"policy_sections.csv")
    evaluations=[]
    for row in csv_rows(output/"policy_cases.csv"):
        case_id,power_family=row["case_id"],row["power_family"]
        case=common_case(row)
        el,net,bypass,flow,_=setup(case,power_family)
        options,_=menu(el,60,net,bypass)
        chosen=[r for r in finite if r["case_id"]==case_id and r["flow"]=="heavy"
                and r["policy"]=="energy"]
        selected={(float(r["gpu_mhz"]),float(r["dla_mhz"]),int(r["a_dla_per_s"]),int(r["b_dla_per_s"]))
                  for r in chosen}
        analytical=[r for r in focus if r["family"]==power_family and r["category"]=="B"
                    and common_case(r)==case]
        analytical_choice=None
        if analytical:
            matched=next(r for r in analytical if r["b_per_s"]=="60")
            analytical_choice=tuple(float(matched[k]) if k in ("energy_gpu","energy_dla") else int(matched[k])
                                    for k in ("energy_gpu","energy_dla","energy_a_dla","energy_b_dla"))
            trial=build_tile("steady_energy",el,*analytical_choice,60,bypass)
            if trial is None:
                evaluations.append(dict(case_id=case_id,candidate="steady_energy",steady_energy_recipe=1,
                    gpu_mhz=analytical_choice[0],dla_mhz=analytical_choice[1],
                    a_dla_per_s=analytical_choice[2],b_dla_per_s=analytical_choice[3],
                    verdict="deadline_infeasible"))
            elif all((t.freq+t.quotas)!=analytical_choice for t in options.values()):
                options[trial.tag]=trial
        for label,tile in options.items():
            block=CompiledTile(tile,tile.freq,flow)
            state=np.linalg.solve((np.eye(6)-block.a[-1]).T,block.b[-1])
            finish,energy,lo,hi,watts=block.execute(state)
            assert np.max(abs(state-finish))<1e-8
            exact=IndependentTile(tile,tile.freq,el,net,{})
            matrix=exact.xops[-1]
            alt=np.linalg.solve(np.eye(6)-matrix[:6,:6],matrix[:6,7])
            _,e,l,h,p=exact.step(alt)
            assert np.max(abs(alt-state))<1e-8 and abs(e-energy)<1e-7
            act=tile.freq+tile.quotas
            evaluations.append(dict(case_id=case_id,candidate=label,finite_energy_recipe=int(act in selected),
                steady_energy_recipe=int(act==analytical_choice),gpu_mhz=tile.freq[0],dla_mhz=tile.freq[1],
                a_dla_per_s=tile.quotas[0],b_dla_per_s=tile.quotas[1],periodic_energy_j=energy,
                peak_hot_lower_c=max(lo[:3]),peak_hot_upper_c=max(hi[:3]),peak_ttp_upper_c=hi[4],
                power_upper_w=watts,verdict=classification(lo,hi,watts),independent=classification(l,h,p)))
    save(output,"periodic_diagnostic",evaluations)


def run(output,reuse_screen=False):
    if reuse_screen:
        archive=csv_rows(output/"archive_witness_screen.csv")
        by_plan=defaultdict(dict)
        for row in archive:
            key=(row["power_family"],row["archive_case"],row["flow"])
            by_plan[key][row["archive_policy"]]=row
        triggers=[(*key,common_case(plans["energy"])) for key,plans in by_plan.items()
                  if plans.get("energy",{}).get("verdict")=="violates_temperature"
                  and plans.get("joint",{}).get("verdict")=="safe"]
    else:
        triggers,archive=screen(output)
    selected=choose_cases(output,triggers)
    note=dict(archive_replay_rows=len(archive),archive_replay_verdicts=dict(Counter(r["verdict"] for r in archive)),
              retained_archive_thermal_conflicts=len(triggers),policy_replay_cases=len(selected),
              comparison_executed=bool(selected))
    (output/"continuous_gate.json").write_text(json.dumps(note,indent=2,sort_keys=True)+"\n",
                                              encoding="utf-8",newline="\n")
    print(note,flush=True)
    if not selected:
        return
    rows,policies,candidates,traces,sections=[],[],[],[],[]
    for i,(power_family,case,reason,_) in enumerate(selected,1):
        label=f"P{i}"
        el,net,bypass,flow,compiled=setup(case,power_family)
        options={load:menu(el,load,net,bypass)[0] for load in REG["loads_b"]}
        rows.append(dict(case_id=label,power_family=power_family,trigger=reason,**case))
        for name,phases in FLOWS.items():
            meta=dict(case_id=label,flow=name)
            windows=tuple(split_phases(phases))
            pools=[tuple(options[load].values()) for load,_ in windows]
            if any(not p for p in pools):
                policies.append(dict(**meta,policy="all",verdict="empty_menu"))
                continue
            independent_first=greedy(options,phases,el,net,bypass,flow,compiled)
            plans={}
            for plan,segments in [*((p,windows) for p in product(*pools)),independent_first]:
                sig="|".join(f"{t.tag}@{duration:g}" for t,(_,duration) in zip(plan,segments))
                plans.setdefault(sig,(plan,segments))
            scored={}
            for sig,(plan,segments) in plans.items():
                row,_,_=evaluate(plan,segments,el,net,bypass,flow,compiled)
                scored[sig]=row
                candidates.append(dict(**meta,signature=sig,**row))
            allowed=[s for s,row in scored.items() if row["verdict"]!="budget_upper_exceeded"]
            safe=[s for s in allowed if scored[s]["verdict"]=="safe"]
            by_energy=lambda s:scored[s]["energy_j"]
            low=min(allowed or scored,key=by_energy)
            joint=min(safe,key=by_energy) if safe else None
            plan_i,segments_i=independent_first
            first="|".join(f"{t.tag}@{duration:g}" for t,(_,duration) in zip(plan_i,segments_i))
            unique={}
            for method,s in (("energy",low),("independent",first),("joint",joint)):
                common=dict(**meta,policy=method,plans=len(scored),safe_plans=len(safe))
                if s is None:
                    policies.append(dict(**common,verdict="no_certified_safe_menu_plan"))
                    continue
                plan,segments=plans[s]
                row,trace,states=evaluate(plan,segments,el,net,bypass,flow,compiled,keep=True)
                if s not in unique:
                    unique[s]=independent(plan,segments,el,net,bypass,row)
                inherited=list(window_history(plan,segments,el,net,bypass,flow,compiled))
                policies.append(dict(**common,signature=s,**row,**unique[s],
                    extra_j=row["energy_j"]-scored[low]["energy_j"],
                    changed_windows=sum(r["verdict"]!=r["cold_verdict"] for r in inherited)))
                traces.extend(dict(**meta,policy=method,time_s=t,**dict(zip(NODE,values)))
                              for t,*values in trace)
                for tile,(time,duration,initial,finish,lower,upper) in zip(plan,states):
                    sections.append(dict(**meta,policy=method,time_s=time,duration_s=duration,
                        gpu_mhz=tile.freq[0],dla_mhz=tile.freq[1],a_dla_per_s=tile.quotas[0],
                        b_dla_per_s=tile.quotas[1],initial_hot_c=max(initial[:3]),final_hot_c=max(finish[:3]),
                        peak_hot_upper_c=max(upper[:3]),peak_ttp_upper_c=upper[4]))
        print(label,power_family,reason,flush=True)
    save(output,"policy_cases",rows)
    save(output,"policy_replay",policies)
    if candidates:
        save(output,"policy_sections",sections)
        save(output,"policy_candidates",candidates,True)
        save(output,"policy_traces",traces,True)
        periodic_diagnostic(output)


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--output",type=lambda s:OUT.parent/s,default=OUT)
    p.add_argument("--screen-only",action="store_true")
    p.add_argument("--reuse-screen",action="store_true")
    p.add_argument("--periodic-only",action="store_true")
    args=p.parse_args()
    if args.periodic_only:
        periodic_diagnostic(args.output)
    elif args.screen_only:
        triggers,rows=screen(args.output)
        print(f"{len(rows)} frozen witnesses; {len(triggers)} retained thermal conflicts")
    else:
        run(args.output,args.reuse_screen)
