"""Two-window alternating quota/clock templates over a registered finite shortlist."""

import argparse
from itertools import product
from collections import Counter

from engine import CASES, OUT, PROTOCOL, dynamic, make_stream, metrics, recurrence, setup, save, csv_rows
from thermal import Thermal, certificate_period, independent
from sweep import action_row, highlights


def pool(case,profile,output):
    rows=csv_rows(output/f"constant_{case['case_id']}.csv.gz")
    hi=highlights(case)
    keep=[r for r in rows if r["profile"]==profile and r["inherited_envelope_ok"]=="1"
          and r["periodic"] in ("safe","hot","unresolved")]
    result=[]
    # Add role-specific candidates before filling with the registered prior anchors.
    for k in ("energy_j","hot_hi","ttp_hi"):
        if keep:
            result.append(action_row(min(keep,key=lambda r:(float(r[k]),float(r["energy_j"])))))
    good=[r for r in keep if r["periodic"]==r["startup_status"]=="safe"]
    if good:
        result.append(action_row(min(good,key=lambda r:float(r["energy_j"]))))
    result.extend(hi.values())
    return list(dict.fromkeys(result))[:PROTOCOL["two_windows"]["limit_actions"]]


def sequence(stream,pair):
    out=[(0.,{60:pair[int(stream.phase>0)]})]
    for j in range(int(stream.horizon/2)+1):
        at=stream.phase+2*j
        if at>=stream.horizon:
            break
        if at>0.:
            out.append((at,{60:pair[j%2]}))
    return out


def saved_action(text):
    from engine import Action
    freqs,quotas=text.split(":")
    g,d=freqs.split("/")
    a,b=quotas.split("/")
    return Action(float(g),float(d),int(a),int(b))


def scan(output):
    detail=[]
    summary=[]
    checks=[]
    for case,profile in product(CASES,"BC"):
        cid=case["case_id"]
        el,net,bypass=setup(case)
        stream=make_stream(profile,((60,20),))
        th=Thermal(net,el,bypass)
        candidates=pool(case,profile,output)
        start=8+stream.phase
        local=[]
        hit={}
        for a,b,offset in product(candidates,candidates,PROTOCOL["two_windows"]["offsets"]):
            commands=sequence(stream,(a,b))
            s=dynamic(stream,el,commands,offset)
            m=metrics(s)
            row=dict(case=cid,profile=profile,action0=a.text,action1=b.text,offset=offset,**m)
            if m["deadline_misses"]:
                row["periodic"]="deadline"
            elif not recurrence(s,start,4):
                row["periodic"]="unproved_recurrence"
            else:
                cert=certificate_period(s,th,start,4)
                if cert is not None:
                    row.update(periodic=cert["status"],**cert)
                else:
                    row["periodic"]="unproved_recurrence"
            local.append(row)
        detail.extend(local)
        count=Counter(r["periodic"] for r in local)
        valid=[r for r in local if r["periodic"] in ("safe","hot","unresolved")]
        safe=[r for r in valid if r["periodic"]==r["startup_status"]=="safe"]
        alternated=[r for r in safe if r["action0"]!=r["action1"]]
        entry=dict(case=cid,profile=profile,unique_actions=len(candidates),tested=len(local),deadline=count["deadline"],
                   unproved=count["unproved_recurrence"],peak_budget=count["power"],hot=count["hot"],
                   safe_period=count["safe"],safe_start_and_period=len(safe),safe_distinct_alternation=len(alternated))
        for name,query,key in (("minimum_energy",valid,"energy_j"),("safe_min",safe,"energy_j"),
                               ("safe_distinct",alternated,"energy_j"),("lowest_hot",valid,"hot_hi")):
            if query:
                row=min(query,key=lambda r:(r[key],r["energy_j"]))
                for field in ("action0","action1","offset","energy_j","hot_hi","ttp_hi","periodic","startup_status"):
                    entry[name+"_"+field]=row[field]
                identity=(row["action0"],row["action1"],row["offset"])
                if identity not in hit:
                    hit[identity]=name
                    s=dynamic(stream,el,sequence(stream,tuple(saved_action(x) for x in identity[:2])),identity[2])
                    audited=independent(s,th,start,start+4,True)
                    assert {row["periodic"],audited["status"]}!={"safe","hot"}
                    checks.append(dict(case=cid,profile=profile,label=name,primary=row["periodic"],**audited))
        summary.append(entry)
        print(cid,profile,len(local),dict(count),len(alternated),flush=True)
    save(output,"template_detail",detail,True)
    save(output,"template_counts",summary)
    if checks:
        save(output,"template_independent",checks)


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--output",type=lambda name:OUT.parent/name,default=OUT)
    scan(p.parse_args().output)
