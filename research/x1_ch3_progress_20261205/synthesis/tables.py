"""Rebuild regression, comparison, thermal and ablation tables from published receipts."""
import csv
import gzip
import hashlib
import json
from collections import defaultdict
from math import prod
from pathlib import Path
from statistics import mean, median

HERE=Path(__file__).resolve().parent
PROJECT=HERE.parent
DESIGN=json.loads((HERE/"design.json").read_bytes())


def table(name):
    with (PROJECT/name).open(encoding="utf-8-sig",newline="") as f:return list(csv.DictReader(f))


def read(path):return json.loads(gzip.decompress(path.read_bytes()))


def write(name,rows):
    with (HERE/name).open("w",encoding="utf8",newline="") as f:
        writer=csv.DictWriter(f,fieldnames=list(dict.fromkeys(k for r in rows for k in r)),lineterminator="\n")
        writer.writeheader();writer.writerows(rows)


def project(r):
    return {k:r.get(k) for k in ("J","status","winner","peak_C","upper_C","jobs_hash")}


def local(name,arm,cap=80):
    p=HERE/"receipts"/f"{name}_{arm}_{cap:g}_0.json.gz"
    d=read(p)
    return dict(project(d),seeds=d["budget"]["seeds"],maps=d["maps"],calls=d["budget"]["picks"],
                certs=d["budget"]["certs"],source=p.relative_to(PROJECT).as_posix())


def direct(name,arm):
    p=PROJECT/"mapspace/evidence"/(name+".json.gz")
    d=read(p)[arm]
    if arm!="Base":
        # By Cauchy-Schwarz, n*sum(p^2) >= n/number_of_maps in each menu.
        m=d["meta"]
        assert m["mapping_product"]>=4 and m["frequency_product"]>=2*m["mapping_product"]
        assert 1<len(set(map(tuple,d["case"]["counts"])))<len(d["case"]["counts"])
    assert all(s["safe"] for s in d["seed_data"]) and d["winner"]
    return dict(project(d),status="safe",seeds=len(d["seed_data"]),maps=len({s["mapping"] for s in d["seed_data"]}),
                calls=len(d["nominated"]),certs=d["meta"]["certs"],source=p.relative_to(PROJECT).as_posix()+"#"+arm)


