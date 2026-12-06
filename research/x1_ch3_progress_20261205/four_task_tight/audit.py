"""Independently integrate the winning schedules and exercise the analytical quota reduction."""
from types import SimpleNamespace
import argparse
import gzip
import itertools
import json
import sys
from four import frontier,CFG,HERE,activate,workload,x,px,np
import formal
sys.path.insert(0,str(HERE.parent/"prefinal_quality"))
from audit_energy import Audit

OUT=HERE/"results"
def read(path):return json.loads(gzip.decompress(path.read_bytes()))
def direct(plant,ini,entry,j,H,p,v,checker):
    assert x.schedule_hash(p)==v.get("id",x.schedule_hash(p))
    L=x.cm.ledger(j,p,H,entry)
    cert=dict(v,reference_J=v.get("reference_J",L[2]))
    err=checker.check(p,cert)
    fresh,_=x.cm.evaluate(plant.cfg["name"],L,ini)
    assert fresh["safe"]==v["safe"] and abs(fresh["upper"]-v["upper"])<1e-6
    return err

def verify(profile):
    rows=[]
    if profile=="two":
        for cid in CFG["tight_cases"]:
            from tight import source_path
            orig=read(source_path(cid))
            plant,entry,ini,h,j,H=formal.setup(orig["case"])
            checker=Audit(SimpleNamespace(plant=plant,entry=entry,ini=ini,j=j,H=H))
            for phase in ["tight","beam","splice"]:
                r=read(OUT/(phase+"_"+cid+".json.gz"))
                assert r["jobs_hash"]==orig["jobs_hash"]==x.schedule_hash(j)
                certs=dict(orig["certificates"])
                for t in r.get("trials",r.get("entries",[])):
                    for s in ("raw","joint"):
                        if s in t:certs[t[s]["id"]]=t[s]
                errors=[]
                for k,p in r["plans"].items():
                    p=np.array(p);assert x.schedule_hash(p)==k
                    errors.append(direct(plant,ini,entry,j,H,p,certs[k],checker))
                rows.append(dict(id=cid,suite=phase,plans=len(errors),error_J=max(errors,default=0.)))
    else:
        cases=[c for c in CFG["cases"] if c["profile"]==profile]
        plant=activate(profile);x.cm.matrices=px.matrices=plant.mat
        # Exhaustively check the energy and load optima on small four-coordinate boxes.
        n=np.array([4,3,5,2]);box=np.array(list(itertools.product(*(range(k+1) for k in n))))
        checked=0
        for g,d,cap in itertools.product(range(8),range(8,12),(450,750,1100,1500)):
            G=(n-box)@px.dur[:,g];D=box@px.dur[:,d];l=np.maximum(G,D)
            e=(n-box)@px.inc[:,g]+box@px.inc[:,d];legal=l<=cap
            got=frontier(n,g,d,cap,px.dur,px.inc)
            if not legal.any():assert (got==-1).all()
            else:
                for k,q in enumerate(got):
                    i=np.where((box==q).all(axis=1))[0][0];assert legal[i]
                    if k==0:assert abs(e[i]-e[legal].min())<1e-10
                    else:assert l[i]==l[legal].min()
            checked+=1
        for c in cases:
            r=read(OUT/(c["id"]+".json.gz"));j,H=workload(c["counts"],CFG["scene_s"],10*c["deadline_ms"],10*CFG["tail_ms"])
            entry=np.array(r["entry"]);ini=np.array(r["initial_rise_K"])
            assert x.schedule_hash(j)==r["jobs_hash"] and H==r["H_ticks"] and np.array_equal(j,r["jobs"])
            counts=np.array([np.bincount(j[j[:,0]//(CFG["scene_s"]*10000)==s,1],minlength=4) for s in (0,1)])
            assert np.array_equal(counts,np.array(c["counts"])*CFG["scene_s"])
            checker=Audit(SimpleNamespace(plant=plant,entry=entry,ini=ini,j=j,H=H))
            assert set(CFG["methods"]).issubset(r["methods"])
            for a in r["methods"].values():
                ids=[e["id"] for e in a["events"]];assert len(ids)==len(set(ids))==a["certs"]<=24
                safe=[k for k in ids if r["certificates"][k]["safe"]]
                assert a["winner"]==(min(safe,key=lambda k:(r["certificates"][k]["J"],k)) if safe else None)
            errors=[]
            for k,p in r["plans"].items():
                p=np.array(p);assert x.schedule_hash(p)==k
                v=r["certificates"][k];assert v["safe"] and v["J"]>=r["lower_J"]-1e-7
                errors.append(direct(plant,ini,entry,j,H,p,v,checker))
            rows.append(dict(id=c["id"],plans=len(errors),error_J=max(errors,default=0.),quota_checks_per_profile=checked))
            plant.cache.clear()
    (HERE/("audit_"+profile+".json")).write_text(json.dumps(rows,indent=2),encoding="utf8")

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("profile",choices=[*CFG["dla_activity_multiplier"],"two"])
    verify(parser.parse_args().profile)
