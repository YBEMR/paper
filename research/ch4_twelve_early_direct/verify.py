"""Independently check denominators, raw time cutoffs, input identity and target reconstruction."""
import gzip
import hashlib
import json
import re
from statistics import median
import subprocess
from analysis import HERE, OUT, key, read, log, write

CH3="a38630d8b9e2a025e13992203e64b760b8e33870"
FROZEN="6ca8d3b3588625aada5039b461d574457bba4651"

def git(*args):
    return subprocess.check_output(["git",*args],cwd=HERE.parents[1])

def verify():
    budget=json.loads((OUT/"budget.json").read_bytes())
    registration=json.loads((OUT/"registration.json").read_bytes())
    inputs=registration["cases"]
    for name,actual in registration["sources"].items():
        assert actual==hashlib.sha256(git("show",FROZEN+":research/ch4_early_direct_confirm/"+name)).hexdigest()
    tree=git("ls-tree","-r",CH3,"--","research/m1i_generalization/registration/inputs").decode()
    blobs={r.split("\t")[1].split("/")[-1]:r.split()[2] for r in tree.splitlines()}
    checks=[]
    for c,obj in sorted(inputs.items()):
        raw=gzip.decompress((OUT/"inputs"/(c+".csv.gz")).read_bytes())
        blob=hashlib.sha1(b"blob "+str(len(raw)).encode()+b"\0"+raw).hexdigest()
        assert blob==blobs[obj["input"]] and hashlib.sha256(raw).hexdigest()==obj["input_sha256"]
        checks.append(dict(case=c,requests=obj["requests"],windows=obj["windows"],input=obj["input"],blob=blob,sha256=obj["input_sha256"]))
    write("input_identity",checks)
    cells,certs,steps,targets,slots,mechanism=[read(n) for n in ("cells","certificates","steps","targets","mapping_slots","mechanism")]
    expected={(c,a,str(rep)) for c in inputs for a in "ABR" for rep in (1,2,3)}
    assert {key(c) for c in cells}==expected and len(cells)==108 and len(targets)==216 and len(read("paired"))==36
    assert len(steps)>=sum(int(r["safe"]) for r in cells)
    assert budget["units"]==108 and budget["summed_nominal"]==3600 and budget["formal"]["cpu_s"]<=3800 and budget["prep"]["cpu_s"]<=240
    lane_cpu=sum(r["cpu_s"] for r in budget["per_lane"].values())
    assert lane_cpu<=budget["formal"]["cpu_s"]+.01 and budget["formal"]["cpu_s"]-lane_cpu<10 and not budget["formal"]["errors"]
    indexes={case:json.loads((OUT/"physical"/case/"index.json").read_bytes())["plans"] for case in inputs}
    for case in inputs:
        group=sorted((r for r in cells if r["case"]==case),key=lambda r:int(r["order"]))
        assert len({r["core"] for r in group})==1
        assert [int(r["order"]) for r in group]==list(range(1,10))
        for rep in (1,2,3):
            idx=sum(registration["waves"],[]).index(case)
            order=["A","B"] if (idx+rep)%2 else ["B","A"]
            order.insert((idx+rep)%3,"R")
            assert [r["arm"] for r in group if r["rep"]==str(rep)]==order
    for cell in cells:
        case,arm,rep=key(cell);cap=int(cell["cap"]);split=cap-(5 if arm=="R" else 3)
        same=lambda rows:[r for r in rows if key(r)==key(cell)]
        folder=OUT/"logs"/case/f"r{rep}-{arm}-{cap}"
        receipt=json.loads(gzip.decompress((folder/"receipt.json.gz").read_bytes()))
        assert receipt["reason"]==cell["stop"] and receipt["bound"]==cap and set(log(folder,"start")[0]["core"])=={int(cell["core"])}
        ps=log(folder,"pause");sc=log(folder,"search");ed=log(folder,"early");rf=log(folder,"refine")
        assert all(e["request_sha"]==inputs[case]["input_sha256"] for e in sc if "request_sha" in e)
        first=next((e["t"] for e in sc if e["event"]=="certificate" and e["point"]["status"]=="SAFE" and e["t"]<=cap),None)
        assert bool(ps)==(arm=="B" and first is not None and first<=14)
        cutoff=split if first is not None and first<split else cap
        valid=sorted((e["t"],e.get("stage","search/physical"),e["point"]) for lg,limit in ((sc,cutoff),(ed,ps[0]["until"] if ps else 0),(rf,cap)) for e in lg if e["event"]=="certificate" and e["t"]<=limit)
        ls=same(certs)
        assert [(t,st,p["plan"]) for t,st,p in valid]==[(float(r["t"]),r["stage"],r["plan"]) for r in ls]
        best=None;changes=[]
        for t,stage,p in valid:
            assert p["plan"] in indexes[case] and p["slack"]>=0
            if p["status"]=="SAFE":
                assert p["peak"]<=80 and p["bounds"][0]<=p["J"]<=p["bounds"][1]
                if best is None or p["bounds"][1]<best["bounds"][0]:
                    best=p;changes.append((t,p["plan"]))
        assert changes==[(float(r["t"]),r["plan"]) for r in same(steps)]
        assert (cell["plan"] or None)==(best["plan"] if best else None)
        assert (float(cell["first"]) if cell["first"] else None)==first
        if not best:assert not any(cell[k] for k in ("J","hi","lo","last"))
        s=same(slots)
        assert len(s)==len({r["mapping"] for r in s})<=4 and sum(r["slot"]=="early" for r in s)==int(bool(ps))
        for target in same(targets):
            ref=median(float(c["hi"]) for c in cells if c["case"]==case and c["arm"]=="R" and c["safe"]=="1")
            threshold=ref*(1.01 if target["target"]=="tolerance" else 1)
            hit=next(((t,stage,p["plan"]) for t,stage,p in valid if p["status"]=="SAFE" and p["bounds"][1]<=threshold),None)
            assert float(target["target_upper_J"])==threshold and int(target["hit"])==int(hit is not None)
            if hit:assert hit==(float(target["first_hit_s"]),target["stage"],target["plan"])
            else:assert not any(target[k] for k in ("first_hit_s","stage","plan"))
    for group in read("cohort_targets"):
        assert sum(int(group[k]) for k in ("both","neither","only_A","only_B"))==int(group["total"])
        assert sum(int(group[k]) for k in ("B_hit_search","B_hit_early","B_hit_tail"))==int(group["B_hits"])
    assert len(mechanism)==len(cells)
    for filename in ("APPENDIX_zh.md","REPORT_zh.md"):
        doc=HERE/filename
        if doc.exists():
            links=re.findall(r'\]\(([^)]+)\)',doc.read_text(encoding="utf8"))
            assert all((HERE/k).exists() for k in links)
    print("Validated every unit, target receipt, mapping allowance and frozen input.",flush=True)
if __name__=="__main__":verify()
