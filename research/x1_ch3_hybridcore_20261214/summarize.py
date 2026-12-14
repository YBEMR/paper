"""Aggregate the independent measurements; retain differences, including negative ones."""
import csv
import json
import math
from pathlib import Path
from statistics import median
import sys

HOME = Path(__file__).resolve().parent
sys.path.insert(0, str(HOME))
from hybrid import FROZEN, TAGS, ARMS, digest, encoded
from run import plan, inputs

STAGES = ("setup","lower","menu","candidate","construct","nomination","certificate","refine")
BUDGET = dict(max_checks=384, max_legal_recipe_pool=128, max_construct_seeds=20,
              max_joint_mappings=4, max_distinct_certificates=24, search_limit_s=600,
              tick_ms=.1, capacities_ticks=[10000,9800,9500,9000,8500])


def read_csv(f):
    with f.open(encoding="utf-8-sig", newline="") as h:
        return list(csv.DictReader(h))


def save(path, rows):
    with path.open("w", encoding="utf-8-sig", newline="") as h:
        w = csv.DictWriter(h,fieldnames=list(rows[0]),lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def same(a,b):
    return int(a==b)


def relative(a,b):
    return (a/b-1.)*100 if a is not None and b else None


def sha(obj):
    return digest(encoded(obj))


def validate(r, frozen, receipt):
    name = r["tag"]
    certs = r["certificates"]
    assert r["jobs_hash"] == frozen["jobs_hash"] == receipt["jobs_hash"]
    assert r["profile"]=="MixedPrefix384"
    assert r["limit_C"]==float(frozen["limit_C"])
    assert r["case"]["counts"]==json.loads(frozen["counts"])
    assert r["requests"]==int(frozen["requests"])
    assert all(math.isfinite(r["stage_s"][k]) for k in STAGES)
    assert r["sec"]>0
    assert len(certs)<=24 and r["checks"]<=384
    assert len(r["seeds"])<=20 and len(r["picks"])<=4
    assert len(set(r["seeds"]))==len(r["seeds"])
    assert all(p in r["seeds"] for p in r["picks"])
    assert len(set(certs[p]["mapping"] for p in r["picks"]))==len(r["picks"])
    assert len(r["joint_results"])==len(r["picks"])
    for p,z in zip(r["picks"],r["joint_results"]):
        assert certs[p]["mapping"]==certs[z]["mapping"]
    assert r["safe_seeds"]==sum(bool(certs[s]["safe"]) for s in r["seeds"])
    assert r["hot_recovery"] == (bool(r["seeds"]) and not r["safe_seeds"])
    if not r["timeout"]:
        safe = [p for p,v in certs.items() if v["safe"]]
        winner = min(safe,key=lambda k:(certs[k]["J"],k)) if safe else None
        assert r["winner"]==winner
    if r["status"]=="safe":
        w = certs[r["winner"]]
        assert w["safe"] and w["J"]==r["J"] and w["unc"]==0
        assert r["event_peak_C"]<=r["sample_peak_C"]+1e-8
        assert r["sample_peak_C"]<=r["upper_C"]+1e-8
        assert r["upper_C"] <= r["limit_C"]-1e-7
    used = r["counts"]
    if r["arm"] != "Base":
        assert used.get("norm_checks",0)>0
        key = "bounded_frontier" if len(r["case"]["counts"][0])==4 else "quotas"
        assert used.get(key,0)>0, (name, key)
    check_names = ("ordered_runs","thermal_lists","mapping_lists")
    expected = [0,0,0]
    if r["route"]=="thermal" and r["arm"]!="Base":
        expected[1 if r["arm"]=="CoreList" else 0]=1
    if r["route"]=="additive" and r["arm"] in ("CoreList","HybridCore"):
        expected[2]=2
    assert [used.get(k,0) for k in check_names]==expected, (name,used,expected)


def collect(target):
    registered = {r["tag"]:r for r in read_csv(FROZEN/"freeze/conditions.csv")
                  if r["panel"]!="controlled"}
    receipts = {r["tag"]:r for r in read_csv(FROZEN/"confirmation/check384_regression.csv")}
    profile = json.loads((FROZEN/"final_algorithm/frozen_profile.json").read_bytes())
    assert all(profile[k]==v for k,v in BUDGET.items())
    design=json.loads((target/"design.json").read_bytes())
    assert design["calls"]==plan() and design["sha256"]==inputs()
    assert {p.stem for p in (target/"raw").glob("*.json")}=={r["run"] for r in plan()}
    recs = []
    for j in plan():
        r = json.loads((target/"raw"/(j["run"]+".json")).read_bytes())
        assert all(r[k]==j[k] for k in ("run","arm","tag"))
        validate(r,registered[j["tag"]],receipts[j["tag"]])
        recs.append(dict(r, round=j["round"]))
    return recs,registered


def main(target):
    recs, frozen = collect(target)
    out=target/"tables"
    out.mkdir(exist_ok=True)
    by = {(r["tag"],r["arm"]):r for r in reversed(recs)}
    search = {(r["tag"],r["arm"]):r for r in read_csv(target/"audit/search.csv")}
    assert set(by)==set(search) and len(by)==24
    each, quality, timing, stages, seeds, nominations = [],[],[],[],[],[]
    for r in recs:
        tag,arm = r["tag"],r["arm"]
        a = search[tag,arm]
        b = by[tag,"Base"]
        f = frozen[tag]
        assert r["case"]==b["case"] and r["jobs_hash"]==b["jobs_hash"]
        assert r["profile"]==f["profile_rule"]
        assert a["replay_sha256"]==sha(r["trace"]["replay"])
        certs = r["certificates"]
        stage = r["stage_s"]
        margin = r["limit_C"] - r["upper_C"] if r["upper_C"] is not None else None
        delta = r["J"]-b["J"] if r["J"] and b["J"] else None
        check = dict(run=r["run"],tag=tag,arm=arm,rep=r["round"],requests=r["requests"],
                     route=r["route"],status=r["status"],timeout=r["timeout"],winner=r["winner"],
                     J=r["J"],delta_J=delta,delta_pct=relative(r["J"],b["J"]),
                     limit_C=r["limit_C"],event_peak_C=r["event_peak_C"],
                     sample_peak_C=r["sample_peak_C"],upper_C=r["upper_C"],margin_C=margin,
                     generated=a["generated"],screen_checks=r["checks"],
                     replayed=a["unique_replays"],legal=a["legal"],seeds=len(r["seeds"]),
                     safe_seeds=r["safe_seeds"],picks=len(r["picks"]),certificates=len(certs),
                     hot_recovery=r["hot_recovery"],sec=r["sec"],
                     **{k+"_s":stage[k] for k in STAGES},
                     unassigned_s=r["sec"]-sum(stage[k] for k in STAGES),
                     same_status=same(r["status"],b["status"]),same_plan=same(r["winner"],b["winner"]),
                     same_source=same(r["source"],b["source"]),
                     same_paths=same(a["path_sha256"],search[tag,"Base"]["path_sha256"]),
                     same_replays=same(r["trace"]["replay"],b["trace"]["replay"]),
                     same_seeds=same(r["seeds"],b["seeds"]),same_picks=same(r["picks"],b["picks"]),
                     same_joint=same(r["joint_results"],b["joint_results"]),
                     matches_frozen=same((r["status"],r["winner"],r["J"]),
                                (f["status"],f["winner"] or None,float(f["J"]) if f["J"] else None)),
                     jobs_hash=r["jobs_hash"],seed_hash=sha(r["seeds"]),pick_hash=sha(r["picks"]),
                     raw_sha256=digest((target/"raw"/(r["run"]+".json")).read_bytes()))
        each.append(check)
        for i,key in enumerate(r["seeds"],1):
            c=certs[key]
            seeds.append(dict(run=r["run"],tag=tag,arm=arm,position=i,seed=key,mapping=c["mapping"],
                              safe=c["safe"],J=c["J"],peak=c["peak"],upper=c["upper"],
                              pick_order=(r["picks"].index(key)+1 if key in r["picks"] else "")))
        for i,(key,z) in enumerate(zip(r["picks"],r["joint_results"]),1):
            c=certs[z]
            nominations.append(dict(run=r["run"],tag=tag,arm=arm,position=i,seed=key,
                                   mapping=c["mapping"],joint=z,safe=c["safe"],J=c["J"],
                                   upper=c["upper"],winner=int(z==r["winner"])))
    for tag in TAGS:
        family = [r for r in each if r["tag"]==tag]
        med = {arm:median(r["sec"] for r in family if r["arm"]==arm) for arm in ARMS}
        for arm in ARMS:
            sub = [r for r in family if r["arm"]==arm]
            a = sub[0]
            assert len(sub)==(3 if tag in ("heavy_8","four_mix_8") else 1)
            checks = ("same_status","same_plan","same_source","same_paths","same_replays","same_seeds",
                      "same_picks","same_joint","matches_frozen")
            stable = ("status","winner","J","upper_C","event_peak_C","screen_checks",
                      "seed_hash","pick_hash","hot_recovery")
            quality.append(dict(tag=tag,arm=arm,n=len(sub),status=a["status"],
                          safe_runs=sum(t["status"]=="safe" for t in sub),
                          consistent=int(all(all(v[k]==a[k] for k in stable) for v in sub)),
                          **{k:a[k] for k in ("J","delta_J","delta_pct","limit_C","event_peak_C",
                             "sample_peak_C","upper_C","margin_C","screen_checks","replayed","legal",
                             "seeds","safe_seeds","hot_recovery","picks","certificates","winner")},
                          **{k:min(t[k] for t in sub) for k in checks}))
            times = [r["sec"] for r in sub]
            timing.append(dict(tag=tag,arm=arm,n=len(sub),median_s=med[arm],min_s=min(times),
                               max_s=max(times),within_20=sum(x<=20 for x in times),
                               vs_Base_s=med[arm]-med["Base"],vs_Base_pct=relative(med[arm],med["Base"]),
                               vs_Core_s=med[arm]-med["Core"],vs_CoreList_s=med[arm]-med["CoreList"],
                               generated=a["generated"],screen_checks=a["screen_checks"],
                               candidate_median_s=median(x["candidate_s"] for x in sub)))
            for stage in (*STAGES,"unassigned","total"):
                values=[x["sec" if stage=="total" else stage+"_s"] for x in sub]
                stages.append(dict(tag=tag,arm=arm,n=len(values),stage=stage,
                                   median_s=median(values),min_s=min(values),max_s=max(values)))
    for name,rows in (("calls",each),("timing",timing),("quality",quality),("stages",stages),
                      ("seeds",seeds),("nominations",nominations)):
        save(out/(name+".csv"),rows)
    print("calls",len(each),"tag-method pairs",len(quality),"seeds",len(seeds),"picks",len(nominations))
    print("mismatches", {k:sum(not r[k] for r in each) for k in checks})
    print("unstable",[(r["tag"],r["arm"]) for r in quality if not r["consistent"]])
    for r in timing:
        if r["n"]==3:
            print(r["tag"], r["arm"], *(round(r[k],4) for k in
                  ("median_s","min_s","max_s","vs_Base_pct","candidate_median_s")))


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv)>1 else HOME/"results")
