"""Check the complete cross matrix and write compact research artifacts."""

from collections import Counter, defaultdict
from itertools import product
import json

from cross_validation import CASES, FAMILIES, MODELS, OUT, PAIRS, csv_rows, read, save, write


def group(rows, keys):
    result=defaultdict(list)
    for row in rows:
        result[tuple(row[k] for k in keys)].append(row)
    return result


def cap_csv():
    caps=[]
    checks={}
    for pair,family,key in product(PAIRS,FAMILIES,CASES):
        a=pair,family,*key
        c=read(OUT/"cases"/"_".join(a)/"capacity.json")
        prev=checks.setdefault(a[:3],c)
        assert prev==c
        if key[1]!="0.75":
            continue
        for ratio,n in c.items():
            x,y=map(int,ratio.split(":"))
            caps.append(dict(pair=pair,power_family=family,mode=key[0],ratio=ratio,scale=n,a=x*n,b=y*n))
    return caps


def inputs():
    results={}
    for filename in ("steady.csv","flows.csv","events.csv.gz","capacity_proofs.csv","traces.csv.gz"):
        out=[]
        for pair,family,key in product(PAIRS,FAMILIES,CASES):
            f=OUT/"cases"/"_".join((pair,family,*key))/filename
            if f.is_file():
                out.extend(csv_rows(f))
            else:
                assert filename=="traces.csv.gz" and family!="uniform",f
        results[filename]=out
    histories=[]
    for pair,family,key in product(PAIRS,FAMILIES,CASES):
        histories.extend(read(OUT/"cases"/"_".join((pair,family,*key))/"histories.json"))
    return results,histories


def prefix_reports():
    gates=[]
    files=("prefix_trials.csv.gz","prefix_witnesses.csv","prefix_traces.csv.gz")
    lists={name:[] for name in files}
    for pair in PAIRS:
        scope=OUT/"prefix_cases"/pair
        dirs=[scope] if (scope/"prefix_gate.json").is_file() else [scope/("_".join(k)) for k in CASES]
        records=[read(x/"prefix_gate.json") for x in dirs]
        gates.append(dict(attempts=sum(r["attempts"] for r in records),witnesses=sum(r["witnesses"] for r in records),
                          robust=sum(r["robust"] for r in records),adapter_gate=sum(r["adapter_gate"] for r in records),
                          gate_witnesses=[w for r in records for w in r["gate_witnesses"]]))
        for folder in dirs:
            for name in files:
                f=folder/name
                if f.exists():
                    lists[name].extend(csv_rows(f))
    assert len(lists["prefix_trials.csv.gz"])==sum(x["attempts"] for x in gates)
    assert len(lists["prefix_witnesses.csv"])==sum(x["witnesses"] for x in gates)
    for name,rows in lists.items():
        save(OUT/name,rows)
    out=dict(attempts=sum(x["attempts"] for x in gates), witnesses=sum(x["witnesses"] for x in gates),
             robust=sum(x["robust"] for x in gates), adapter_gate=sum(x["adapter_gate"] for x in gates),
             gate_witnesses=[w for x in gates for w in x["gate_witnesses"]],
             attempt_dispositions=dict(Counter(r["kind"] for r in lists["prefix_trials.csv.gz"])),
             pairs=dict(zip(PAIRS,gates)))
    write(OUT/"prefix_gate.json",out)
    return out


