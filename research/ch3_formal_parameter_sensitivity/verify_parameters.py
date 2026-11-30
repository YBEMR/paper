"""Cross-check the complete registered batch, delivery cutoff, paired samples and evidence index."""
from collections import defaultdict
import gzip
import json
from math import isclose
from pathlib import Path
from statistics import median
import sys
import time

from settings import GROUPS, SETTINGS

HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/"ch3_formal_energy_evaluation"))
import formal_data as data

OUT = HERE/"results"
data.TABLES = OUT/"tables"


def key(row):
    return row["case"],row["arm"],int(row["rep"])


def main():
    wall=time.perf_counter()
    cpu=time.process_time()
    cases={r["id"]:r for r in data.CASES}
    wanted={(case,arm,rep) for case in cases for arm in SETTINGS for rep in (1,2,3)}
    cells=data.read("cells")
    excluded=data.read("blocked")
    assert {key(row) for row in cells+excluded} == wanted and len(cells)+len(excluded)==len(wanted)==504
    account=data.read_json(OUT/"budget.json")["formal"]
    if "recovery_commit" in account:
        recovered=json.loads(gzip.decompress((OUT/"audit"/"recovery-20261130"/"census.json.gz").read_bytes()))
        assert {key(r) for r in recovered["closed"]} == {key(r) for r in cells if r["cohort"]=="original"}
        assert {key(r) for r in recovered["pending"]} == {key(r) for r in cells if r["cohort"]=="resumed"}
        assert {key(r) for r in recovered["interrupted"]} == {key(r) for r in excluded}
        assert all(r["exclusion"]=="storage_interruption" for r in excluded)
        assert account["interrupted_reserved_s"] + 60*len(cells) == 30240
        for r in recovered["closed"]:
            raw=OUT/"audit"/r["case"]/f"r{r['rep']}-{r['arm']}"/"receipt.json.gz"
            assert data.digest(gzip.decompress(raw.read_bytes())) == r["receipt_sha256"]
    snapshots=data.read("snapshots")
    assert len(snapshots)==5*len(cells)
    by_key=defaultdict(list)
    for row in data.read("certificates"):
        by_key[key(row)].append(row)
    indices={case:data.read_json(OUT/"physical"/case/"index.json") for case in cases}
    timeline={(key(row),int(row["seconds"])):row for row in snapshots}
    formal_steps=defaultdict(list)
    for row in data.read("steps"):
        formal_steps[key(row)].append(row)
    by_flow=defaultdict(list)
    counts=defaultdict(int)
    for row in cells:
        unit=key(row)
        code,arm,_=unit
        case=cases[code]
        by_flow[code,arm].append(row)
        charged=float(row["charged_s"])
        assert 0 <= charged <= 60 and float(row["cap"]) == 60
        expected=case["input_sha256"]
        log=OUT/"audit"/code/f"r{row['rep']}-{arm}"
        mapping=data.read_json(HERE/"config/admission"/arm/"bindings.json")
        bindings=json.loads(gzip.decompress((log/"bindings.json.gz").read_bytes()))
        assert mapping==bindings
        start=data.records(log/"start.jsonl.gz")
        assert len(start)==1 and start[0]["core"] == [int(row["core"])]
        search=data.records(log/"search.jsonl.gz")
        assert any(event.get("request_sha")==expected for event in search)
        cut=SETTINGS[arm].split
        events=by_key[unit]
        first_safe=next((e for e in events if e["stream"]=="search" and e["status"]=="SAFE" and e["t"]),None)
        search_end=cut if first_safe and float(first_safe["t"])<min(cut,charged) else charged
        current=[]
        for e in events:
            delivered=float(e["t"]) if e["t"] else None
            cap=(search_end if e["stream"]=="search" else charged)
            plan=indices[code]["plans"][e["plan"]]
            assert e["certificate_sha256"] in indices[code]["certificates"]
            assert plan["trace_sha"]==e["trace_sha256"]
            assert int(e["eligible"])==int(delivered is not None and delivered<=cap)
            if not e["eligible"]=="1":
                counts[e["exclude"]]+=1
                continue
            if e["status"]=="SAFE":
                assert float(e["peak_C"])<=80 and float(e["slack_ms"])>=0
                assert isclose(sum(float(e[k]) for k in data.PARTS),float(e["J"]),abs_tol=1e-8)
                if not current or float(e["hi"])<float(current[-1]["lo"]):
                    current.append(e)
        assert [(e["plan"],e["t"]) for e in current] == [(e["plan"],e["t"]) for e in formal_steps[unit]]
        assert bool(current)==bool(int(row["safe"])) and (current[-1]["plan"] if current else "")==row["plan"]
        for when in data.TIMES:
            incumbent=next((e["plan"] for e in reversed(current) if float(e["t"])<=when),"")
            assert timeline[unit,when]["plan"]==incumbent
    flows={(r["case"],r["arm"]):r for r in data.read("flow_results")}
    for idx,r in flows.items():
        success=[float(row["J"]) for row in by_flow[idx] if row["safe"]=="1"]
        assert int(r["reliable"])==int(len(success)>=2) and int(r["safe"])==len(success)
        assert (float(r["J"]) if r["J"] else None)==(median(success) if success else None)
    for r in data.read("flow_pairs"):
        a=flows[r["case"],r["arm"]]; b=flows[r["case"],r["baseline"]]
        assert (r["common"]=="1")== (a["reliable"]=="1" and b["reliable"]=="1")
        if r["common"]=="1":
            assert float(r["change_pct"])==100*(float(a["J"])/float(b["J"])-1)
        else:
            assert not r["change_pct"]
    w=data.read("layer_metrics")
    for row in w:
        setting=SETTINGS[row["arm"]]
        horizon=cases[row["case"]]["horizon_ticks"]-3010
        assert int(row["planned"])==horizon//setting.window
        assert 0 <= int(row["max_selected"]) <= setting.quota_cap
        assert int(row["ledger_calls"])<=int(row["selected"])<=int(row["native_slots"])
    for case in cases:
        expected=data.read_json(OUT/"physical"/case/"verification.json")
        index=indices[case]
        assert expected==[len(index["plans"]),len(index["certificates"])]
    data.dump(OUT/"verification.json",dict(passed=True,registered=504,observations=len(cells),blocked=len(excluded),
        snapshots=len(snapshots),logged_certificates=sum(map(len,by_key.values())),excluded_delivery=dict(counts),
        distinct_plans=sum(len(index["plans"]) for index in indices.values()),
        archived_certificates=sum(len(index["certificates"]) for index in indices.values()), layers=len(w),
        historical_observations_used=0,verification_wall_s=time.perf_counter()-wall,
        verification_cpu_s=time.process_time()-cpu))
    print("Verified",len(cells),"observations,",len(snapshots),"snapshots and",len(indices),"physical archives",flush=True)


if __name__=="__main__":
    main()
