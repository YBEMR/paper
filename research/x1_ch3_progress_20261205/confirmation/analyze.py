"""Evidence joins, independent-rank comparison and locked combination design."""
import csv
import json
from collections import defaultdict
from functools import lru_cache
from statistics import mean

from study_params import HERE,PROJECT,OUT,SCHEDULE,RANK_CASES,DEFAULT,OPTIONS,OLD,study,receipt,read,spec,batch

STRESS=("D1_25","D2_25","same_flow_19","same_flow_22","PMMI","VN10","hot_8","four_mix_8","ratio6_new","PHHI@49.6",
        "PHLI@48.32","PHHW@73","alternate_8@52.9")
HOLDOUT=("two_shift7","four_shift7","mix6_new","two_5_reverse","four_5_reverse")
THRESHOLDS={"mean_pct":.05,"max_pct":.25}


def write(name,rows):
    if not rows: return
    with (HERE/name).open("w",encoding="utf8",newline="") as f:
        writer=csv.DictWriter(f,fieldnames=list(dict.fromkeys(k for r in rows for k in r)),lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


@lru_cache(None)
def bundles(folder):
    root=PROJECT/folder/"evidence"
    index=json.loads((root/"index.json").read_bytes())
    result={}
    for f in sorted(set(index.values())):
        result.update(read(root/f))
    assert result.keys()==index.keys()
    return result


@lru_cache(None)
def references():
    refs={}
    for r in study.table("compact/regression.csv")+study.table("compact/holdout.csv"):
        if r["panel"]=="controlled": continue
        d=bundles("compact")[r["source"]]
        assert d["status"]==r["status"] and (d["winner"] or "")==r["winner"]
        assert d["jobs_hash"]==r["jobs_hash"] and d["case"]==study.condition(r["tag"])
        refs[r["tag"]]=(r,d)
    return refs


def legacy(arm,tag):
    source=OLD[arm,tag]
    return bundles("design_basis")[source], "design_basis/evidence/index.json#"+source


def use(arm,tag):
    local=receipt(arm,tag)
    if local.exists():return read(local),"raw/"+local.name
    return legacy(arm,tag)


def paired(arm,tag,scope,datum=None):
    b,d=references()[tag]
    r,src=use(arm,tag) if datum is None else datum
    assert r["jobs_hash"]==d["jobs_hash"] and r["case"]==d["case"],(arm,tag)
    assert bool(r["J"])==(r["status"]=="safe")
    assert not r["J"] or r["upper_C"]<=r["case"]["limit_C"]+1e-7
    delta=100*(r["J"]/d["J"]-1) if r["J"] and d["J"] else None
    return dict(scope=scope,arm=arm,tag=tag,classes=len(r["case"]["counts"][0]),status=r["status"],
        baseline_status=d["status"],J=r["J"],baseline_J=d["J"],increase_pct=delta,winner=r["winner"],
        baseline_winner=d["winner"],upper_C=r.get("upper_C"),peak_C=r.get("peak_C"),attempts=r.get("attempts",r.get("checks")),
        baseline_attempts=d.get("attempts"),seeds=r["seeds"],baseline_seeds=d.get("seeds"),maps=r.get("maps",r.get("distinct_maps")),
        baseline_maps=d.get("maps"),certificates=r.get("certificates"),source=src,reference="compact/evidence/index.json#"+b["source"],
        jobs_hash=d["jobs_hash"])


def grade(rows):
    values=[r["increase_pct"] for r in rows if r["increase_pct"] is not None]
    means={str(n):mean(v) for n in (2,4) if (v:=[r["increase_pct"] for r in rows if r["classes"]==n and r["increase_pct"] is not None])}
    lost=sum(r["baseline_status"]=="safe" and r["status"]!="safe" for r in rows)
    worst=max(values,default=0.)
    return dict(n=len(rows),safe=sum(r["status"]=="safe" for r in rows),paired=len(values),
           mean_pct=mean(values) if values else None,worst_pct=worst,lost=lost,mean_by_classes=means,
           pass_gate=lost==0 and worst<=THRESHOLDS["max_pct"] and all(v<=THRESHOLDS["mean_pct"] for v in means.values()))


def rank_table():
    result=[]
    for tag in RANK_CASES:
        base,_=use("Default",tag)
        r,d=references()[tag]
        assert base["winner"]==d["winner"],tag
        bases=base["ranking"]
        positions={b["id"]:i for i,b in enumerate(bases)}
        for arm in ("SlackQuarter","SlackHalf","SlackFull"):
            v,origin=use(arm,tag)
            assert set(v["seed_ids"])==set(base["seed_ids"]) and base["status"]==r["status"]
            new=v["ranking"]
            assert set(positions)=={a["id"] for a in new}
            n=len(new)
            new_ranks=[positions[x["id"]] for x in new]
            rho=1-6*sum((i-j)**2 for i,j in enumerate(new_ranks))/(n*(n*n-1)) if n>1 else None
            a=[x["id"] for x in bases[:min(n,5)]]; b=[x["id"] for x in new[:min(n,5)]]
            mp={x["id"]:x["mapping"] for x in bases}
            if n:
                overlap=len(set(mp[i] for i in base["picks"])&set(mp[i] for i in v["picks"]))
            else:
                overlap=None
            result.append(dict(tag=tag,arm=arm,safe_seeds=n,rho=rho,top5_overlap=len(set(a)&set(b)) if n else None,
                nominal_nominations=len(base["picks"]),map_overlap=overlap,identical_nominees=set(v["picks"])==set(base["picks"]),
                archive_reused=v.get("reused")=="nomination_set",**{k:v[k] for k in ("J","status","winner")},
                baseline_J=base["J"],increase_pct=100*(v["J"]/base["J"]-1) if v["J"] and base["J"] else None,source=origin))
    write("ranking.csv",result)


def pick():
    screen=[paired(a,t,"screen") for a,tags in SCHEDULE.items() if a!="Default" for t in tags]
    write("screen.csv",screen);rank_table()
    grades={a:grade([r for r in screen if r["arm"]==a]) for a in SCHEDULE if a!="Default"}
    passed=lambda a:grades[a]["pass_gate"]
    additions={}
    if passed("Quota11"): additions.update(OPTIONS["Quota11"])
    for key,alts in (("capacity",("Drop9500","Drop8500","Drop10000")),("pool",("Pool64",)),
                     ("seeds",("Seed12",)),("checks",("Check384","Check768")),
                     ("slack",("SlackHalf","SlackQuarter","SlackFull"))):
        for arm in alts:
            if passed(arm):
                # A fixed fraction is eligible for combination only if it
                # preserves the pairwise energy envelope in the matched samples.
                additions[key]=OPTIONS[arm][key]
                break
    combos={}
    if additions: combos["Simplified"]=additions
    budget={k:v for k,v in additions.items() if k in ("pool","seeds","checks")}
    if budget and budget!=additions:combos["SearchBudget"]=budget
    for k,arm in [("quota","Quota11Candidate"),("slack","FixedSlackCandidate"),("capacity","FourCutsCandidate"),("pool","HalfPoolCandidate"),("seeds","TwelveSeedsCandidate"),("checks","FewerChecksCandidate")]:
        v={k:additions[k]} if k in additions else {}
        if v and v not in combos.values():combos[arm]=v
    target=HERE/"combinations.json"
    if target.exists(): assert json.loads(target.read_bytes())==json.loads(json.dumps(combos))
    target.write_bytes((json.dumps(combos,indent=2)+"\n").encode())
    (HERE/"screen_decisions.json").write_bytes((json.dumps(dict(thresholds=THRESHOLDS,arms=grades),indent=2)+"\n").encode())
    return combos


def exact_invariance(arm,tag):
    b,d=references()[tag]
    c=spec(arm);attempts=d.get("attempts")
    if d["status"]=="invalid_history" or (d["status"]=="proven_infeasible" and not d.get("certificates")):
        return d,"compact/evidence/index.json#"+b["source"]+";entry_or_capacity"
    if tuple(c["capacity"])!=tuple(DEFAULT["capacity"]):return None
    if c["quota"]!=DEFAULT["quota"] and len(d["case"]["counts"][0])==2:return None
    if c["slack"] is not None:
        nominal=receipt("Default",tag)
        opt={.25:"SlackQuarter",.5:"SlackHalf",1.:"SlackFull"}[c["slack"]]
        if receipt(opt,tag).exists() and all(c[k]==DEFAULT[k] for k in ("pool","seeds","checks")):
            return use(opt,tag)
        if any(d["certs"][e["id"]]["safe"] for e in d["events"] if e["stage"]=="construct"):
            return None
    if attempts is None:return None
    if c["checks"]<DEFAULT["checks"] and attempts>=c["checks"]:return None
    if c["pool"]<DEFAULT["pool"] and attempts>=c["pool"] and d.get("route")!="direct":return None
    if c["seeds"]<DEFAULT["seeds"]:
        # Total inspected paths at most the requested capacity implies that
        # neither the selection prefix nor the certificate budget changes.
        if attempts>=c["seeds"]:return None
    return d,"compact/evidence/index.json#"+b["source"]+";budget_inactive"


def comparable(arm,tag):
    conf=spec(arm)
    for prior in OPTIONS:
        other=spec(prior)
        if dict(conf,capacity=tuple(conf["capacity"]))!=dict(other,capacity=tuple(other["capacity"])):
            continue
        if receipt(prior,tag).exists() or (prior,tag) in OLD:
            return use(prior,tag)
    return exact_invariance(arm,tag)


def compare(arms,tags,scope):
    batch({arm:[t for t in tags if not comparable(arm,t)] for arm in arms},reuse=False)
    return [paired(arm,t,scope,comparable(arm,t)) for arm in arms for t in tags]


if __name__=="__main__":
    import sys
    c=pick()
    if sys.argv[1:]==["select"]:
        print(c)
    else:
        checks=compare(c,STRESS+HOLDOUT,"combination")
        write("combinations.csv",checks)
        shortlist=[a for a in c if all(grade([r for r in checks if r["arm"]==a and r["tag"] in tags])["pass_gate"]
                                      for tags in (STRESS,HOLDOUT))]
        focus=tuple(references())
        decisions=[]
        tested=[]
        # Consolidate an eligible combination before testing individual fallbacks.
        for a in shortlist:
            rr=compare([a],focus,"formal_and_thermal")
            tested.extend(rr)
            panels={p:[r for r in rr if references()[r["tag"]][0]["panel"]==p] for p in
                    ("formal","thermal","mixed_thermal","prior_holdout","new_holdout")}
            outcome={p:grade(v) for p,v in panels.items()}
            decisions.append(dict(arm=a,panels=outcome))
            write("regression.csv",tested)
            (HERE/"matrix_decisions.json").write_bytes((json.dumps(decisions,indent=2)+"\n").encode())
            if all(v["pass_gate"] for v in outcome.values()):
                break
        print(decisions,flush=True)
