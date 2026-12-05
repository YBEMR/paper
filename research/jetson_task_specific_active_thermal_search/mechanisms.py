"""Paired finite-domain checks for frequency order, mapping and optimization gap."""

import argparse
from collections import Counter, defaultdict
from dataclasses import replace
import gzip
from hashlib import sha256
from itertools import product
import json
from pathlib import Path

import plant as P
from search import compact, frontier, instance, seeds, from_recipe
from tx2 import HERE, write_csv, write_json


def identity(recipe):
    return tuple((tuple(s["dla"]),tuple(s["high"])) for s in recipe)


def order_groups(pool):
    rows=[]
    for cid,records in pool.items():
        groups=defaultdict(list)
        for r in records:
            groups[identity(r["plan"])].append(r)
        for id_,group in groups.items():
            valid=[r for r in group if "digest" in r]
            distinct={r["digest"]:r for r in valid}
            if len(distinct)<2:
                continue
            rows.append({"case":cid,"allocation":json.dumps(id_,separators=(",",":")),
                         "event_distinct_plans":len(distinct),
                         "safe":sum(r["status"]=="safe" for r in distinct.values()),
                         "hot":sum(r["status"]=="hot" for r in distinct.values()),
                         "safe_hot_flip":int({r["status"] for r in distinct.values()}>={"safe","hot"}),
                         "energy_spread_J":max(r["full_J"] for r in distinct.values())-
                                           min(r["full_J"] for r in distinct.values()),
                         "thermal_margin_spread_C":max(r["margin_C"] for r in distinct.values())-
                                                   min(r["margin_C"] for r in distinct.values())})
    write_csv("same_counts_frequency_order.csv",rows)


def little_domain(p,phy,case,job):
    initial=seeds(p,phy,case)
    if not initial:
        return None
    baseline=initial[0]
    target=int(P.np.argmax(p.duration[:,0]))
    recipe=[]
    for j,n in enumerate((case["counts_per_task"][0],case["counts_per_task"][-1])):
        s=baseline[j]
        cap=n-s.dla[target]
        high=sorted({max(0,min(cap,s.high[target]+d)) for d in (-1,0,1)})
        menu={(s.high[target],s.pattern):s}
        for value,pattern in product(high,(0,1,2)):
            h=list(s.high)
            h[target]=value
            menu[value,pattern]=replace(s,high=tuple(h),pattern=pattern)
        recipe.append(list(menu.values()))

    def replay(index):
        plan=tuple(recipe[j][key] for j,key in enumerate(index))
        return P.evaluate(p,phy,plan,case,job)

    exact=[replay(idx) for idx in product(*(range(len(r)) for r in recipe))]
    w=frontier(exact)
    diagnostic=[]
    for method in ("reference","energy","thermal"):
        seen={(0,0):replay((0,0))}
        expanded=set()
        components=P.linear_components(p,phy.net)
        cross=list(product(range(len(recipe[0])),range(len(recipe[1]))))
        while len(seen)<min(12,len(cross)):
            active=[i for i in seen if i not in expanded]
            def parent_score(i):
                r=seen[i]
                return r.get("reference_J" if method=="reference" else "full_J",float("inf"))
            if not active:
                break
            parent=min(active,key=parent_score)
            expanded.add(parent)
            adjacent=[c for c in cross if c not in seen and sum(a!=b for a,b in zip(c,parent))==1]
            if method=="thermal":
                def hotness(i):
                    return P.average_prediction(p,phy,tuple(recipe[j][x] for j,x in enumerate(i)),case,components)
                adjacent.sort(key=hotness)
            for idx in adjacent[:min(3,12-len(seen))]:
                seen[idx]=replay(idx)
        b=frontier(list(seen.values()))["safe"]
        diagnostic.append({"method":method,"evaluated":len(seen),"safe":sum(r["status"]=="safe" for r in seen.values()),
                           "best":compact(b),"gap_J":b["full_J"]-w["safe"]["full_J"] if b and w["safe"] else None})
    return {"case":case["id"],"task_with_adjustable_frequency":p.tasks[target],"domain_size":len(exact),
            "counts":dict(Counter(r["status"] for r in exact)),
            "certified_safe_optimum":compact(w["safe"]),"unconstrained_full_optimum":compact(w["full"]),
            "finite_budget_diagnostic":diagnostic,"records":exact}


