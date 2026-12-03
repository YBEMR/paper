"""Replay registered winners and counterfactual prefixes with an identical suffix."""

from collections import defaultdict
import json
from types import SimpleNamespace

import numpy as np

from catalog import CASES, LEGACY, OUT, STANDARD, Action, CapacityModel, Physical, analytics, bind, csv_rows, save, write_json
from evidence import LIMIT, snapshot
from thermal import cert
from audit import IndependentTile
from windows import WindowProblem, digest

GROUPS = (("ordinary","greedy"), ("greedy","multi_current"), ("greedy","single_forecast"),
          ("multi_current","chapter3"), ("single_forecast","chapter3"))


def parse_recipe(recipe):
    result = []
    for item in filter(None,recipe.split("|")):
        clock, quotas = item.split(":")
        g,d = map(float,clock.split("/"))
        a,b = map(int,quotas.split("/"))
        result.append(Action(g,d,a,b))
    return tuple(result)


def encode_recipe(seq):
    return "|".join(a.text for a in seq)


def prefixes(seq):
    ids = ["root"]
    for a in seq:
        ids.append(digest(ids[-1],a))
    return ids


def certified(recipe, problem):
    values, _, _ = problem.certify(recipe)
    if values["status"] in ("hot","safe"):
        assert values["independent"] == values["status"]
    return values


def save_schedule(folder, problem, seq):
    values, output, s = problem.certify(seq,trace=True)
    assert output is not None
    r = problem.replay
    left,right,power = output[0]
    trace = output[1]
    select = (s.stream.release >= r.offset-1e-9) | (s.end[:,3] > r.offset+1e-9)
    event = []
    for i in np.flatnonzero(select):
        for j in np.flatnonzero(s.lane[i]>=0):
            event.append(dict(request=int(i), kind="AB"[s.stream.kind[i]], mapped="GPU" if s.mapped[i]==0 else "DLA",
                release_s=s.stream.release[i]-r.offset, deadline_s=s.stream.deadline[i]-r.offset,
                resource=("CPU_pre","GPU","DLA","CPU_post")[s.lane[i,j]], phase=int(j),
                ready_s=s.ready[i,j]-r.offset, start_s=s.start[i,j]-r.offset, end_s=s.end[i,j]-r.offset,
                increment_w=s.watts[i,j]))
    save(folder,"request_stages",event,True)
    save(folder,"window_actions",[dict(window=i+1,a=rate[0],b=rate[1],gpu=a.gpu,dla=a.dla,a_dla=a.a,b_dla=a.b,
          pending_at_entry=len(snapshot(s,r.offset+i))) for i,(rate,a) in enumerate(zip(problem.rates,seq))])
    nodes = ("cpu","gpu","dla","internal","ttp","sink")
    times = np.r_[left[0],right]-r.offset
    save(folder,"thermal_events",[dict(time_s=times[i],**{f"{k}_c":t for k,t in zip(nodes,trace[i])},
        **({f"{k}_w_until_next":q for k,q in zip(nodes,power[i])} if i<len(power) else {}))
        for i in range(len(times))],True)
    switches = [dict(start_s=a-r.offset,effect_s=b-r.offset,device=("GPU" if lane==1 else "DLA"),mhz=f)
                for a,b,lane,f in s.switches if b>r.offset+1e-9]
    if switches:
        save(folder,"actual_switches",switches)
    write_json(folder/"independent.json",values | dict(ambient_c=r.net.ambient,
               initial_accelerator_mhz=list(r.initial),inherited_queue=snapshot(s,r.offset),
               certificate_horizon_s=r.horizon+r.tail,recipe=encode_recipe(seq)))
    return values


