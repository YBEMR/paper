"""Validate the new worker and prior evidence. Produce tables without performing a search."""
from pathlib import Path
import sys, statistics
sys.path.insert(0,str(Path(__file__).resolve().parent))
from run import *
from compare import gap, audit_reference

def prior(t):
    fs=list((HY/"results/raw").glob(f"*_Core_{t}_1.json"))
    if fs:
        f=fs[0]; v=data(f)
        assert v["arm"]=="Core" and v["tag"]==t
        return v,"hybrid/results/raw/"+f.name
    f=target("researchCore",t,1)
    return data(f),"results/raw/"+f.name

def main():
    logs=cores()
    cases=data(ALG/"cases.json")
    frozen=rows(REF/"freeze/conditions.csv")
    lookup={r["tag"]:r for r in frozen}
    links={r["tag"]:r for r in rows(OUT/"control_links.csv")}
    trajectories={r["tag"]:r for f in OUT.glob("trajectory_*.csv") for r in rows(f) if r["arm"]=="Core"}
    controls=controlled()
    accept=[]; calls=[]; comparison=[]; times=[]; digests=set()
    for a,t,n in tasks():
        z=data(target(a,t,n));v=z["delivery"];s=v.get("search") or {};cert=v.get("certificate") or {}
        r=lookup[t]
        assert keycase(v["case"])==from_table(r) and v["jobs_hash"]==r["jobs_hash"]
        assert (v["winner"] or "")==r["winner"] and v["status"]==r["status"]
        gap(cert.get("J"),maybe(r["J"]))
        assert z["checks"]==int(r["screen_checks"] or 0)
        assert not s.get("timeout",False)
        calls.append(dict(arm=a,tag=t,rep=n,sec=z["sec"],status=v["status"],winner=v["winner"],J=cert.get("J"),
                     delta_J=cert["J"]-float(r["J"]) if cert else None,checks=z["checks"],seeds=len(z["seeds"]),picks=len(z["picks"]),joint=len(z["joint_results"]),
                     certs=len(z["certificates"]),event_peak_C=z["event_peak_C"],sample_peak_C=cert.get("peak"),
                     upper_C=cert.get("upper"),route=z["route"],recovery=s.get("hot_recovery",False),**s.get("stage_s",{})))
        if a!="Core":continue
        digests.add(z["engine"])
        if t in REPS:
            old,origin=prior(t);log=logs[t]
            checks=audit_reference(t,z,old)
            assert log["seeds"]==z["seeds"] and log["picks"]==z["picks"] and log["joint"]==hashobj(z["joint_results"])
            gap(log["upper"],cert.get("upper")); gap(log["peak"],cert.get("peak"))
            if "delivery" in old:
                assert old["delivery"]["diagnosis"]==v["diagnosis"] and old["delivery"]["history"]==v["history"]
            else:
                assert old["winner"]==v["winner"] and old["status"]==v["status"] and old["origins"]==s.get("events",[])
                assert old["hot_recovery"]==s.get("hot_recovery",False)
            accept.append(dict(tag=t,rep=n,reference=origin,route=z["route"] or "history",status=v["status"],
                       checks=z["checks"],unique_replays=len(z["trace"].get("replay",[])),seed_count=len(z["seeds"]),
                       nominations=len(z["picks"]),source_digest=z["source"],trace_digest=hashobj(z["trace"]),
                       hot_recovery=bool(s.get("hot_recovery")),**checks))
        else:
            prev=controls_archive(r)
            original=prev.get("search") or {}
            source="compact/evidence/"+r["ref_bundle"]+"#"+r["ref_source"]
            archive_checks=original.get("screen_attempts",0)
            if archive_checks>384:
                base=data(target("Base",t,1)); original=base["delivery"]["search"]
                assert base["trace"]==z["trace"] and base["checks"]==384
                source="results/raw/"+target("Base",t,1).name
            if v["status"]=="proven_infeasible":
                assert v["diagnosis"]==prev["diagnosis"]
                proof=v["diagnosis"]
                assert proof["weighted_tick_capacity"]<proof["weighted_tick_demand"]
            else:
                assert prev["winner"]==v["winner"] and prev["plan"]==v["plan"]
            seeds=[e["id"] for e in original.get("events",[]) if e["stage"]=="construct"]
            picks=original.get("seeds_for_joint",[])
            joint=original.get("joint_results",[])
            assert seeds==z["seeds"] and picks==z["picks"] and joint==z["joint_results"]
            assert original.get("screen_attempts",0)==z["checks"]
            comparison.append(dict(tag=t,raw_source=source,historical_reference_checks=archive_checks,
                frozen_checks=z["checks"],status=v["status"],plan_hash=v["winner"],J=cert.get("J"),
                delta_J=cert["J"]-float(r["J"]) if v["winner"] else None,old_sample_C=r["peak_C"],event_C=z["event_peak_C"],
                sample_C=cert.get("peak"),old_upper_C=r["upper_C"],new_upper_C=cert.get("upper"),
                seed_count=len(seeds),picks=len(picks),joint=len(joint),seeds_equal=True,picks_equal=True,
                joint_equal=True,seed_list=hashobj(seeds),pick_list=hashobj(picks),joint_list=hashobj(joint),
                diagnosis=json.dumps(v["diagnosis"],sort_keys=True),wall_s=z["sec"]))
    assert len(digests)==1
    profile=hashlib.sha256()
    for file in sorted(ALG.rglob("*")):
        if file.suffix in (".py",".json"):profile.update(file.read_bytes())
    assert profile.hexdigest() in digests
    for t in REPS[:3]:
        a=[r for r in calls if r["arm"]=="Core" and r["tag"]==t]
        assert len(a)==3
        sec=[r["sec"] for r in a]
        times.append(dict(tag=t,n=3,median_s=statistics.median(sec),min_s=min(sec),max_s=max(sec),
                   below20=sum(x<20 for x in sec),**{"median_"+k:statistics.median(r[k] for r in a)
                   for k in ("setup","lower","menu","candidate","construct","nomination","certificate","refine")}))
    write(OUT/"calls.csv",calls)
    write(OUT/"cold.csv",times)
    write(OUT/"acceptance.csv",accept)
    write(OUT/"controls.csv",comparison)
    tab=[]; bound=[]
    for i,r in enumerate(frozen,1):
        t=r["tag"];ref=links.get(t,{}).get("reuse_tag") or t
        c=cases[t]
        key=hashobj([keycase(c),r["jobs_hash"]])
        if ref in logs:
            v=logs[ref];old=lookup[ref]
            assert from_table(old)==keycase(c) and old["jobs_hash"]==r["jobs_hash"]
            J,peak,upper,w,status,checks=[v[k] for k in ["J","peak","upper","winner","status","checks"]]
            where="simplification/"+v["source"]
            mode="109回归" if t==ref else "同输入引用"
        else:
            f=target("Core",t,1); z=data(f);dv=z["delivery"]; cert=dv["certificate"] or {}
            J,peak,upper=map(cert.get,("J","peak","upper"))
            w,status,checks=dv["winner"],dv["status"],z["checks"]
            where="results/raw/"+f.name;mode="独立补跑"
        gap(J,maybe(r["J"]))
        if ref in logs:assert J==maybe(r["J"])
        assert w==(r["winner"] or None) and status==r["status"] and int(r["screen_checks"] or 0)==checks
        reason=dict(safe="排程相同，能耗差见差值列，更新认证上界，计时单列",invalid_history="入口热史无效，不进入能耗均值",
                    proven_infeasible="保留原不可行见证，不进入能耗均值",no_safe_schedule_found="保留预算内未交付，不能推论不可行")[status]
        ev=change=margin=None
        if status=="safe":
            tr=trajectories[t]
            assert tr["verdict"]=="safe" and tr["winner"]==w and tr["full_input"]==key
            assert abs(float(tr["sample_peak_C"])-peak)<1e-6 and abs(float(tr["norm_upper_C"])-upper)<1e-6
            ev=float(tr["event_peak_C"])
            change=upper-float(r["upper_C"]);margin=float(r["limit_C"])-upper
            bound.append(dict(tag=t,panel=r["panel"],limit_C=r["limit_C"],event_C=ev,old_sample_C=r["peak_C"],
                       core_sample_C=peak,old_upper_C=r["upper_C"],core_upper_C=upper,delta_C=change,margin_C=margin,
                       independent_upper_C=tr["norm_upper_C"],trajectory_sha256=tr["trace_sha256"]))
        tab.append(dict(row=i,tag=t,panel=r["panel"],family=r["family"],jobs_hash=r["jobs_hash"],full_input_hash=key,
                   old_commit=BASE,old_source=r["source"],old_receipt=("freeze/evidence/controlled.json.gz#controlled_five_"+t+".json" if r["source_receipt"]=="controlled_entry" else r["source_receipt"]),evidence_tag=ref,core_source=where,
                   method=mode,old_status=r["status"],status=status,old_hash=r["winner"],core_hash=w,old_J=r["J"],core_J=J,
                   delta_J=J-float(r["J"]) if w else None,limit_C=r["limit_C"],event_peak_C=ev,old_sample_C=r["peak_C"],
                   sample_C=peak,old_upper_C=r["upper_C"],core_upper_C=upper,delta_upper_C=change,margin_C=margin,
                   checks=checks,verified=True,needed_initially=mode=="独立补跑",rerun_pending=False,usable="是",reason=reason))
    assert len(tab)==127 and len(bound)==121
    write(ROOT/"migration.csv",tab)
    write(OUT/"temperature.csv",sorted(bound,key=lambda r:r["margin_C"]))
    print("entry",len(accept),"controls",len(comparison),"migrated",len(tab),collections.Counter(r["status"] for r in tab))
    print("max bound delta",max((r["delta_C"],r["tag"]) for r in bound),"min",min((r["delta_C"],r["tag"]) for r in bound))
    print("closest",min((r["margin_C"],r["tag"]) for r in bound))

if __name__=="__main__":main()
