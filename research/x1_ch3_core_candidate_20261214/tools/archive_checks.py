"""Validate the fixed Linux receipt set and compare it to the surviving Windows summaries."""
from pathlib import Path
import sys, hashlib, statistics
sys.path.insert(0,str(Path(__file__).resolve().parent))
from migrate import *
from compare import audit_reference, gap

def plan_hash(plan):
    assert plan and all(len(line)==3 for line in plan)
    return hashlib.sha256(b"".join(v.to_bytes(8,"little",signed=True) for line in plan for v in line)).hexdigest()

def audit():
    assert __debug__
    records=list(tasks())
    assert len(records)==26 and set((OUT/"raw").glob("*.json"))=={target(*x) for x in records}
    assert len(list((OUT/"api").glob("*.json")))==2
    assert len(list((OUT/"probe").glob("*.json")))==4
    engine=hashlib.sha256()
    for p in sorted(ALG.rglob("*")):
        if p.suffix in (".py",".json"):engine.update(p.read_bytes())
    runtime=data(OUT/"runtime.json")
    env=runtime["runtime"]
    platform=[env[k] for k in ("os","release","cpu","python","numpy","scipy","numba")]
    assert len(runtime["bindings"])==19 and len(rows(OUT/"source_equivalence.csv"))==51
    for b in runtime["bindings"].values():assert sha(ALG/b["file"])==b["sha256"]
    assert runtime["profile"]==data(ALG/"engine/profile.json")
    for p,h in data(OUT/"build_sources.json").items():assert sha(ROOT.parent/p)==h
    def bykey(f):
        return {(r["arm"],r["tag"],int(r["rep"])):r for r in rows(f)}
    win=bykey(OUT/"windows_legacy/calls.csv")
    linux=bykey(OUT/"calls.csv")
    assert set(win)==set(linux)==set(records)
    mig={r["tag"]:r for r in rows(ROOT/"migration.csv")}
    accept={(r["tag"],int(r["rep"])):r for r in rows(OUT/"acceptance.csv")}
    cfg=data(ALG/"cases.json")
    summary=[]
    for key in records:
        arm,tag,n=key
        f=target(*key)
        a,b=win[key],linux[key]
        v=data(f); d=v["delivery"]; cert=d["certificate"] or {}; s=d.get("search") or {}
        assert (v["arm"],v["tag"],v["rep"])==key
        assert d["case"]==cfg[tag] and d["jobs_hash"]==mig[tag]["jobs_hash"]
        assert v["platform"]==platform and int(v["threads"])==1
        if arm=="Core":assert v["engine"]==engine.hexdigest()
        assert a["status"]==b["status"]==d["status"]==mig[tag]["status"]
        assert a["plan_hash"]==b["winner"]==(d["winner"] or "")==mig[tag]["core_hash"]
        assert int(a["checks"])==int(b["checks"])==v["checks"]<=384
        assert len(v["certificates"])<=24 and len(v["seeds"])<=20 and len(v["picks"])<=4
        assert s.get("screened",0)<=(20 if v["route"]=="additive" else 128)
        assert not s.get("timeout",False)
        assert float(b["sec"])==v["sec"]>0
        for k,val in s.get("stage_s",{}).items():assert float(b[k])==val
        assert maybe(b["J"])==cert.get("J")
        if d["winner"]:
            assert d["status"]=="safe" and plan_hash(d["plan"])==d["winner"]
            assert cert==v["certificates"][d["winner"]] and cert["safe"] and not cert["unc"]
            assert cert["upper"]<=float(mig[tag]["limit_C"])-1e-7
            gap(cert["upper"],float(mig[tag]["old_upper_C" if arm=="Base" else "core_upper_C"]))
            gap(v["event_peak_C"],float(mig[tag]["event_peak_C"]))
        if arm=="Core" and tag in REPS:
            check=audit_reference(tag,v,prior(tag)[0])
            ac=accept[tag,n]
            for k,val in check.items():assert (str(val) if val is not None else "")==ac[k],(tag,k)
            assert ac["source_digest"]==v["source"] and ac["trace_digest"]==hashobj(v["trace"])
        summary.append(dict(arm=arm,tag=tag,rep=n,status=d["status"],checks=v["checks"],winner=d["winner"],
           windows_summary_J=a["J"],linux_J=b["J"],abs_delta_J=gap(maybe(a["J"]),maybe(b["J"])),
           raw=f.relative_to(ROOT).as_posix(),sha256=sha(f),input_sha256=mig[tag]["full_input_hash"]))
    for r in rows(OUT/"cold.csv"):
        times=[float(linux["Core",r["tag"],n]["sec"]) for n in (1,2,3)]
        for k,fn in (("median_s",statistics.median),("min_s",min),("max_s",max)):
            assert fn(times)==float(r[k])
    for t in REPS[1:3]:
        other=data(OUT/"probe"/(t+".json"))
        assert other["arm"]=="researchCore" and other["tag"]==t
        assert other["source"]==sha(OUT/"probe"/(t+"_input.json"))
    h=data(OUT/"api/H1_25.json")
    assert plan_hash(h["plan"])==h["winner"]==mig["H1_25"]["core_hash"]
    assert h["jobs_hash"]==mig["H1_25"]["jobs_hash"]
    gap(h["certificate"]["J"],float(mig["H1_25"]["core_J"]))
    mix=data(OUT/"api/mix60.json")
    t=next(t for t in cfg if t.startswith("mix60_"))
    assert mix["case"]==cfg[t] and mix["status"]=="proven_infeasible"
    assert mix["diagnosis"]==data(target("Core",t,1))["delivery"]["diagnosis"]
    assert mix["diagnosis"]["weighted_tick_demand"]-mix["diagnosis"]["weighted_tick_capacity"]==34000
    entries={r["tag"]:r for r in rows(OUT/"path_audit.csv")}
    assert entries["heavy_8"]["matches"]=="384" and entries["four_mix_8"]["matches"]=="768"
    assert sum(int(r["duplicate"]) for r in rows(OUT/"merge_order.csv"))==1
    return summary

if __name__=="__main__":
    tab=audit()
    write(OUT/"cross_host.csv",tab)
    print("Compared",len(tab),"cases and replicates. Max abs J",max(r["abs_delta_J"] or 0 for r in tab))