def future_menu_count(problem,seq):
    state,outcome = problem.follow(seq)
    if state is None:
        return dict(prefix_state=outcome,safe_children=0,nonthermal_children=0)
    r = problem.replay
    temp = r.thermal.to_temp(state.mode)
    result = dict(prefix_state=cert(state.lo,state.hi,state.power),prefix_energy_j=state.energy,
                  boundary_hot_c=max(temp[:3]),boundary_ttp_c=temp[4],prefix_peak_hot_c=max(state.hi[:3]),
                  prefix_hot_upper_margin_c=max(state.hi[:3])-97.,prefix_state_hash=state.id,
                  working_at_boundary=len(snapshot(r.make(seq),r.offset+len(seq))))
    if len(seq)==len(problem.rates):
        return result | dict(safe_children=0,nonthermal_children=0)
    children = [problem.step(state,a,"current")[0] for a in problem.menu[problem.rates[len(seq)]]]
    result["nonthermal_children"] = sum(n is not None for n in children)
    result["safe_children"] = sum(n is not None and cert(n.lo,n.hi,n.power)=="safe" for n in children)
    return result


def controlled_suffix(problem, preferred, alternative, try_cuts):
    records = []
    for k in try_cuts:
        if k >= len(preferred):
            continue
        lp, rp = preferred[:k], alternative[:k]
        if lp==rp or len(rp)!=k:
            continue
        suffix = preferred[k:]
        combo = (*rp,*suffix)
        physical = certified(combo,problem)
        a_info = future_menu_count(problem,lp)
        b_info = future_menu_count(problem,rp)
        record = dict(cut=k,suffix=encode_recipe(suffix),preferred_prefix=encode_recipe(lp),
                      other_prefix=encode_recipe(rp),swapped_recipe=encode_recipe(combo),
                      swapped_status=physical["status"],swapped_hot_hi=physical.get("hot_hi"),
                      swapped_ttp_hi=physical.get("ttp_hi"),swapped_energy_j=physical.get("energy_j"),
                      swapped_independent=physical.get("independent"),
                      swapped_min_slack_s=physical.get("minimum_deadline_slack_s"),
                      **{"preferred_"+key:val for key,val in a_info.items()},
                      **{"other_"+key:val for key,val in b_info.items()})
        records.append(record)
    return records


def group_rows(path):
    result = defaultdict(dict)
    for row in csv_rows(path):
        result[row["id"],row["protocol"]][row["policy"]] = row
    return result


def mechanism_pairs(registered,catalog):
    by_id = {r["id"]:r for r in registered["finite"]}
    all_rows = group_rows(OUT/"mechanism_results.csv")
    candidates = []
    for (key,protocol),methods in sorted(all_rows.items()):
        for control,treatment in GROUPS:
            left,right = methods[control],methods[treatment]
            if not right["recipe"]:
                continue
            diff = float(left["energy_j"])-float(right["energy_j"]) if left["recipe"] else None
            if not left["recipe"] or diff>1e-5:
                priority = (protocol!="equal_evaluations",left["recipe"]!="",-(diff or 0.))
                candidates.append((priority,key,protocol,control,treatment,left,right))
    saved = defaultdict(int)
    lookups = {}
    result = []
    for _,key,protocol,control,treatment,left,right in sorted(candidates,key=lambda p:p[:5]):
        if saved[protocol,control,treatment]>=2:
            continue
        winner = parse_recipe(right["recipe"])
        loser = parse_recipe(left["recipe"] or left["diagnostic_recipe"])
        if not loser:
            continue
        stat = protocol,control
        if stat not in lookups:
            lookups[stat] = {(r["id"],r["parent"],r["action"]):r["result"] for r in
                             csv_rows(OUT/"trials"/f"{protocol}_{control}.csv.gz")}
        log = lookups[stat]
        ids = prefixes(winner)
        divergence = next((i for i,(a,b) in enumerate(zip(winner,loser),1) if a!=b),len(loser)+1)
        gate = next((i for i,a in enumerate(winner,1) if log.get((key,ids[i-1],a.text)) not in ("retained","terminal")),None)
        if gate is None:
            continue
        row = by_id[key]
        problem = WindowProblem(row,Physical(CASES[row["mode"],row["rpa"]]),catalog,"common")
        cuts = sorted(set((divergence,gate,min(max(divergence,gate)+1,15),min(len(loser),15))))
        for entry in controlled_suffix(problem,winner,loser,cuts):
            result.append(dict(id=key,protocol=protocol,control=control,treatment=treatment,
                control_delivered=int(bool(left["recipe"])),winner_j=float(right["energy_j"]),
                control_j=float(left["energy_j"]) if left["recipe"] else "", first_different_window=divergence,
                lost_window=gate,lost_reason=log.get((key,ids[gate-1],winner[gate-1].text),"not_evaluated"),
                same_count=int(left["evaluated"]==right["evaluated"]), **entry))
        saved[protocol,control,treatment]+=1
    return result


