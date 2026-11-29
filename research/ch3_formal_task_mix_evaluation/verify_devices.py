"""Reaggregate published per-request maps and compare type totals, utilization and energy."""
import csv
import gzip
import math
from collections import defaultdict,Counter
from mix_data import OUT,data,read_csv,registration

def verify():
    reg=registration()
    inputs={key:read_csv(OUT.parent/"inputs/inputs"/item["input"]) for key,item in reg.items()}
    reps={(int(r["mix_pct"]),r["case"],r["arm"]):r for r in data("representatives") if r["plan"]}
    allocations={}; devices={}
    for table,target,keyfields in (("device_allocation",allocations,("kind","device")),("device_activity",devices,("device",))):
        for r in data(table):
            key=(int(r["mix_pct"]),r["case"],r["arm"])
            assert r["plan"]==reps[key]["plan"] and r["rep"]==reps[key]["rep"]
            target[key+tuple(r[k] for k in keyfields)]=r
    schedules=tallied=0
    for key,rep in reps.items():
        q=inputs[key[:2]]; h=reg[key[:2]]["horizon_ticks"]/10000
        sample=allocations[key+("A","gpu")]
        file=OUT/sample["assignment_file"]
        counts=Counter();times=Counter();power=Counter();therm=Counter()
        with gzip.open(file,"rt",encoding="utf8",newline="") as f:
            for i,(r,slot) in enumerate(zip(csv.DictReader(f),q,strict=True)):
                assert int(r["request"])==i and all(r[k]==slot[k] for k in ("kind","scene","stream"))
                ident=r["kind"],r["device"]
                counts[ident]+=1;times[ident]+=(int(r["end_tick"])-int(r["start_tick"]))/10000
                power[ident]+=float(r["activity_J"]);therm[ident]+=float(r["busy_energy_J"])
                tallied+=1
        activity=0
        for dev in ("cpu1","cpu2","gpu","npu"):
            dr=devices[key+(dev,)]
            assert math.isclose(sum(float(dr[k]) for k in ("idle_s","busy_s","switch_s")),h,abs_tol=1e-8)
            assert math.isclose(float(dr["utilization"]),float(dr["busy_s"])/h,abs_tol=1e-8)
            assert math.isclose(float(dr["peak_upper_C"]),float(rep["peak_"+dev+"_C"]),abs_tol=1e-8)
            activity+=float(dr["activity_J"])
            if dev not in ("gpu","npu"):continue
            for k in "AB":
                r=allocations[key+(k,dev)]
                assert int(r["requests_on_device"])==counts[k,dev]
                assert int(r["type_total"])==sum(s["kind"]==k for s in q)
                for field,val in (("busy_s",times[k,dev]),("activity_J",power[k,dev]),("busy_energy_J",therm[k,dev]),
                                  ("share_within_type",counts[k,dev]/int(r["type_total"]))):
                    assert math.isclose(float(r[field]),val,abs_tol=1e-8)
            assert math.isclose(sum(times[k,dev] for k in "AB"),float(dr["busy_s"]),abs_tol=1e-8)
        assert math.isclose(activity,float(rep["activity_J"]),abs_tol=2e-7)
        schedules+=1
    return dict(actual_schedules=schedules,main_request_assignments=tallied,allocation_rows=len(allocations),node_energy_rows=len(devices))
