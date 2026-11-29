"""Reconstruct the historical selection witness from recorded identities and certificates."""
import csv
import hashlib
import json
from pathlib import Path
import numpy as np

HERE = Path(__file__).resolve().parent / "config/historical_hot_witness"


def hash_bytes(raw):
    return hashlib.sha256(raw).hexdigest()


def load(path):
    return json.loads((HERE/path).read_bytes())


def log(path):
    return [json.loads(line) for line in (HERE/path).read_bytes().splitlines()]


def certified(directory):
    program = (HERE/directory/"plan.json").read_bytes().strip()
    certificate=load(directory+"/certificate.json")
    assert hash_bytes(program)==certificate["plan_sha256"]
    plan=json.loads(program)
    with np.load(HERE/directory/"trace.npz",allow_pickle=False) as raw:
        trace=raw["events"]
    assert trace.shape[1]==31 and np.isfinite(trace).all()
    assert trace[0,0]==0 and trace[-1,1]==123010
    assert np.array_equal(trace[:-1,1],trace[1:,0])
    m=certificate["metrics"]
    assert abs(sum(m[k] for k in ("base_J","activity_J","switch_J","temperature_J","external_J"))-m["E_J"])<1e-8
    return certificate,tuple(row[0] for row in plan["rows"][1::3]),hash_bytes(trace.tobytes())


def main():
    source=load("source.json")
    for path,r in source["files"].items():
        assert hash_bytes((HERE/path).read_bytes())==r["sha256"],path
    gate=load("gate.json")
    witness,=gate["witnesses"]
    with (HERE/"candidate_identity.csv").open(encoding="utf8",newline="") as inp:
        mapping={r["plan"]:r["mapping"] for r in csv.DictReader(inp) if r["case"]==witness["case"]}
    pool={}
    first=None
    for event in log("search.jsonl"):
        if event["event"]!="certificate" or event["t"]>55:
            continue
        p=event["point"]
        if p["status"] not in ("SAFE","HOT") or p["plan"] in pool:
            continue
        assert p["slack"]>=0
        pool[p["plan"]]=dict(point=p,t=event["t"],mapping=mapping[p["plan"]])
        if p["status"]=="SAFE" and (first is None or p["bounds"][1]<first["bounds"][0]):
            first=p
    def order(r):
        return r["point"]["bounds"][1], r["t"], r["point"]["plan"]
    safe_mappings={r["mapping"] for r in pool.values() if r["point"]["status"]=="SAFE"}
    safety=[first["plan"]]
    seen={mapping[first["plan"]]}
    for r in sorted(pool.values(),key=order):
        if len(safety)==4:
            break
        if r["point"]["status"]=="SAFE" and r["mapping"] not in seen:
            safety.append(r["point"]["plan"])
            seen.add(r["mapping"])
    legacy,=[r for r in log("refine.jsonl") if r["event"]=="end" and r.get("task")=="selection"]
    assert safety==legacy["seeds"] and len(safety)==4
    hot=min((r for r in pool.values() if r["point"]["status"]=="HOT" and r["mapping"] not in safe_mappings),key=order)
    winner=hot["point"]
    assert winner["bounds"][1]<first["bounds"][0] and winner["plan"]==witness["plan"]
    start,map_start,trace_start=certified("hot")
    end,map_end,trace_end=certified("safe")
    assert start["plan_sha256"]==winner["plan"] and end["plan_sha256"]==witness["best_safe_plan"]
    assert map_start==map_end
    t0,t1=start["metrics"],end["metrics"]
    assert t0["status"]=="HOT" and t1["status"]=="SAFE"
    assert max(t0["peak_hi"])>80>=max(t1["peak_hi"]) and t1["min_deadline_slack_ms"]>=0
    assert t1["E_bounds"][1]<witness["historical_four_J"]
    report=dict(passed=True,role="historical witness only; no optimization executed",
                plans=len(pool),safe_mappings=len(safe_mappings),single_safe=safety[:1],
                safe_maps_only=safety,full_selector=safety[:3]+[winner["plan"]],
                removed_fourth_safe=safety[3],historical_recovery_kernel="ordinary, legacy diagnostic",
                original_peak=max(t0["peak_hi"]),historical_safe_peak=max(t1["peak_hi"]),
                original_energy=t0["E_J"],historical_safe_energy=t1["E_J"],
                original_trace_sha256=trace_start,historical_safe_trace_sha256=trace_end)
    print(json.dumps(report,indent=2))


if __name__=="__main__":
    main()