def hard_witnesses(registered,catalog):
    targets = {r["id"]:r for r in registered["finite"] if r["difficult"]}
    archive = csv_rows(LEGACY/"results/transitions.csv")
    data = csv_rows(OUT/"hard_results.csv")
    folders = []
    pairs = []
    for case,row in targets.items():
        successes = [r for r in data if r["id"]==case and r["recipe"]]
        if not successes:
            continue
        old_results = [r for r in successes if r["tier"]=="old"]
        physical = Physical(CASES[row["mode"],row["rpa"]])
        saved = set()
        for v in sorted(successes,key=lambda k:float(k["energy_j"])):
            seq = parse_recipe(v["recipe"])
            if seq in saved:
                continue
            problem = WindowProblem(row,physical,catalog,v["tier"])
            assert all(a in problem.menu[r] for a,r in zip(seq,problem.rates))
            name = case+"_"+v["tier"]+"_"+v["policy"]
            vals = save_schedule(OUT/"witnesses"/name,problem,seq)
            assert vals["independent"]=="safe"
            folders.append(dict(id=case,witness=name,tier=v["tier"],policy=v["policy"],energy_j=vals["energy_j"],
                hot_hi=vals["hot_hi"],ttp_hi=vals["ttp_hi"],min_slack_s=vals["minimum_deadline_slack_s"]))
            saved.add(seq)
        if old_results:
            winning = min(old_results,key=lambda r:float(r["energy_j"]))
            recipe = parse_recipe(winning["recipe"])
            baseline = next(r for r in archive if r["policy"]=="greedy" and
                            all(r[k]==row[k] for k in ("mode","rpa","flow","entry")))
            loser = parse_recipe(baseline["recipe"])
            problem = WindowProblem(row,physical,catalog,"old")
            past = save_schedule(OUT/"witnesses"/(case+"_legacy_greedy"),problem,loser)
            assert past["independent"]=="hot" and abs(past["hot_hi"]-float(baseline["hot_hi"]))<1e-8
            # Replay the certified old recipe in each strictly larger directory.
            for tier in ("analytic","common","wide"):
                expanded = WindowProblem(row,physical,catalog,tier)
                assert all(a in expanded.menu[r] for a,r in zip(recipe,expanded.rates))
                check = certified(recipe,expanded)
                assert check["independent"]=="safe"
                pairs.append(dict(id=case,kind="larger_domain_contains_witness",tier=tier,
                                  winner_energy_j=check["energy_j"],winner_hot_hi=check["hot_hi"],
                                  swapped_status="safe",swapped_independent="safe",swapped_recipe=encode_recipe(recipe)))
            for pair in controlled_suffix(problem,recipe,loser,range(1,9)):
                pairs.append(dict(id=case,kind="same_suffix_with_legacy_prefix",tier="old",
                                  winner_energy_j=float(winning["energy_j"]),winner_hot_hi=float(winning["hot_hi"]),
                                  legacy_hot_hi=past["hot_hi"],legacy_energy_j=past["energy_j"],**pair))
    assert folders and pairs
    save(OUT,"hard_witness_index",folders)
    save(OUT,"hard_paired_suffix",pairs)


