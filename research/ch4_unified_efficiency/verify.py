"""Independent reconstruction of the headline metrics from archived timestamped logs."""
import csv,gzip,hashlib,json
from collections import Counter
from statistics import median
from evaluate import OUT,REG,ARMS,read,key

def obj(p):return json.loads(gzip.decompress(p.read_bytes()))
def log(p):
    if not p.exists():return []
    return [json.loads(b) for b in gzip.decompress(p.read_bytes()).splitlines(keepends=True) if b.endswith(b"}\n")]
def main():
    cells={key(r):r for r in read("cells")}
    steps=read("steps");targets=read("targets");hits=read("target_deliveries");snaps=read("snapshots")
    endpts={};verified=0;certs=0
    for o in REG:
        c=o["id"];folder=OUT/"physical"/c
        idx=json.loads((folder/"index.json").read_bytes())["plans"];seen=set()
        for arm in ARMS:
            for i in (1,2,3):
                k=c,arm,i
                if k not in cells:continue
                row=cells[k];d=OUT/"audit"/c/f"r{i}-{arm}";rc=obj(d/"receipt.json.gz")
                cap=rc["bound"];end=min(cap,rc["wall"])
                search,early,tail,pause=[log(d/(s+".jsonl.gz")) for s in ("search","early","refine","pause")]
                assert rc["core"]==int(row["core"]) and rc["rep"]==i and cap==(60 if arm=="Ch3-60" else 20)
                if search:
                    assert all(e.get("input",e.get("request_sha",o["input_sha256"]))==o["input_sha256"] for e in search)
                safe=next((e for e in search if e["event"]=="certificate" and e["point"]["status"]=="SAFE" and e["t"]<=end),None)
                split=cap-(5 if cap==60 else 3)
                cut=split if arm in ARMS[:3] and safe and safe["t"]<split else end
                if arm=="GA":
                    ga=[e for e in search if e["event"]=="begin" and e.get("task")=="ga_setup"]
                    assert not ga or (safe and safe["stage"]=="C2" and safe["t"]<=ga[0]["t"])
                    assert all(ga and ga[0]["t"]<e["t"] for e in search if e.get("stage")=="GA")
                if pause:assert arm=="Ch4" and safe and safe["t"]<=14 and pause[0]["seed"]==safe["point"]["plan"]
                events=sorted(((e["t"],e["point"]) for rows,limit in ((search,cut),(early,pause[0]["until"] if pause else 0),(tail,end)) for e in rows if e["event"]=="certificate" and e["t"]<=min(limit,end)),key=lambda v:v[0])
                ladder=[]
                for t,p in events:
                    assert p["plan"] in idx and p["bounds"][0]<=p["J"]<=p["bounds"][1]
                    seen.add(p["plan"]);certs+=1
                    if p["status"]=="SAFE":
                        assert p["peak"]<=80 and p["slack"]>=0
                        if not ladder or p["bounds"][1]<ladder[-1][1]["bounds"][0]:ladder.append((t,p))
                expected=[s for s in steps if key(s)==k]
                assert [(t,p["plan"]) for t,p in ladder]==[(float(r["t"]),r["plan"]) for r in expected]
                assert len(events)==int(row["certs"]) and (not ladder)==(row["J"]=="")
                if ladder:
                    assert float(row["first_s"])==ladder[0][0] and float(row["J"])==ladder[-1][1]["J"]
                endpts[k]=ladder
                for snap in (s for s in snaps if key(s)==k):
                    v=[p for t,p in ladder if t<=int(snap["seconds"])]
                    assert snap["plan"]==(v[-1]["plan"] if v else "")
                verified+=1
        assert set(idx)==seen
    for r in targets:
        vals=[v[-1][1]["bounds"][1] for (c,a,_),v in endpts.items() if c==r["case"] and a=="Ch3-60" and v]
        expected=median(vals) if len(vals)>=2 else None
        assert (float(r["strict"]) if r["strict"] else None)==expected
    for r in hits:
        expected=next(((t,p) for t,p in endpts.get(key(r),[]) if r["target"] and p["bounds"][1]<=float(r["target"])),None)
        assert (float(r["t"]) if r["t"] else None)==(expected[0] if expected else None)
    budget=json.loads((OUT/"budget.json").read_bytes())
    assert verified==budget["cells"] and verified+len(read("unstarted"))==324
    assert sum(int(r["cap"]) for r in cells.values())==budget["issued"]<=7920
    assert budget["cell_cpu_s"]<=budget["formal"]["cpu_s"]+.01
    assert all(sum(int(r[k]) for k in ("win","overlap","loss","Ch4_only","other_only","neither"))==36 for r in read("equal_budget"))
    (OUT/"verification.json").write_text(json.dumps(dict(verified_cells=verified,verified_certificate_deliveries=certs,verified_steps=len(steps),verified_target_records=len(hits),verified_snapshots=len(snaps),unique_physical_plans=budget["physical_plans"]),indent=2)+"\n")
if __name__=="__main__":main()

