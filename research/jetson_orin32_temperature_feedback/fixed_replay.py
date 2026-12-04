"""Replay identical archived electrical schedules under the four feedback slopes."""

from collections import Counter, defaultdict
from itertools import combinations, product
import json

import numpy as np

from common import (CASES, CROSS, OUT, REG, Replay, csv_rows, decode, model_data, phase_book,
                    read, recipe_text, save, write)
from thermal_feedback import Feedback
from evidence import snapshot
from thermal import verify_schedule

ALPHAS=REG["alphas_w_per_k"]
SCOPE=REG["thermal"]
LABELS=set(REG["flows"])


def history_input(p,row):
    action=decode(row["action"])[0]
    rates=tuple(row["rates"])
    length=int(row["duration_s"])
    assert length%2==0 and length>=4
    r=Replay(p,((*rates,12),))
    s=r.make((action,)*12)
    slack=verify_schedule(s)
    intro=r.slice(s,0,4)
    cycle=r.slice(s,4,6)
    other=r.slice(s,6,8)
    for i,(a,b) in enumerate(zip(cycle,other)):
        assert np.allclose(a+(2 if i<2 else 0),b,atol=4e-10,rtol=0)
    assert snapshot(s,4)==[tuple(x) for x in row["pending"]]
    return dict(action=action,rates=rates,length=length,slack=slack,intro=intro,cycle=cycle,pending=snapshot(s,4))


def certify_history(solver,h):
    machine=solver
    y,intro=machine.certify(h["intro"])
    cycles=(h["length"]-4)//2
    b=machine.evaluate(h["cycle"],np.zeros(6))[0]
    state=b/(-np.expm1(2*machine.rate))
    _,p=machine.certify(h["cycle"],state)
    ceiling={}
    for key in ("peak_hot_hi_c","peak_ttp_hi_c","peak_power_hi_w"):
        ceiling[key]=intro[key]
    safe=intro["status"]=="safe"
    classified=intro["status"]
    current=y
    audit="finite"
    for k in range(cycles):
        if not safe:
            break
        if p["status"]=="safe" and np.all(machine.temps(current)<=machine.temps(state)+1e-10):
            audit="order_plus_period"
            for key in ceiling:
                ceiling[key]=max(ceiling[key],p[key]+1e-9)
            break
        current,r=machine.certify(h["cycle"],current)
        for key in ceiling:
            ceiling[key]=max(ceiling[key],r[key])
        safe=r["status"]=="safe"
        classified=r["status"]
    final=state+np.exp((h["length"]-4)*machine.rate)*(y-state)
    result=dict(history_safe=safe,history_status=classified,proof=audit,period_status=p["status"],
                initial_temperature_c=machine.temps(final).tolist(),history_duration_s=h["length"],
                min_deadline_slack_s=h["slack"],**ceiling)
    if safe:
        result["history"]=dict(action=h["action"],rates=h["rates"],pending=h["pending"],
                              temperature=result["initial_temperature_c"])
        return result
    return result


def choose_recipes(rows):
    # Every selected plan was already nonthermally qualified over the same stream.
    chosen={}
    for name in SCOPE:
        obs=[r for r in rows if r["heat_model"]==name and r["status"] in {"hot","safe"}]
        if not obs:
            continue
        energy=lambda r:float(r["energy_j"])
        low=min(obs,key=energy)
        chosen.setdefault(low["recipe"],set()).add(name+"/minimum_energy")
        safe=list(filter(lambda r:r["status"]=="safe",obs))
        if safe:
            chosen.setdefault(min(safe,key=energy)["recipe"],set()).add(name+"/minimum_safe_energy")
        for r in obs:
            if "/capacity_balance" in r["roles"]:
                chosen.setdefault(r["recipe"],set()).add(name+"/capacity_balance")
    return chosen


def known_entries(label):
    yield "idle"
    yield "frozen_high_pressure"
    if label.startswith("norm"):
        yield "scaled65"
    # Even when a formerly legal high history crosses a cap, complete matched low-entry comparison.
    yield "common_low_pressure"