def energy(preliminary=False):
    prior=table("candidate_recovery/regression.csv")
    checks={r["case"]:r for r in table("mapping_diversity/entry_regression.csv")}
    thermal=table("candidate_recovery/thermal.csv")
    old=read(PROJECT/"candidate_recovery/evidence.json.gz")
    matrix=[]
    for row in prior:
        name=row["case"]
        source=PROJECT/row["source"]
        assert hashlib.sha256(source.read_bytes()).hexdigest()==row["source_sha256"]
        archived=read(source)
        c=archived["case"]
        assert archived["jobs_hash"]==row["jobs_hash"]
        counts=c["counts"];mixed=1<len(set(map(tuple,counts)))<len(counts)
        previous=dict(row)
        win=previous["winner"]
        cert=archived["certificates"].get(win,{})
        if win and not cert:
            for bundle in old.values():
                if bundle["case"]!=c or bundle.get("limit_C",80)!=80:continue
                for evidence in bundle["arms"].values():
                    cert=evidence["certificates"].get(win,{})
                    if cert:break
                if cert:break
        if mixed:
            p=HERE/"receipts"/f"{name}_Adaptive_80_0.json.gz"
            if p.exists():result=local(name,"Adaptive")
            else:
                result=direct(name,"MapShared")
                assert read(PROJECT/"mapspace/evidence"/(name+".json.gz"))["MapShared"]["case"]==c
            route="direct"
        else:
            result=dict(project(previous),peak_C=cert.get("peak") or checks.get(name,{}).get("peak_C"),
                        upper_C=cert.get("upper"),source="candidate_recovery/regression.csv#"+name)
            rerun=HERE/"receipts"/f"{name}_Adaptive_80_0.json.gz"
            if rerun.exists():
                fresh=local(name,"Adaptive")
                assert fresh["winner"]==win and abs(float(previous["J"])-fresh["J"])<1e-7
                result=fresh
            route="inherited"
        assert result["jobs_hash"]==row["jobs_hash"]
        if result["J"]:
            assert result["peak_C"] and result["winner"]
        matrix.append(dict(case=name,panel=row["panel"],classes=row["classes"],scenes=len(counts),counts=json.dumps(counts),
                      deadline_ms=c["deadline_ms"],scene_s=c["scene_s"],tail_ms=c["tail_ms"],plant=c["plant"],
                      profile=c.get("profile"),history_period=c["history_period"],ambient_C=35,limit_C=80,
                      parent_J=row["J"],parent_winner=win,route=route,**result,
                      savings_pct=100*(1-float(result["J"])/float(row["J"])) if result["J"] and row["J"] else None))
    assert len(matrix)==88
    write("regression.csv",matrix)
    # On a fresh experiment this file identifies the missing certificate bounds.
    # Publish comparison tables only after capped replacement runs are available.
    needed=[("ratio6_new","Parent"),("heavy_8","CAuWS-based"),("two_5_reverse","Parent")]
    complete=all((HERE/"receipts"/f"{n}_{a}_80_0.json.gz").exists() and
                 "attempts" in read(HERE/"receipts"/f"{n}_{a}_80_0.json.gz")["budget"] for n,a in needed)
    if not complete:
        if preliminary:return
        raise ValueError("Run complete.py to obtain the budget-matched comparison receipts")

    lookup={r["case"]:r for r in matrix}
    changes=[]
    thermo={(r["case"],float(r["limit_C"]),r["arm"]):r for r in thermal}
    for r in table("comprehensive/runs.csv"):
        if r["arm"] not in ("Proposed","Default") or int(r["rep"])>1:continue
        result=dict(project(r),source="comprehensive/runs.csv#"+r["run"])
        if float(r["ambient_C"])==35 and float(r["limit_C"])==80 and r["case"] in lookup:
            v=lookup[r["case"]]
            if r["jobs_hash"]==v["jobs_hash"] and str(v["history_period"] or "")==r["history_period"]:
                result=dict(project(v),source=v["source"])
        key=r["case"],float(r["limit_C"]),"HotEnergy"
        if key in thermo and float(r["ambient_C"])==35:
            v=thermo[key]
            assert v["jobs_hash"]==r["jobs_hash"]
            result=dict(project(v),source="candidate_recovery/thermal.csv#HotEnergy")
        changes.append(dict(run=r["run"],case=r["case"],classes=r["classes"],counts=r["counts"],deadline_ms=r["deadline_ms"],
                            scene_s=r["scene_s"],scenes=r["scenes"],ambient_C=r["ambient_C"],limit_C=r["limit_C"],
                            history_period=r["history_period"],**result))
    write("controlled.csv",changes)
    heat=[]
    for r in thermal:
        if r["arm"]!="HotEnergy":continue
        base=thermo[r["case"],float(r["limit_C"]),"Frozen"]
        case=lookup[r["case"]]
        counts=json.loads(case["counts"])
        assert not 1<len(set(map(tuple,counts)))<len(counts)
        heat.append(dict(case=r["case"],limit_C=r["limit_C"],initial_C=r["initial_C"],no_recovery=base["status"],
                         initial_safe_seeds=r["safe_seeds"],picks=r["nominations"],certs=r["certificates"],
                         **project(r),source="candidate_recovery/thermal.csv"))
    write("thermal.csv",heat)
    hold=[]
    for name in ("ratio6_new","mix6_new",*DESIGN["holdouts"]):
        for arm in ("Parent","Adaptive"):
            d=local(name,arm) if (HERE/"receipts"/f"{name}_{arm}_80_0.json.gz").exists() else direct(name,"Base" if arm=="Parent" else "MapShared")
            hold.append(dict(case=name,stage="new" if name in DESIGN["holdouts"] else "prior",arm=arm,**d))
    write("holdout.csv",hold)
    routes=[]
    for f in sorted((PROJECT/"mapspace/evidence").glob("*.json.gz")):
        catalog=read(f)
        base,option=catalog["Base"],catalog["MapShared"]
        name=base["case"]["id"]
        if name in lookup:
            final=lookup[name]
            route=final["route"]
        else:
            final=next(r for r in hold if r["case"]==name and r["arm"]=="Adaptive")
            route="direct"
        assert base["jobs_hash"]==option["jobs_hash"]==final["jobs_hash"]
        parent_J=base["J"]
        if base["meta"].get("screen_attempts",base["meta"]["attempts"])>1536:
            parent_J=next(r["J"] for r in hold if r["case"]==name and r["arm"]=="Parent")
        routes.append(dict(case=name,classes=len(base["case"]["counts"][0]),scenes=len(base["case"]["counts"]),
                      route=route,parent_J=parent_J,always_direct_J=option["J"],adaptive_J=final["J"],
                      status=final["status"],adaptive_winner=final["winner"],source=f.relative_to(PROJECT).as_posix()))
    write("routing_comparison.csv",routes)
    features=[]
    direct_names=[r["case"] for r in matrix if r["route"]=="direct"]+[r["case"] for r in hold if r["arm"]=="Adaptive"]
    for name in direct_names:
        path=HERE/"receipts"/f"{name}_Adaptive_80_0.json.gz"
        if path.exists():
            evidence=read(path);meta=evidence["routing"];counts=evidence["config"]["counts"]
        else:
            evidence=read(PROJECT/"mapspace/evidence"/(name+".json.gz"))["MapShared"]
            meta=evidence["meta"];counts=evidence["case"]["counts"]
        n,m=meta["local_recipes"],meta["local_maps"]
        floor=prod(n)/prod(m)
        exact=prod(h*v for h,v in zip(meta["collision"],n)) if "collision" in meta else None
        assert prod(m)>=4 and (exact if exact is not None else floor)>=2
        features.append(dict(case=name,scenes=len(counts),distinct_rates=len(set(map(tuple,counts))),
                        local_recipes=json.dumps(n),local_maps=json.dumps(m),mapping_product=prod(m),
                        collision_ratio_lower=floor,collision_ratio_exact=exact,route="direct"))
    write("route_features.csv",features)


    arms=[]
    for name in DESIGN["ablation_cases"]:
        for arm in DESIGN["ablation_arms"]:
            path=HERE/"receipts"/f"{name}_{arm}_80_0.json.gz"
            if path.exists():d=local(name,arm)
            elif arm=="NoDirect" and (HERE/"receipts"/f"{name}_Parent_80_0.json.gz").exists():
                d=local(name,"Parent")
            else:
                eq={"NoDirect":"Base","Adaptive":"MapShared","NoLink":"MapSpread",
                    "NoRecovery":"MapShared","NoLinkSpread":"MapPotential"}
                d=direct(name,eq[arm])
            arms.append(dict(case=name,arm=arm,**d))
    write("ablation.csv",arms)
    spec=DESIGN["diagnostic_heat"]
    if all((HERE/"receipts"/f"{spec['case']}_{arm}_{spec['limit_C']:g}_0.json.gz").exists() for arm in spec["arms"]):
        write("mixed_thermal.csv",[dict(case=spec["case"],arm=arm,limit_C=spec["limit_C"],**local(spec["case"],arm,spec["limit_C"])) for arm in spec["arms"]])
    retained=[]
    for row in table("mapping_diversity/flows.csv"):
        if row["classes"]=="4" and row["scenes"]=="2" and row["arm"] in ("Cap2","Base","Potential","Cap2+Potential"):
            retained.append({k:row[k] for k in ("case","arm","seeds","mappings","nominated","certificates","final_J","winner","peak_C")})
    write("retention.csv",retained)

    baseline=[]
    for source in ("comprehensive/registered.csv","multiscene/flows.csv"):
        for r in table(source):
            if r["arm"] not in ("Zhou-based","Li-based","CAuWS-based","Niknafs-based","CAuWS+joint","Niknafs+joint","Reference-rank"):continue
            rerun=HERE/"receipts"/f"{r['case']}_{r['arm']}_80_0.json.gz"
            receipt_source=source
            if rerun.exists():
                new=local(r["case"],r["arm"])
                assert new["jobs_hash"]==r["jobs_hash"]
                r=dict(r,J=new["J"],status=new["status"],peak_C=new["peak_C"],winner=new["winner"])
                receipt_source=new["source"]
            v=lookup[r["case"]]
            assert v["jobs_hash"]==r["jobs_hash"]
            pct=100*(1-float(v["J"])/float(r["J"])) if v["J"] and r["J"] else None
            baseline.append(dict(panel=v["panel"],case=r["case"],arm=r["arm"],baseline_J=r["J"],
                      baseline_status=r.get("status") or ("safe" if r["safe"]=="True" else "no_delivery"),
                      baseline_peak_C=r["peak_C"],baseline_winner=r["winner"],final_J=v["J"],final_status=v["status"],
                      final_winner=v["winner"],jobs_hash=v["jobs_hash"],saving_pct=pct,source=receipt_source))
    for r in table("comprehensive/random_pairs.csv"):
        v=lookup[r["case"]]
        assert r["safe"]==r["attempts"]=="3" and v["winner"] and abs(float(r["X1_J"])-float(v["J"]))<1e-7
        baseline.append(dict(panel=v["panel"],case=r["case"],arm="Random median",baseline_J=r["random_median_J"],
                        baseline_status="safe",baseline_peak_C=r["median_peak_C"],baseline_winner=None,
                        final_J=v["J"],final_status=v["status"],final_winner=v["winner"],jobs_hash=v["jobs_hash"],
                        saving_pct=100*(1-float(v["J"])/float(r["random_median_J"])),source="comprehensive/random_pairs.csv"))
    write("baseline_pairs.csv",baseline)
    groups=defaultdict(list)
    for r in baseline:groups[r["panel"],r["arm"]].append(r)
    summary=[]
    for (panel,arm),rows in groups.items():
        pairs=[r["saving_pct"] for r in rows if r["saving_pct"] is not None]
        summary.append(dict(panel=panel,arm=arm,registered=len(rows),baseline_safe=sum(bool(r["baseline_J"]) for r in rows),
                       final_safe=sum(bool(r["final_J"]) for r in rows),paired=len(pairs),mean_saving_pct=mean(pairs) if pairs else None))
    write("baseline_summary.csv",summary)


