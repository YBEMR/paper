"""Check paired inputs, solver budgets, winners and full-window electrothermal energy."""
import argparse
import json
import sys
from types import SimpleNamespace
from run import CFG,HERE,OUT,formal,four,x,load_record,parent_record
from platform_four import np,px,activate,workload
sys.path.insert(0,str(HERE.parent/"prefinal_quality"))
from audit_energy import Audit

def audit(profile):
    dim="two" if profile=="two" else "four"
    ids=sum(CFG["two"].values(),[]) if dim=="two" else CFG["four"][profile]+(list(CFG["adjacent_ms"]) if profile=="central" else [])
    if dim=="four":
        entries={}
        for cid in ids:
            c=load_record(OUT/dim/"original"/(cid+".json.gz"))["case"]
            h=c["history_period"]
            if h in entries:continue
            p,entry,ini,hist=x.plant_entry(c)
            if h is None:
                entry=np.asarray(x.cm.old["pair"]);ini=p.idle(entry)
            entries[h]=(entry,ini)
        plant=activate(profile);x.cm.matrices=px.matrices=plant.mat
    results=[]
    for cid in ids:
        pair=[load_record(OUT/dim/m/(cid+".json.gz")) for m in ("original","bounded")]
        a,b=pair;c=a["case"]
        for field in ("case","jobs","jobs_hash","H_ticks","entry","history","initial_rise_K","physics","lower_J"):
            assert a[field]==b[field],(cid,field)
        if dim=="two":plant,entry,ini,h,j,H=formal.setup(c)
        else:
            entry,ini=entries[c["history_period"]]
            j,H=workload(c["counts"],c["scene_s"],10*c["deadline_ms"],10*c["tail_ms"])
        assert np.array_equal(entry,a["entry"]) and np.allclose(ini,a["initial_rise_K"])
        assert H==a["H_ticks"] and x.schedule_hash(j)==a["jobs_hash"] and np.array_equal(j,a["jobs"])
        if cid not in CFG["adjacent_ms"]:
            ref=parent_record(dim,cid)
            assert ref["jobs_hash"]==a["jobs_hash"]
            for method in ("Proposed","Proposed-no-joint"):
                old=ref["methods"][method];replay=a["methods"][method]
                assert old["winner"]==replay["winner"] and old["events"]==replay["events"]
                if old["winner"]:
                    key=old["winner"];assert abs(a["certificates"][key]["J"]-ref["certificates"][key]["J"])<1e-7
        seen={}
        checker=Audit(SimpleNamespace(plant=plant,entry=entry,ini=ini,j=j,H=H))
        for r in pair:
            for v in r["methods"].values():
                opts=[p["id"] for p in v["events"]]
                assert len(opts)==len(set(opts))==v["certs"]<=24 and not v["timeout"]
                safe=[k for k in opts if r["certificates"][k]["safe"]]
                assert v["winner"]==(min(safe,key=lambda k:(r["certificates"][k]["J"],k)) if safe else None)
            for k,p in r["plans"].items():
                plan=np.asarray(p);v=r["certificates"][k];assert x.schedule_hash(plan)==k
                assert v["safe"] and v["upper"]<=80+1e-7 and v["J"]>=r["lower_J"]-1e-7
                if k not in seen:seen[k]=checker.check(plan,v)
        fail=b.get("deadline_diagnosis")
        if cid=="tight":
            assert fail["status"]=="proven_infeasible"
            w=fail["first_overloaded_interval"];tasks=w["tasks"]
            total=0
            for job in tasks:
                i=job["index"];k=j[i,1];available=j[i,2]-2-j[i,4]
                assert px.dur[k,8:].min()>available and j[i,4]>=w["start"] and j[i,2]-2<=w["end"]
                total+=px.dur[k,:8].min()
            assert total==w["demand"]>w["end"]-w["start"]
        results.append(dict(id=cid,archive_reproduced=cid not in CFG["adjacent_ms"],plans_checked=len(seen),max_error_J=max(seen.values(),default=0.)))
        plant.cache.clear()
    (HERE/("audit_"+profile+".json")).write_text(json.dumps(results,indent=2),encoding="utf8")
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("profile",choices=["two",*CFG["four"]])
    audit(p.parse_args().profile)