def run():
    packets,histories=inputs()
    steady, flows, events = (packets[k] for k in ("steady.csv","flows.csv","events.csv.gz"))
    proofs = packets["capacity_proofs.csv"]
    gate = prefix_reports()
    assert len(proofs)==16*17 and len(histories)==16*3*3
    assert all(set(r["heat_model"] for r in selected)==set(MODELS) for selected in
               group(flows,("pair","power_family","mode","rpa","flow","entry")).values())
    assert len(steady)==sum(len({(r["a"],r["b"]) for r in s})*len(MODELS)
                            for s in group(steady,("pair","power_family","mode","rpa")).values())
    meter=0.
    pairs=[]
    roles=("pair","power_family","mode","rpa","flow","entry","recipe")
    for when, selected in group(events,roles).items():
        by_model={r["heat_model"]:r for r in selected}
        assert len(selected)==len(by_model)
        if len(by_model)<2:
            continue
        for quantity in ("energy_j","power_w","minimum_inclusive_slack_s"):
            values=[float(r[quantity]) for r in selected if r[quantity]]
            if values:
                error=max(values)-min(values)
                meter=max(error,meter)
        if "frozen" in by_model:
            reference=by_model["frozen"]
            for name in MODELS[1:]:
                r=by_model.get(name)
                if not r or r["status"]==reference["status"] or "deadline" in (r["status"],reference["status"]):
                    continue
                cols=("status","hot_lo","hot_hi","ttp_lo","ttp_hi","energy_j","power_w","minimum_inclusive_slack_s")
                pairs.append(dict(zip(roles,when))|dict(heat_model=name,
                    **{f"frozen_{k}":reference[k] for k in cols},**{f"candidate_{k}":r[k] for k in cols}))
    assert meter < 1e-7
    independent=[r for r in events if r.get("independent")]
    assert all({r["status"],r["independent"]}!={"safe","hot"} for r in independent)
    for k,v in packets.items():
        if k=="traces.csv.gz":
            for pair in PAIRS:
                save(OUT/f"traces_{pair}.csv.gz",[r for r in v if r["pair"]==pair])
        else:
            out="flows.csv.gz" if k=="flows.csv" else k
            save(OUT/out,v)
    save(OUT/"capacity.csv",cap_csv())
    save(OUT/"thermal_status_changes.csv",pairs)
    write(OUT/"histories.json",histories)
    categories=[]
    for key, selected in sorted(group(steady,("pair","power_family","heat_model")).items()):
        s=Counter(r["category"] for r in selected)
        categories.append(dict(pair=key[0],power_family=key[1],heat_model=key[2],n=len(selected),
                               **{c:s[c] for c in ("A","B","C","D")}))
    save(OUT/"steady_summary.csv",categories)
    counts=[]
    for key, selected in sorted(group(flows,("pair","power_family","heat_model")).items()):
        minimum=Counter(r.get("minimum_energy_status") or r["disposition"] for r in selected)
        safe=sum(int(r.get("safe_count") or "0")>0 for r in selected)
        alt=sum(r.get("minimum_energy_status")=="hot" and int(r.get("safe_count") or "0")>0 for r in selected)
        counts.append(dict(pair=key[0],power_family=key[1],heat_model=key[2],n=len(selected),
                           minimum_energy_safe=minimum["safe"], minimum_energy_hot=minimum["hot"],
                           nonthermal_proved=minimum["nonthermal_proved"], no_legal_history=minimum["no_legal_history"],
                           none_from_menu=minimum["no_constant_menu"]+minimum["evaluated"], any_safe=safe,hot_with_safe_alternative=alt))
    save(OUT/"flow_summary.csv",counts)
    validation=dict(axis_cases=16,steady_cases=len(steady),prior_steady_matches=sum(bool(r["prior_source"]) for r in steady),
        history_cases=len(histories),history_legal=sum(x["legal"] for x in histories),
        scenario_instances=len(proofs),proved_nonthermal_flows=sum(r["proved_nonthermal_infeasible"]=="True" for r in proofs),
        continuous_conditions=len(flows),event_records=len(events),status=dict(Counter(r["status"] for r in events)),
        independent_certificates=len(independent),independent_unresolved=sum(r["independent"]=="unresolved" for r in independent),
        reused_event_receipts=sum(bool(r["reused_certificate"]) for r in events),
        max_same_electric_pair_error=meter,same_electric_thermal_status_changes=len(pairs), adapter_gate=gate["adapter_gate"])
    write(OUT/"validation.json",validation)
    print(json.dumps(validation,indent=2))


if __name__=="__main__":
    run()