def timing():
    raw=[]
    for path in sorted((HERE/"samples").glob("*.json.gz")):
        r=read(path)
        raw.append(dict(case=r["case"],arm=r["arm"],limit_C=r["limit_C"],rep=int(path.name.split("_")[-1].split(".")[0]),
                    **project(r),**{k:r[k] for k in ("wall_s","cpu_s","first_safe_s","setup","lower","menu","candidate","construct","nomination","certificate","refine","other_s")}))
    panels=[(c,80,DESIGN["timing_arms"]+DESIGN["timing_extra"].get(c,[])) for c in DESIGN["timing_cases"]]
    h=DESIGN["timing_thermal"]
    panels.append((h["case"],h["limit_C"],h["arms"]))
    assert len(raw)==sum(len(arms) for _,_,arms in panels)*DESIGN["timing_reps"]
    write("timing.csv",raw)
    summary=[]
    for case,cap,arms in panels:
        for arm in arms:
            rows=[r for r in raw if r["case"]==case and r["limit_C"]==cap and r["arm"]==arm]
            assert len({r["winner"] for r in rows})==1 and len(rows)==DESIGN["timing_reps"]
            stages=[k for k in raw[0] if k not in ("case","arm","rep","limit_C","status","winner","jobs_hash")]
            summary.append(dict(case=case,limit_C=cap,arm=arm,completed=len(rows),safe=sum(r["status"]=="safe" for r in rows),
                                **{k:median(v) if (v:=[r[k] for r in rows if r[k] is not None]) else None for k in stages}))
    write("timing_medians.csv",summary)


if __name__=="__main__":
    import sys
    energy(preliminary="--energy" in sys.argv)
    if "--energy" not in sys.argv:timing()
