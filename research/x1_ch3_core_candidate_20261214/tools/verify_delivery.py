"""Verify the submitted evidence as a clean, read-only snapshot. No solver calls."""
from pathlib import Path
import sys,ast,math,collections,hashlib,json,xml.etree.ElementTree as ET
sys.path.insert(0,str(Path(__file__).resolve().parent))
from evidence import *
from archive_checks import audit
from compare import gap

def main():
    assert __debug__
    m=data(ROOT/"manifest.json")
    for f,meta in m["files"].items():
        filename=ROOT/f
        content=filename.read_bytes()
        assert hashlib.sha256(content).hexdigest()==meta["sha256"],f
        assert len(content)==meta["bytes"],f
        header=("blob %d"%len(content)).encode()+bytes([0])
        assert hashlib.sha1(header+content).hexdigest()==meta["git_blob"],f
        if f.endswith(".py"):compile(content,f,"exec")
        if f.endswith(".svg"):ET.fromstring(content)
        if f.endswith(".json"):json.loads(content)
    proposal=data(ROOT/"freeze_proposal.json")
    assert proposal["ready_to_freeze"] and proposal["acceptance"]["acceptance_complete"]
    assert all(proposal[k] is False for k in ("registered","official_solver_modified","official_registry_modified",
                                            "chapter4_modified","thesis_modified"))
    for k in ("migration","baselines","acceptance"):assert proposal[k]==m[k]
    assert sha(OUT/"checksum_algorithm.txt")==m["algorithm_set_sha256"]==proposal["algorithm_set_sha256"]
    assert m["configuration"]==data(OUT/"runtime.json")["profile"]
    for line in (OUT/"checksum_algorithm.txt").read_text().splitlines():
        checksum,path=line.split("  ")
        assert sha(ROOT/path)==checksum
    clean=data(OUT/"clean_export.json")
    assert clean["total"]==28 and len(clean["regenerated"])==26 and len(clean["checked_in_wrappers"])==2
    assert m["algorithm_set_sha256"]==clean["checksum_file_sha256"]
    tab=audit()
    for a,b in zip(tab,rows(OUT/"cross_host.csv"),strict=True):
        assert {k:str(v) if v is not None else "" for k,v in a.items()}==b
    assert len(tab)==26
    fr={r["tag"]:r for r in rows(REF/"freeze/conditions.csv")}
    mig=rows(ROOT/"migration.csv")
    assert len(mig)==127 and len(set(r["full_input_hash"] for r in mig))==115
    assert sum(r["method"]=="独立补跑" for r in mig)==8
    assert sum(r["method"]=="同输入引用" for r in mig)==10
    assert collections.Counter(r["status"] for r in mig)==dict(safe=121,proven_infeasible=2,
                 invalid_history=3,no_safe_schedule_found=1)
    cfg=data(ALG/"cases.json")
    old=cores()
    assert len(old)==109
    def numeric(x):
        return None if x in ("",None) else float(x)
    for r in mig:
        t=r["tag"]; name=r["evidence_tag"]
        assert hashobj([keycase(cfg[t]),r["jobs_hash"]])==r["full_input_hash"],t
        assert r["old_hash"]==r["core_hash"] and r["old_status"]==r["status"]
        gap(numeric(r["core_J"]),numeric(r["old_J"]))
        assert r["verified"]=="True" and r["rerun_pending"]=="False"
        original=fr[t]
        assert original["winner"]==r["old_hash"] and original["status"]==r["old_status"]
        assert numeric(original["J"])==numeric(r["old_J"])
        assert from_table(original)==keycase(cfg[t])
        if r["method"]=="独立补跑":
            f,key=r["old_receipt"].split("#")
            assert packet(REF/f)[key]["tag"]==t
            d=data(ROOT/r["core_source"])["delivery"]
            assert d["status"]==r["status"] and (d["winner"] or "")==r["core_hash"]
            assert (d["certificate"] or {}).get("J")==numeric(r["core_J"])
        else:assert numeric(r["core_J"])==numeric(r["old_J"])
        if r["status"]=="safe":
            assert float(r["event_peak_C"])<=float(r["core_upper_C"])+1e-6
            assert float(r["core_upper_C"])<=float(r["limit_C"])-1e-7
        else:
            assert not r["core_J"] and not r["core_hash"]
        if name in old:
            v=old[name]
            assert v["input_hash"]==r["jobs_hash"] and v["status"]==r["status"]
            assert v["winner"]==(r["core_hash"] or None) and v["J"]==numeric(r["core_J"])
            assert v["upper"]==numeric(r["core_upper_C"])
    assert max(abs(float(r["delta_J"] or 0)) for r in mig)==proposal["migration"]["max_abs_delta_J"]
    assert len(rows(OUT/"prior_109.csv"))==109
    assert len(rows(OUT/"control_links.csv"))==18
    checks=rows(OUT/"independent_replay.csv")
    assert len(checks)==120 and {r["tag"] for r in mig if r["core_hash"]}-{r["tag"] for r in checks}=={"H1_25"}
    assert max(abs(float(r["delta_abs_J"])) for r in checks)<1e-6
    for c in rows(OUT/"controls.csv"):
        d=data(OUT/"recovered"/(c["tag"]+".json"))
        if d["winner"]:
            b=b"".join(int(v).to_bytes(8,"little",signed=True) for line in d["prior_schedule"] for v in line)
            assert hashlib.sha256(b).hexdigest()==d["winner"]==c["plan_hash"]
        else:
            assert d["diagnosis"]["weighted_tick_demand"]>d["diagnosis"]["weighted_tick_capacity"]
    b=rows(ROOT/"baseline_review.csv")
    assert len(b)==669 and len(rows(OUT/"baseline_summary.csv"))==96
    assert collections.Counter(r["replay"] for r in b)==dict(safe=572,no_plan=58,no_delivery=39)
    profiles=("two","central","dla_high","dla_low")
    tr=[r for name in profiles for r in rows(OUT/f"trajectory_{name}.csv")]
    separate=[r for name in profiles for r in rows(OUT/f"independent_{name}.csv")]
    assert len(tr)==751 and len(separate)==130
    assert all(r["verdict"]=="safe" for r in separate)
    assert sum(r["arm"]=="Core" for r in tr)==121
    assert sum(r["verdict"]=="safe" for r in tr)==693
    for r in tr+separate:
        if r["verdict"]!="safe":
            assert r["verdict"]=="no_plan" and r["arm"]!="Core"
            continue
        assert len(r["trace_sha256"])==64 and float(r["abs_error_J"])<1e-6
        assert r["unc"]=="0" and float(r["norm_upper_C"])<=float(r["limit_C"])-1e-7
    trcore={r["tag"]:r for r in tr if r["arm"]=="Core"}
    assert trcore.keys()=={r["tag"] for r in mig if r["core_hash"]}
    for r in mig:
        if not r["core_hash"]:continue
        a=trcore[r["tag"]]
        assert a["winner"]==r["core_hash"] and a["full_input"]==r["full_input_hash"]
        assert a["event_peak_C"]==r["event_peak_C"]
        gap(a["independent_J"],r["core_J"])
        gap(a["norm_upper_C"],r["core_upper_C"])
    assert trcore["H1_25"]["source"]=="new/api/H1_25.json"
    assert len(rows(OUT/"adaptations.csv"))==176
    assert all(r["common_n"]=="59" for r in rows(OUT/"adaptation_summary.csv"))
    for r in rows(OUT/"baseline_summary.csv"):
        assert abs(float(r["delta_mean_pct_point"] or 0))<1e-9
        assert sum(int(r[k]) for k in ("strict_wins","strict_losses","strict_ties"))==int(r["paired"])
        assert sum(int(r[k]) for k in ("wins_over_1e_7J","losses_over_1e_7J","ties_within_1e_7J"))==int(r["paired"])
    assert all(r["budget_equal"]==r["input_equal"]=="True" for r in b)
    assert len(rows(OUT/"missing_baseline_plans.csv"))==58
    assert sum(r["status"]=="safe" for r in rows(OUT/"adaptations.csv"))==130
    assert len(rows(OUT/"calls.csv"))==26 and len(rows(OUT/"acceptance.csv"))==14
    assert len(rows(OUT/"cold.csv"))==3 and len(rows(OUT/"temperature.csv"))==121
    assert len(rows(OUT/"pairs.csv"))==631
    print("Verified",len(m["files"]),"files, 26 workers, 2 API results, 2 probes, 127 rows, 121 safe replays.")
    print("Baselines 572 certified / 58 missing plans / 39 no delivery. Independent adaptations 130 certified.")
    print("Candidate accepted for author review. Official registry unchanged.")

if __name__=="__main__":main()
