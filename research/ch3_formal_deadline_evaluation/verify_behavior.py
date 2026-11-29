"""Independently check the request-level and resource numerators in published tables."""
from collections import Counter, defaultdict
import csv
import gzip
from math import isclose
from statistics import mean, median
from fractions import Fraction

from deadline_data import HERE,TABLES,data,read_csv,registration


def key(row):return (int(row["deadline_ms"]),row["case"],row["arm"],row["plan"])


def near(x,y):
    assert isclose(float(x),float(y),rel_tol=1e-10,abs_tol=1e-8),(x,y)


def verify_behavior():
    constraints={key(r):r for r in data("constraints") if int(r["has_safe"])}
    cases=registration()
    actual_requests={k:read_csv(HERE/"inputs/inputs"/r["input"]) for k,r in cases.items()}
    group=defaultdict(list)
    with gzip.open(TABLES/"request_metrics.csv.gz","rt",encoding="utf8",newline="") as f:
        for r in csv.DictReader(f):
            k=key(r)
            level=k[0]
            raw=actual_requests[k[:2]][int(r["request_id"])]
            assert int(r["request_id"])==len(group[k]) and raw["stream"]==r["stream"] and raw["kind"]==r["kind"]
            near(Fraction(raw["release_ms"]),r["release_ms"])
            near(float(r["finish_ms"])-float(r["release_ms"]),r["response_ms"])
            near(float(Fraction(raw["deadline_ms"]))-float(r["finish_ms"]),r["slack_ms"])
            near(float(r["response_ratio"])+float(r["slack_ratio"]),1)
            near(float(r["slack_ratio"])*level,r["slack_ms"])
            assert 0<=float(r["slack_ms"])<=level
            near(float(r["response_ms"]),float(r["service_ms"])+float(r["waiting_ms"]))
            near(float(r["waiting_ms"]),sum(float(r[m]) for m in ("release_rounding_ms","pre_wait_ms","main_wait_ms","post_wait_ms")))
            group[k].append((float(r["response_ms"]),float(r["slack_ms"]),float(r["waiting_ms"]),r["inference_device"],float(r["finish_ms"])))
    assert set(group)==set(constraints)
    for k,points in group.items():
        r=constraints[k]
        res,slack,wait,devices,finish=zip(*points)
        assert len(points)==int(r["requests"])==len(actual_requests[k[:2]])
        for prefix,series in (("deadline_slack",slack),("response",res)):
            for stat,fun in (("min",min),("mean",mean),("median",median)):
                near(r[stat+"_"+prefix+"_ms"],fun(series))
        near(r["mean_wait_ms"],mean(wait));near(r["last_finish_ms"],max(finish))
        assert Counter(devices)=={dom:int(r[dom+"_requests"]) for dom in set(devices)}
        near(r["gpu_fraction"],devices.count("gpu")/len(devices))
    residence=defaultdict(Counter)
    for r in data("frequency_residency"):
        for m in ("active_s","idle_s","transition_s"):
            residence[key(r),r["domain"]][m]+=float(r[m])
            assert float(r[m])>=0
        near(r["residency_s"],sum(float(r[m]) for m in ("active_s","idle_s","transition_s")))
    for r in data("device_activity"):
        near(sum(float(r[m]) for m in ("active_s","idle_s","transition_s")),r["horizon_s"])
        if r["unit"] in ("gpu","npu"):
            for m in ("active_s","idle_s","transition_s"):
                near(r[m],residence[key(r),r["domain"]][m])
    typical={k for k in constraints if k[1] in ("N02","N09","N12")}
    stages=defaultdict(list)
    with gzip.open(TABLES/"typical_stages.csv.gz","rt",encoding="utf8",newline="") as f:
        for r in csv.DictReader(f):
            k=key(r)
            j=int(r["request_id"])
            assert k in typical and j==len(stages[k])//3
            assert r["stage"]==("pre","main","post")[len(stages[k])%3]
            assert float(r["start_ms"])<float(r["end_ms"])
            if r["stage"]=="post":near(r["end_ms"],group[k][j][4])
            stages[k].append(r["stage"])
    assert all(len(stages[k])==3*len(group[k]) for k in typical)
    common={a["arm"]:set(a["cases"].split(",")) if a["cases"] else set() for a in data("fixed_deadline_energy")}
    for r in data("fixed_behavior"):
        if r["cohort"]!="fixed_three":continue
        caseset=common[r["arm"]]
        assert int(r["n"])==len(caseset)
        assert caseset==(set(r["cases"].split(",")) if r["cases"] else set())
        values=[float(s["mean_deadline_slack_ms"]) for k,s in constraints.items() if k[0]==int(r["deadline_ms"]) and k[1] in caseset and k[2]==r["arm"]]
        if values:near(r["mean_deadline_slack_ms"],mean(values))
        else:assert not r["mean_deadline_slack_ms"]
    return dict(verified_request_rows=sum(map(len,group.values())),verified_typical_stage_rows=sum(map(len,stages.values())),
                verified_device_rows=4*len(group),fixed_behavior_rows=len(data("fixed_behavior")))
