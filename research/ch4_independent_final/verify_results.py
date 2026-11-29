"""Independent deadline, unit, statistical and physical index checks on archived results."""
import gzip,hashlib,json,subprocess
from statistics import median
from evaluate import HERE,OUT,load,events
def run():
    reg=json.loads((HERE/"registration/cases.json").read_bytes())["cases"]
    cells=load("cells");cert=load("certificates");points=load("steps");targets=load("targets");mech=load("mechanism");pairs=load("pairs")
    budget=json.loads((OUT/"budget.json").read_bytes())
    admission=json.loads(gzip.decompress((OUT/"audit/registration.json.gz").read_bytes()))
    frozen=admission["prereg"]
    def committed(path):
        return subprocess.check_output(["git","show",frozen+":research/ch4_independent_final/registration/"+path],cwd=HERE.parents[1])
    assert committed("cases.json")==(HERE/"registration/cases.json").read_bytes()
    receipts={};nplans=0
    for o in reg:
        c=o["id"];idx=json.loads((OUT/"physical"/c/"index.json").read_bytes())
        assert admission["cases"][c]==o
        archive=gzip.decompress((OUT/"inputs"/(c+".csv.gz")).read_bytes())
        assert archive==committed("inputs/"+o["input"]) and hashlib.sha256(archive).hexdigest()==o["input_sha256"]
        nplans+=len(idx["plans"])
        for arm in "ABCR":
            for rep in (1,2,3):
                k=(c,arm,str(rep))
                pick=lambda rows:[r for r in rows if (r["case"],r["arm"],r["rep"])==k]
                rs=pick(cells);metrics=pick(mech);assert len(metrics)==1 and len(rs)<=1
                if not rs:
                    assert metrics[0]["outcome"]=="unstarted";continue
                r=rs[0];cap=int(r["cap"]);d=OUT/"logs"/c/f"r{rep}-{arm}-{cap}"
                receipt=json.loads(gzip.decompress((d/"receipt.json.gz").read_bytes()))
                receipts[k]=receipt
                assert receipt["bound"]==cap and receipt["reason"]==r["stop"]
                s,early,tail,pause=[events(d/(label+".jsonl.gz")) for label in ("search","early","refine","pause")]
                raw=next((e["t"] for e in s if e["t"]<=cap and e["event"]=="certificate" and e["point"]["status"]=="SAFE"),None)
                split=cap-(5 if cap==60 else 3);cut=split if raw is not None and raw<split else cap
                received=sorted((e["t"],e.get("stage","search/physical"),e["point"]) for ev,stop in ((s,cut),(early,pause[0]["until"] if pause else 0),(tail,cap)) for e in ev if e["t"]<=stop and e["event"]=="certificate")
                assert all(t<=min(cap,receipt["wall"]) for t,_,_ in received)
                assert [(t,stage,p["plan"]) for t,stage,p in received]==[(float(e["t"]),e["stage"],e["plan"]) for e in pick(cert)]
                assert all(e["request_sha"]==o["input_sha256"] for e in s if "request_sha" in e)
                assert not pause or arm=="C" and raw is not None and raw<=14
                best=None;changes=[]
                for t,stage,p in received:
                    assert p["plan"] in idx["plans"] and p["slack"]>=0
                    if p["status"]=="SAFE":
                        assert p["peak"]<=80 and p["bounds"][0]<=p["J"]<=p["bounds"][1]
                        if best is None or p["bounds"][1]<best["bounds"][0]:
                            best=p;changes.append((t,p["plan"]))
                assert changes==[(float(e["t"]),e["plan"]) for e in pick(points)]
                assert (best["plan"] if best else "")==r["plan"]
                if not best:assert not any(r[k] for k in ("J","lo","hi","first","last"))
                refs=[float(x["hi"]) for x in cells if x["case"]==c and x["arm"]=="R" and x["safe"]=="1"]
                for tg in pick(targets):
                    if len(refs)<2:
                        assert tg["outcome"]=="no_reference" and not tg["upper_target_J"];continue
                    threshold=median(refs)*(1.01 if tg["target"]=="tol" else 1)
                    assert float(tg["upper_target_J"])==threshold
                    hit=next(((t,stage,p["plan"]) for t,stage,p in received if p["status"]=="SAFE" and p["bounds"][1]<=threshold),None)
                    if hit:assert hit==(float(tg["first_hit_s"]),tg["stage"],tg["plan"])
                    else:assert not tg["first_hit_s"] and tg["hit"]=="0"
        rs=sorted([r for k,r in receipts.items() if k[0]==c],key=lambda x:x["order"])
        assert len({r["core"] for r in rs})<=1 and all(a["start"]+a["wall"]<=b["start"] for a,b in zip(rs,rs[1:]))
    assert len(cells)==budget["units"] and len(receipts)==len(cells) and budget["summed_nominal"]==sum(int(c["cap"]) for c in cells)<=4320
    assert budget["prep"]["cpu_s"]<=240 and budget["formal"]["cpu_s"]<=4500
    assert len(targets)==288 and len(pairs)==144 and len(mech)==144
    for r in load("target_contrasts"):
        assert sum(int(r[k]) for k in ("both","base_only","test_only","neither","no_reference"))==36
    data=dict(preregistration=frozen,expected_units=144,issued=len(cells),archived_certificates=len(cert),unique_physical_plans=nplans,complete_targets=len(targets),
              passing_input_and_clock_audit=True,passing_target_audit=True)
    (OUT/"verification.json").write_bytes((json.dumps(data,indent=1)+"\n").encode());print(data)
if __name__=="__main__":run()