def carryover(sources,cases,formal):
    rows=[]
    for case in cases:
        if case["stream"]=="steady" or case["id"] not in formal:
            continue
        p,phy,job=instance(sources,case)
        boundary=round(case["horizon_s"]/2/p.tick)
        candidates={}
        for trial in formal[case["id"]].values():
            for r in trial["records"]:
                if r.get("digest") and max(P.np.asarray(r["stage_upper_C"][0])[P.NODES])<=80:
                    candidates.setdefault(r["digest"],r)
        by_suffix=defaultdict(list)
        for r in candidates.values():
            plan=from_recipe(r["plan"])
            event=P.reconstruct(p,plan,case,job)[0][0]
            at=int(P.np.searchsorted(event[0],boundary))
            suffix=(event[0][at:]-boundary,event[1][at:],event[2][at:])
            # A common suffix uses the identical event times and thermal groups.
            # Round only the grouping key for sub-nanowatt accumulation noise.
            key=sha256(suffix[0].astype("<i8").tobytes()+P.np.round(suffix[1],9).astype("<f8").tobytes()+
                       suffix[2].astype("<i8").tobytes()).hexdigest()
            by_suffix[key].append((r,suffix))
        for key,group in by_suffix.items():
            states={tuple(r["checkpoint_C"][0]) for r,_ in group}
            if len(states)<2:
                continue
            reference=group[0][1]
            for _,suffix in group:
                assert P.np.array_equal(suffix[0],reference[0]) and P.np.array_equal(suffix[2],reference[2])
                assert P.np.max(P.np.abs(suffix[1]-reference[1]))<1e-8
            replays=[phy.walk(reference,P.np.asarray(state)-p.ambient) for state in states]
            margin=[float(P.np.min(P.R.LIMIT-tr[2])) for tr in replays]
            checks=[P.R.classify(tr[1],tr[2]) for tr in replays]
            rows.append({"case":case["id"],"suffix_ledger_key":key,"distinct_safe_prefix_states":len(states),
                         "suffix_safe":checks.count("safe"),"suffix_hot":checks.count("hot"),
                         "suffix_unresolved":checks.count("unresolved"),
                         "suffix_energy_spread_J":max(r[3] for r in replays)-min(r[3] for r in replays),
                         "min_suffix_margin_C":min(margin),"max_suffix_margin_C":max(margin)})
    if rows:
        write_csv("prefix_suffix_replays.csv",rows)


def run(sources):
    P.bind_runtime(sources)
    cases=P.load(HERE/"cases.json")
    with gzip.open(HERE/"common_pool.json.gz","rt",encoding="utf-8") as f:
        recorded=json.load(f)
    order_groups(recorded)
    mapping=[]
    a,b=(P.profile(label) for label in ("E0-matched","E1"))
    for i,k in enumerate(b.tasks):
        permitted=a.legal_routes[i]
        ids=P.np.flatnonzero(permitted)
        mapping.append({"task":k,"permitted_low_high_dla":permitted.tolist(),
                        "uniform_mJ":(1000*a.costs[i]).tolist(),"task_specific_mJ":(1000*b.costs[i]).tolist(),
                        "uniform_min_path_index":int(ids[P.np.argmin(a.costs[i,ids])]),
                        "specific_min_path_index":int(ids[P.np.argmin(b.costs[i,ids])])})
    comparison={}
    for label in ("E0-matched","E1","E2"):
        cid=next(c["id"] for c in cases if c["profile"]==label and c["id"].endswith("gpu_hot_B-critical-steady"))
        comparison[label]=[c for c in cases if c["id"]==cid][0]
    assert len({c["release_kind_sha256"] for c in comparison.values()})==1
    by={k:{json.dumps(r["plan"],sort_keys=True):r for r in recorded[c["id"]]} for k,c in comparison.items()}
    common=set(by["E0-matched"]) & set(by["E1"]) & set(by["E2"])
    write_json("mapping_and_temperature.json",{"individual_active_path_diagnostics":mapping,
               "same_demand_release_sha":comparison["E1"]["release_kind_sha256"],
               "common_recipes":len(common),
               "status_transitions":{f"{a}_to_{b}":dict(Counter(
                   f'{by[a][c]["status"]} to {by[b][c]["status"]}' for c in common))
                   for a,b in (("E0-matched","E1"),("E1","E2"))}})
    out=[]
    for case in cases:
        if case["id"].endswith("gpu_hot_B-critical-steady"):
            p,phy,job=instance(sources,case)
            answer=little_domain(p,phy,case,job)
            if answer:
                out.append(answer)
    payload=json.dumps(out,allow_nan=False,separators=(",",":")).encode()
    (HERE/"finite_frequency_domains.json.gz").write_bytes(gzip.compress(payload,mtime=0))
    with gzip.open(HERE/"formal_traces.json.gz","rt",encoding="utf-8") as f:
        carryover(sources,cases,json.load(f))
    for r in out:
        print(r["case"],r["domain_size"],r["counts"],[x["gap_J"] for x in r["finite_budget_diagnostic"]],flush=True)


if __name__=="__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("sources",type=Path)
    run(cli.parse_args().sources.resolve())

