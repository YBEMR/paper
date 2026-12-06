"""Independent audit of the final schedules and representative capacity/electrothermal bounds."""
import argparse
from types import SimpleNamespace
from unittest.mock import patch
from formal import *
sys.path.insert(0,str(ROOT.parent/"prefinal_quality"))
from audit_energy import Audit
from tight_bounds import lp,project

def read_case(cid):
    return json.loads(gzip.decompress((OUT/(cid+".json.gz")).read_bytes()))

def verify(case):
    cid=case["id"]
    r=read_case(cid)
    plant,entry,ini,h,j,H=setup(case)
    assert np.allclose(ini,r["initial_rise_K"]) and np.array_equal(entry,r["entry"])
    assert x.schedule_hash(j)==r["jobs_hash"] and h["safe"]==r["history"]["safe"]
    if not h["safe"]:
        assert not r["methods"]
        return dict(id=cid,history_safe=False)
    flow=SimpleNamespace(j=j,H=H,entry=entry,plant=plant,ini=ini,case=case)
    audit=Audit(flow)
    cert=r["certificates"]
    hashes=set()
    for arm,a in r["methods"].items():
        tried=[row["id"] for row in a["events"]]
        assert len(tried)==len(set(tried))==a["certs"]<=24
        safe=[key for key in tried if cert[key]["safe"]]
        assert a["winner"]==(min(safe,key=lambda k:(cert[k]["J"],k)) if safe else None)
        if a["winner"]:hashes.add(a["winner"])
    for key,raw in r["plans"].items():
        p=np.array(raw,np.int64)
        assert x.schedule_hash(p)==key and np.all((p[:,0]>=0)&(p[:,0]<12))
        x.cm.validate(j,p,H,entry)
        assert cert[key]["J"]>=r["lower_J"]-1e-7
        if cert[key]["safe"]:assert cert[key]["upper"]<=80+1e-7 and not cert[key]["unc"]
    errs={}
    for key in hashes:
        p=np.array(r["plans"][key],np.int64)
        errs[key]=audit.check(p,cert[key])
        v,_=x.cm.evaluate(case["plant"],x.cm.ledger(j,p,H,entry),ini)
        assert v["safe"] and abs(v["J"]-cert[key]["J"])<1e-7
    result=dict(id=cid,history_safe=True,plans=len(cert),distinct_winners=len(hashes),direct_errors_J=errs)
    if cid in DESIGN["representative_bounds"]:
        if cid.startswith("VN"):
            parent=json.loads((ROOT.parent/"prefinal_quality"/"results"/(case["parent_id"]+"_bounds.json")).read_text())
            grid=next(g for g in parent["grids"] if g["bin_ticks"]==250)
            assert abs(parent["incumbent"]-cert[r["methods"]["Proposed"]["winner"]]["J"])<1e-7
            result["bound_source"]="frozen 25 ms LP on identical workload and certified schedule"
        else:
            with patch.object(lp,"make_jobs",return_value=(j,H)):
                grid=lp.run_case(case["plant"],[sum(z) for z in case["counts"]],cid,ini,250)
            result["bound_source"]="new 25 ms LP"
        candidates=[grid[k]["energy_lower_J"] for k in ("energy_safe","energy_no_temp_cap") if grid[k]["status"]==0]
        assert candidates
        result["tight_lower_J"]=max(candidates+[r["lower_J"]])
        result["LP"]=grid
        best=r["methods"]["Proposed"]["winner"]
        if best:
            p=np.array(r["plans"][best],np.int64)
            projected=project(flow,p,250,cert[best])
            assert max(candidates)<=projected["projected_J"]+1e-6
            result["projection"]=projected
            result["proposed_J"]=cert[best]["J"]
    return result

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--worker")
    args=parser.parse_args()
    if args.worker:
        rows=[verify(c) for c in DESIGN["cases"] if c["plant"].endswith("-"+args.worker)]
        (ROOT/("audit_"+args.worker+".json")).write_text(json.dumps(rows,default=x.cm.serial,allow_nan=False,indent=1),encoding="utf8")
    else:
        import subprocess
        for tag in ("E0","EA","EB"):
            subprocess.run([sys.executable,"-X","utf8",__file__,"--worker",tag],check=True)
if __name__=="__main__":main()
