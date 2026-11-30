"""Summarize GPU/NPU assignment from real representative safe certificates."""
from collections import Counter, defaultdict
from hashlib import sha256
import json
from statistics import mean, median

from analyze import ARMS, OUT, data, table
from registered import REG, REGISTRATION, LEVELS, parse_requests, read_csv
from restore import read_archive

DEVICES={2:"GPU",3:"NPU"}
CATEGORIES=("A","B")
DURATIONS={(r["stage"],r["domain"].upper(),int(r["opp_index"])):int(r["duration_ticks"])
           for r in read_csv(REG.parent/"config/diagnostic_profiles.csv")
           if r["domain"] in ("gpu","npu") and r["stage"].endswith(".main")}


def allocation(obj, row, archive, representative, successes):
    key, digest = row["plan"],row["certificate_sha256"]
    raw_plan=archive[f"plans/{key}.json"]
    raw_cert=archive[f"certificates/{digest}.json"]
    assert sha256(raw_plan.strip()).hexdigest()==key and sha256(raw_cert).hexdigest()==digest
    plan,cert=json.loads(raw_plan),json.loads(raw_cert)
    assert plan["case"]==obj["case"] and cert["plan_sha256"]==key
    assert cert["metrics"]["status"]=="SAFE" and cert["metrics"]["E_J"]==float(row["J"])
    raw=(REG/"inputs"/obj["input"]).read_bytes()
    assert sha256(raw).hexdigest()==obj["input_sha256"]
    requests=parse_requests(raw)
    order=plan["rows"]
    assert len(order)==3*len(requests)==3*obj["requests"]
    kinds=Counter(r["kind"] for r in requests)
    counts,ticks,intervals=Counter(),Counter(),defaultdict(list)
    for i,req in enumerate(requests):
        assert req["request"]==i
        unit,opp,start=order[3*i+1]
        device=DEVICES[unit]
        kind=req["kind"]
        duration=DURATIONS[kind+".main",device,opp]
        end=start+duration
        assert req["release_tick"]<=start<end<=req["deadline_tick"]<=obj["horizon_ticks"]
        intervals[device].append((start,end))
        counts[kind,device]+=1
        ticks[kind,device]+=duration
    for device,spans in intervals.items():
        ordered=sorted(spans)
        assert all(left[1]<=right[0] for left,right in zip(ordered,ordered[1:])),device
    meta=dict(mix_pct=obj["mix_pct"],case=obj["id"],arm=row["arm"],rep=int(row["rep"]),
              plan=key,certificate_sha256=digest,successful_repeats=successes,input_sha256=obj["input_sha256"],
              energy_median_J=representative,selected_energy_J=float(row["J"]))
    per_kind=[]
    for kind in CATEGORIES:
        assert kinds[kind]>0 and sum(counts[kind,dev] for dev in DEVICES.values())==kinds[kind]
        for device in DEVICES.values():
            n=counts[kind,device]
            per_kind.append(dict(**meta,kind=kind,device=device,total_of_kind=kinds[kind],
                                 requests_on_device=n,share=n/kinds[kind],busy_s=ticks[kind,device]/10000))
    per_device=[]
    for device in DEVICES.values():
        busy_ticks=sum(ticks[kind,device] for kind in CATEGORIES)
        assert busy_ticks<=obj["horizon_ticks"]
        per_device.append(dict(**meta,device=device,busy_s=busy_ticks/10000,
                               horizon_s=obj["horizon_ticks"]/10000,utilization=busy_ticks/obj["horizon_ticks"]))
    return per_kind,per_device


def stage_rows():
    from analyze import key
    final_steps={}
    for step in data.read("steps"):
        identity=key(step)
        if identity not in final_steps or float(step["t"])>float(final_steps[identity]["t"]):
            final_steps[identity]=step
    grouped=defaultdict(list)
    for row in data.read("cells"):
        if row["safe"]=="1":
            identity=key(row)
            final=final_steps[identity]
            assert (final["plan"],final["J"],final["t"])==(row["plan"],row["J"],row["last_s"])
            grouped[identity[:3]].append(final)
    types,busy=[],[]
    for pct in LEVELS:
        for case,p in sorted(c for c in REGISTRATION if c[0]!="NEUTRAL" and c[1]==pct):
            obj=REGISTRATION[case,p]
            candidates={a:grouped[pct,case,a] for a in ARMS if len(grouped[pct,case,a])>=2}
            if not candidates:
                continue
            folder=OUT/f"A{pct}"/"evidence"/f"{case}.tar.gz"
            archive=read_archive(folder)
            for arm,valid in candidates.items():
                center=median(float(r["J"]) for r in valid)
                selected=min(valid,key=lambda r:(abs(float(r["J"])-center),int(r["rep"]),r["plan"]))
                k,d=allocation(obj,selected,archive,center,len(valid))
                types.extend(k)
                busy.extend(d)
    return types,busy


def paired(rows, keys, measures):
    index={tuple(r[k] for k in keys)+(r["arm"],):r for r in rows}
    output=[]
    for identity,r in index.items():
        if identity[-1]!="Ch4":
            continue
        base=index.get(identity[:-1]+("Ch3-20",))
        if base is None:
            continue
        if "total_of_kind" in r:
            assert r["total_of_kind"]==base["total_of_kind"]
        values=dict(zip(keys,identity[:-1],strict=True))
        for metric in measures:
            values["ch4_"+metric]=r[metric]
            values["ch3_20_"+metric]=base[metric]
            values["delta_"+metric]=r[metric]-base[metric]
        output.append(values)
    return output


def aggregate(rows, keys, measures, fixed):
    groups=defaultdict(list)
    for row in rows:
        groups[tuple(row[k] for k in keys)].append(row)
    summaries=[]
    for identity,group in sorted(groups.items()):
        subset=[r for r in group if r["case"] in fixed]
        assert len(subset)==len(fixed)
        row=dict(zip(keys,identity,strict=True),common_reliable=len(group),fixed_common_reliable=len(subset))
        for metric in measures:
            for name in ("ch4_"+metric,"ch3_20_"+metric,"delta_"+metric):
                row[name]=mean(r[name] for r in group)
                row["fixed_"+name]=mean(r[name] for r in subset) if subset else None
        summaries.append(row)
    return summaries


def main():
    types,busy=stage_rows()
    fixed=set(data.read_json(OUT/"analysis.json")["fixed_common_reliable"]["Ch3-20"])
    tp=paired(types,("mix_pct","case","kind","device"),("share",))
    bp=paired(busy,("mix_pct","case","device"),("busy_s","utilization"))
    tables=dict(device_type_flows=types,device_busy_flows=busy,device_type_pairs=tp,device_busy_pairs=bp,
        device_type_pair_summary=aggregate(tp,("mix_pct","kind","device"),("share",),fixed),
        device_busy_pair_summary=aggregate(bp,("mix_pct","device"),("busy_s","utilization"),fixed))
    for name,rows in tables.items():
        table(name,rows,("mix_pct","case","device"))
    for summary in data.read("energy_summary"):
        if summary["comparator"]=="Ch3-20":
            p=int(summary["mix_pct"])
            assert len({r["case"] for r in tp if r["mix_pct"]==p})==int(summary["common_reliable"])
    print("Verified",len(types)//4,"representative safe plans for device allocation")


if __name__=="__main__":
    main()