def for_axis(pair,mode,rpa,old_event,old_hist):
    axes=(pair,"uniform",mode,rpa)
    _,_,models=model_data(*axes)
    histories=[]
    inspection={}
    results=[]
    omissions=[]
    independent=[]
    book=phase_book(pair,mode)
    for name in SCOPE:
        for label in ("frozen_high_pressure","common_low_pressure","scaled65"):
            row=next(x for x in old_hist if x["entry"]==label and x["heat_model"]==name)
            source=history_input(models[name],row) if row["legal"] else None
            for k in ALPHAS:
                law=Feedback(models[name],k)
                rec=certify_history(law,source) if source else dict(history_safe=False,history_status="archived_"+row["period_status"])
                if k==0 and row["legal"]:
                    assert rec["history_safe"]
                    assert np.max(np.abs(np.array(rec["initial_temperature_c"])-row["temperature"]))<2e-8
                inspection[name,label,k]=rec
                histories.append(dict(pair=pair,mode=mode,rpa=rpa,thermal=name,entry=label,feedback=k,
                                      rates=row["rates"],action=row["action"]) | {a:b for a,b in rec.items() if a!="history"})
    for label in REG["flows"]:
        phases=book[label]
        for entry in known_entries(label):
            archived=old_event[label,entry]
            if not archived and entry=="common_low_pressure":
                archived=old_event[label,"idle"]
            chosen=choose_recipes(archived)
            if not chosen and entry in ("frozen_high_pressure","scaled65"):
                chosen=choose_recipes(old_event[label,"idle"])
            signatures={}
            for name in SCOPE:
                p=models[name]
                for k in ALPHAS:
                    meta=dict(pair=pair,mode=mode,rpa=rpa,thermal=name,flow=label,entry=entry,feedback=k)
                    old=None if entry=="idle" else inspection[name,entry,k]
                    if old is not None and not old["history_safe"]:
                        omissions.append(meta | dict(status=old["history_status"],menu_size=len(chosen)))
                        continue
                    if not chosen:
                        omissions.append(meta | dict(status="empty_archived_menu",menu_size=0))
                        continue
                    h=None if old is None else old["history"]
                    replay=Replay(p,phases,h)
                    law=Feedback(p,k)
                    for j,(stamp,roles) in enumerate(chosen.items()):
                        s=replay.make(decode(stamp))
                        lo=float(verify_schedule(s,deadline_relevant=False))
                        rec=meta | dict(recipe=stamp,roles="|".join(sorted(roles)),slack_s=lo)
                        if lo<-1e-9:
                            results.append(rec | dict(status="deadline"))
                            continue
                        led = replay.slice(s,0,replay.horizon+replay.tail)
                        if (j,entry) in signatures:
                            old_led=signatures[j,entry]
                            assert all(np.array_equal(x,y) for x,y in zip(led,old_led))
                        else:
                            signatures[j,entry]=led
                        y=law.idle if h is None else law.modes(np.array(h["temperature"]))
                        z,r=law.certify(led,y)
                        nominal_e=float((led[1]-led[0])@led[2].sum(1))
                        nominal_peak=float(led[2].sum(1).max())
                        if k==0:
                            assert abs(nominal_e-r["energy_j"])<1e-8 and abs(nominal_peak-r["peak_power_hi_w"])<1e-10
                            prior=next((x for x in old_event[label,entry] if x["recipe"]==stamp and x["heat_model"]==name),None)
                            if prior and prior["status"] in {"hot","safe"}:
                                assert r["status"]==prior["status"],(meta,stamp,r["status"],prior["status"])
                        results.append(rec | r | dict(energy_no_feedback_same_ledger_j=nominal_e,
                            peak_base_power_w=nominal_peak,feedback_energy_j=r["energy_j"]-nominal_e))
                        if label=="norm95" and entry=="scaled65" and j==0 and k in (0.,.020):
                            check=law.independent(led,y,mesh=r["mesh_s"])
                            if check["status"]=="unresolved":
                                check=law.independent(led,y,mesh=.0005)
                            err=abs(check["energy_j"]-r["energy_j"])
                            err_t=float(np.max(abs(law.temps(z)-law.temps(check.pop("final")))))
                            assert err<1e-6 and err_t<1e-7
                            assert check["status"]==r["status"]
                            independent.append(meta | dict(error_j=err,error_c=err_t,**check))
    return results,histories,omissions,independent


