"""Verify the submitted evidence as a clean, read-only snapshot. No solver calls."""
from pathlib import Path
import sys,ast,math,collections,hashlib,json,xml.etree.ElementTree as ET
sys.path.insert(0,str(Path(__file__).resolve().parent))
from evidence import *

def main():
    assert __debug__
    m=data(ROOT/"manifest.json")
    for f,meta in m["files"].items():
        filename=ROOT/f
        content=filename.read_bytes()
        assert hashlib.sha256(content).hexdigest()==meta["sha256"],f
        assert len(content)==meta["bytes"],f
        if f.endswith(".py"):compile(content,f,"exec")
        if f.endswith(".svg"):ET.fromstring(content)
        if f.endswith(".json"):json.loads(content)
    assert not data(ROOT/"freeze_proposal.json")["registered"]
    assert not data(ROOT/"freeze_proposal.json")["ready_to_freeze"]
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
        assert numeric(r["core_J"])==numeric(r["old_J"])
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
    assert sum(r["verdict"]=="复核通过" for r in b)==572
    assert len(rows(OUT/"missing_baseline_plans.csv"))==58
    assert sum(r["status"]=="safe" for r in rows(OUT/"adaptations.csv"))==130
    assert len(rows(OUT/"calls.csv"))==26 and len(rows(OUT/"acceptance.csv"))==14
    assert len(rows(OUT/"cold.csv"))==3 and len(rows(OUT/"temperature.csv"))==121
    assert len(rows(OUT/"pairs.csv"))==631
    print("Archive checks complete. Raw worker files and original runtime match remain open.")

if __name__=="__main__":main()