def one_window_boundary(registered,catalog):
    """Exhaust every physically screened integer action at the exact warm seam."""
    frozen = bind()[0]
    counts = []
    evidence = []
    for row in (r for r in registered["finite"] if r["difficult"]):
        key = row["mode"],row["rpa"]
        model = Physical(CASES[key])
        problem = WindowProblem(row,model,catalog,"wide")
        replay = problem.replay
        rates = problem.rates[0]
        g = CapacityModel(CASES[key]).grid(*rates)
        ids = np.flatnonzero(g.allowed)
        analytic = analytics(g,ids,model,rates,frozen)
        raw = catalog["/".join(map(str,(*key,*rates)))]
        groups = {name:{Action(*v["action"]) for v in raw[name]} for name in ("old","common","wide")}
        groups["analytic_only"] = analytic
        groups["full_grid"] = set()
        points = []
        for i in ids:
            gpu,dla,a,b = g.quota[i]
            action = Action(float(gpu),float(dla),int(a),int(b))
            groups["full_grid"].add(action)
            node, why = problem.step(problem.initial(),action,"current")
            point = dict(id=row["id"], action=action.text, **{k:int(action in v) for k,v in groups.items()})
            if node is None:
                points.append((action,point | dict(cert=why)))
            else:
                points.append((action,point | dict(cert=cert(node.lo,node.hi,node.power),hot_hi=max(node.hi[:3]),
                     ttp_hi=node.hi[4],min_thermal_room_c=-float(max(node.hi-LIMIT)),energy_j=node.energy,power_w=node.power)))
        evidence.extend(v for _,v in points)
        for name,menu in groups.items():
            selected = [(a,v) for a,v in points if a in menu]
            physical = [(a,v) for a,v in selected if v["cert"] in ("safe","hot","unresolved")]
            safe = [(a,v) for a,v in physical if v["cert"]=="safe"]
            best = min(safe,key=lambda x:(x[1]["energy_j"],x[0]),default=None)
            coolest = min(physical,key=lambda x:(x[1]["hot_hi"],x[1]["energy_j"],x[0]),default=None)
            entry = dict(id=row["id"], menu=name, candidates=len(selected), nonthermal=len(physical), safe=len(safe),
                         safe_outside_analytic=sum(a not in analytic for a,v in safe))
            for role,choice in (("lowest_safe_energy",best),("lowest_hotspot",coolest)):
                if choice is None:
                    continue
                a,v = choice
                s = replay.make((a,))
                ledger = replay.slice(s,0,1)
                tile = IndependentTile(SimpleNamespace(freq=replay.initial,intervals=list(zip(*ledger))),
                                       replay.initial,replay.el,replay.net,{})
                init = replay.thermal.to_temp(replay.y0)-replay.net.ambient
                _,en,lo,hi,power = tile.step(init)
                independent_status = cert(lo,hi,power)
                assert abs(en-v["energy_j"])<1e-7 and {v["cert"],independent_status}!={"safe","hot"}
                entry.update({role+"_action":a.text, role+"_hot_hi_c":v["hot_hi"],role+"_ttp_hi_c":v["ttp_hi"],
                              role+"_independent":independent_status,role+"_analytical":int(a in analytic)})
            counts.append(entry)
    save(OUT,"exact_first_window",counts)
    save(OUT,"exact_first_window_candidates",evidence,True)


if __name__=="__main__":
    registered = json.loads(STANDARD.read_text(encoding="utf8"))
    catalog = json.loads((OUT/"catalog.json").read_text(encoding="utf8"))
    hard_witnesses(registered,catalog)
    one_window_boundary(registered,catalog)
    if (OUT/"mechanism_results.csv").exists():
        rows = mechanism_pairs(registered,catalog)
        if rows:
            save(OUT,"mechanism_paired_suffix",rows)