def compare(records):
    groups=defaultdict(dict)
    for r in records:
        group=tuple(r[k] for k in ("pair","mode","rpa","thermal","flow","entry"))
        if "energy_j" in r:
            groups[group].setdefault(r["feedback"],{})[r["recipe"]]=r
    rank=[]
    flips=[]
    for group,table in groups.items():
        if 0. not in table:
            continue
        meta=dict(zip(("pair","mode","rpa","thermal","flow","entry"),group))
        base=table[0.]
        for k,rows in table.items():
            if k==0:
                continue
            common=sorted(base.keys() & rows.keys())
            if not common:
                continue
            for key in common:
                a,b=base[key],rows[key]
                if a["status"]!=b["status"]:
                    flips.append(meta | dict(feedback=k,recipe=key,base_status=a["status"],feedback_status=b["status"],
                        base_hot=a["peak_hot_hi_c"],feedback_hot=b["peak_hot_hi_c"],base_power=a["peak_power_hi_w"],
                        feedback_power=b["peak_power_hi_w"],base_j=a["energy_j"],feedback_j=b["energy_j"]))
            order_changes=0
            biggest=0.
            witness={}
            for i,j in combinations(common,2):
                d0=base[i]["energy_j"]-base[j]["energy_j"]
                d1=rows[i]["energy_j"]-rows[j]["energy_j"]
                turning=d0*d1<0 and min(abs(d0),abs(d1))>1e-6
                if turning:
                    order_changes+=1
                    if abs(d1-d0)>biggest:
                        biggest=abs(d1-d0)
                        witness=dict(recipe_i=i,recipe_j=j,signed_difference_zero_j=d0,signed_difference_new_j=d1)
            low0=min(common,key=lambda x:base[x]["energy_j"])
            low1=min(common,key=lambda x:rows[x]["energy_j"])
            safe0=[x for x in common if base[x]["status"]=="safe"]
            safe1=[x for x in common if rows[x]["status"]=="safe"]
            first=min(safe0,key=lambda x:base[x]["energy_j"]) if safe0 else ""
            second=min(safe1,key=lambda x:rows[x]["energy_j"]) if safe1 else ""
            rank.append(meta | dict(feedback=k,n_common=len(common),n_inversions=order_changes,
                minimum_changed=low0!=low1,minimum_zero=low0,minimum_new=low1,
                best_safe_changed=first!=second,best_safe_zero=first,best_safe_new=second,
                maximum_signed_difference_shift_j=biggest) | witness)
    return rank,flips


def run():
    src=CROSS/"results"
    archived=csv_rows(src/"events.csv.gz")
    old_hist=read(src/"histories.json")
    results=[]
    histories=[]
    missing=[]
    independent=[]
    for target,key in product(REG["targets"],CASES):
        mode,rpa=key
        axis=(target,"uniform",mode,rpa)
        h=[x for x in old_hist if (x["pair"],x["power_family"],x["mode"],x["rpa"])==axis]
        by=defaultdict(list)
        for x in archived:
            if (x["pair"],x["power_family"],x["mode"],x["rpa"])==axis:
                by[x["flow"],x["entry"]].append(x)
        a,b,c,d=for_axis(target,*key,by,h)
        results+=a
        histories+=b
        missing+=c
        independent+=d
        print(target,*key,len(a),flush=True)
    ranking,flips=compare(results)
    save(OUT/"fixed_event_replay.csv.gz",results)
    save(OUT/"ranking_changes.csv.gz",ranking)
    save(OUT/"safety_changes.csv",flips)
    save(OUT/"independent_feedback_audit.csv",independent)
    save(OUT/"unavailable_cases.csv",missing)
    write(OUT/"feedback_histories.json",histories)
    stats=dict(event_candidates=len(results),statuses=dict(Counter(r["status"] for r in results)),
        matched_ranking_rows=len(ranking),minimum_changed=sum(r["minimum_changed"] for r in ranking),
        minimum_safe_changed=sum(r["best_safe_changed"] for r in ranking),inversions=sum(r["n_inversions"] for r in ranking),
        feedback_safety_flips=len(flips), feedback_history_cases=len(histories),
        history_statuses=dict(Counter(r["history_status"] for r in histories)),
        independent_checks=len(independent),unavailable_rows=len(missing))
    write(OUT/"fixed_validation.json",stats)
    print(json.dumps(stats,indent=2))


if __name__=="__main__":
    run()
