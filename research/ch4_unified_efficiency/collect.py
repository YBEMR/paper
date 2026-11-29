"""Verify online certificates against source bytes, then losslessly pack each flow."""
import inspect
import json
import os
import sys
import time
from pathlib import Path
from collections import Counter
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/"ch4_quota_transfer"))
import archive as a
ROOT=Path(os.environ["WARM_ROOT"])
REG=HERE.parent/"ch4_independent_final/registration"
OUT=a.OUT=HERE/"results"
# Native list-scheduling certificates lack the optional kernel timer.
source=inspect.getsource(a.Physical)
assert source.count('d.pop("cert_s")')==1
ns=dict(a.__dict__)
exec(source.replace('d.pop("cert_s")','d.pop("cert_s",None)'),ns)
Physical=ns["Physical"]
ARMS=("Ch4","Ch3-20","Ch3-60","Zhou-P1","Li-P1","GA","C2","ZQ","LQ")

def logs(path):
    if not path.is_file():return []
    return [json.loads(line) for line in path.read_bytes().splitlines(keepends=True) if line.endswith(b"}\n")]

def keep_file(p,dest):
    if p.is_file():a.zipped(p,dest)

def classify(events,rc,statuses,steps):
    if steps:return "SAFE"
    if rc["reason"] in ("fault","cpu_guard"):return rc["reason"]
    natural=next((e.get("result",{}) for e in reversed(events) if e["event"]=="natural"),{})
    if natural.get("final_status")=="NO_CONSTRUCTION":
        return "quota pool empty" if natural.get("missing_stages")==None else "task timing construction failed"
    if events and events[-1].get("task")=="search_cert" and events[-1]["event"]=="begin":return "certificate deadline"
    if statuses:return "HOT delivered; no SAFE"
    return "construction unfinished at deadline" if rc["reason"]=="wall" else "no legal terminal delivered"

def collect_flow(obj):
    case=obj["id"]
    assert a.sha((REG/"inputs"/obj["input"]).read_bytes())==obj["input_sha256"]
    direct=ROOT/"formal"/case
    physical=Physical(OUT/"physical"/case)
    rows=[];deliveries=[];steps=[];snapshots=[]
    core=None;last_end=0.
    for fn in sorted(direct.glob("*/receipt.json"),key=lambda p:a.read(p)["order"]):
        d=fn.parent;r=a.read(fn);arm=r["arm"];cap=r["bound"];end=min(cap,r["wall"])
        meta=dict(case=case,arm=arm,rep=r["rep"])
        assert r["start"]>=last_end and (core is None or core==r["core"])
        core=r["core"];last_end=r["start"]+r["wall"]
        sc,ed,rf,pause=[logs(d/(s+".jsonl")) for s in ("search","early","refine","pause")]
        assert all(e.get("request_sha",e.get("input",obj["input_sha256"]))==obj["input_sha256"] for e in sc)
        chapter=arm in ARMS[:3]
        first=next((e["t"] for e in sc if e["event"]=="certificate" and e["point"]["status"]=="SAFE" and e["t"]<=end),None)
        split=cap-(5 if cap==60 else 3)
        cut=min(end,split) if chapter and first is not None and first<split else end
        early_until=pause[0]["until"] if pause else 0.
        events=sorted([(e["t"],stream,e) for stream,data in (("search",sc),("early",ed),("tail",rf)) for e in data if e["event"]=="certificate"],key=lambda x:x[0])
        ladder=[];states=Counter();past=0
        for t,stream,e in events:
            if t>min(end,{"search":cut,"early":early_until,"tail":end}[stream]):
                past+=1;continue
            p=e["point"];stage=e.get("stage","search/physical")
            source="search/physical" if stream=="search" else stage
            folder=d/source/"evidence"/obj["case"]/p["plan"]
            mp=physical.add(folder,p,obj)
            point=dict(**meta,t=t,stream=stream,stage=stage,plan=p["plan"],mapping=mp,J=p["J"],lo=p["bounds"][0],hi=p["bounds"][1],status=p["status"],peak_C=p["peak"],slack_ms=p["slack"])
            deliveries.append(point);states[p["status"]]+=1
            if p["status"]=="SAFE" and (not ladder or point["hi"]<ladder[-1]["lo"]):
                ladder.append(point);steps.append(point)
        best=ladder[-1] if ladder else {}
        assert not ladder or ladder[0]["t"]==first
        if arm=="GA" and first is not None:assert ladder[0]["stage"]=="C2"
        for t in ([5,10,15,20,30,60] if cap==60 else [5,10,15,20]):
            snap=next((v for v in reversed(ladder) if v["t"]<=t),{})
            snapshots.append(dict(**meta,seconds=t,**{k:snap.get(k) for k in ("J","lo","hi","plan","stage","t")}))
        timing={label:a.spans(stream,task,stop) for label,stream,task,stop in (
            ("instance_s",sc,"instance",cut),("construct_s",sc,"construct",cut),("search_cert_with_io_s",sc,"search_cert",cut),
            ("literature_optimization_s",sc,"optimization",cut),("ga_setup_s",sc,"ga_setup",cut),("ga_search_including_cert_s",sc,"ga_search",cut),
            ("early_handoff_s",ed,"handoff",min(end,early_until)),("early_cert_with_io_s",ed,"dp_cert",min(end,early_until)),
            ("tail_handoff_s",rf,"handoff",end),("selection_s",rf,"selection",end),("tail_cert_with_io_s",rf,"dp_cert",end))}
        dp=[e for p in [*d.glob("map*/events.jsonl"),d/"early/events.jsonl"] for e in logs(p) if e.get("kind")=="dp" and e["t"]<=end]
        rows.append(dict(**meta,cap=cap,core=core,order=r["order"],wall_s=r["wall"],cpu_s=r["cpu_s"],charged_s=r["charged"],stop=r["reason"],outcome=classify(sc,r,states,ladder),safe=int(bool(best)),first_s=first,last_s=best.get("t"),J=best.get("J"),lo=best.get("lo"),hi=best.get("hi"),peak_C=best.get("peak_C"),slack_ms=best.get("slack_ms"),plan=best.get("plan"),stage=best.get("stage"),certs=sum(states.values()),hot_certs=states["HOT"],excluded_late=past,completed_dp_s=sum(e["elapsed_s"] for e in dp),**timing))
        for p in [*d.glob("*.json*"),*d.glob("*.bin"),*d.glob("*.log"),*d.glob("search/run.json"),*d.glob("map*/events.jsonl"),*d.glob("early/events.jsonl"),*d.glob("search/physical/partial/*/*.json")]:
            keep_file(p,OUT/"audit"/case/d.name/(str(p.relative_to(d))+".gz"))
    physical.finish()
    return rows,deliveries,steps,snapshots

def main():
    OUT.mkdir(exist_ok=True)
    start=time.perf_counter();cpu=time.process_time()
    objs=a.read(REG/"cases.json")["cases"]
    keep_file(ROOT/"host_overlap.json",OUT/"audit"/"host_overlap.json.gz")
    if (ROOT/"host_overlap.json").is_file():
        (OUT/"host_overlap.json").write_bytes((ROOT/"host_overlap.json").read_bytes())
    neutral=Physical(OUT/"admission_physical")
    for arm in ARMS:
        d=ROOT/"admission"/arm;case="NEUTRAL_LL_T35"
        keep_file(d/"registration/inputs/test.csv",OUT/"audit"/"admission"/arm/"input.csv.gz")
        for n in ("search","early","refine"):
            for e in logs(d/(n+".jsonl")):
                if e["event"]!="certificate":continue
                p=e["point"]
                folder=d/("search/physical" if n=="search" else e["stage"])/"evidence"/case/p["plan"]
                neutral.add(folder,p,{"horizon_ticks":23010})
    neutral.finish()
    tables=[[],[],[],[]]
    for obj in objs:
        for dst,src in zip(tables,collect_flow(obj)):dst.extend(src)
        print("physical verified",obj["id"],flush=True)
    for n,rows in zip(("cells","certificates","steps","snapshots"),tables):a.table(n,rows)
    cells=tables[0];keys={(r["case"],r["arm"],r["rep"]) for r in cells}
    missing=[dict(case=o["id"],arm=arm,rep=i) for o in objs for arm in ARMS for i in (1,2,3) if (o["id"],arm,i) not in keys]
    a.table("unstarted",missing,["case","arm","rep"])
    assert len(keys)==len(cells) and len(keys)+len(missing)==324
    for p in [*ROOT.glob("guards/**/*.json"),*ROOT.glob("preparation/*.json"),*ROOT.glob("admission/*/*.json*"),*ROOT.glob("admission/*/*.log"),*ROOT.glob("*account.json"),ROOT/"admission.json",*ROOT.glob("formal/*/stop.json"),*ROOT.glob("formal/*/account.json")]:
        keep_file(p,OUT/"audit"/(str(p.relative_to(ROOT))+".gz"))
    formal=a.read(ROOT/"formal_account.json");prep=a.read(ROOT/"preparation_account.json")
    assert formal["cpu_s"]<=8400 and prep["prior"]+prep["cpu_s"]<=360
    a.dump(OUT/"budget.json",dict(formal=formal,preparation=prep,cells=len(cells),unstarted=len(missing),issued=sum(r["cap"] for r in cells),cell_cpu_s=sum(r["cpu_s"] for r in cells),charged_s=sum(r["charged_s"] for r in cells),physical_plans=sum(len(a.read(p)["plans"]) for p in (OUT/"physical").glob("*/index.json")),archive_cpu_s=time.process_time()-cpu,archive_wall_s=time.perf_counter()-start))
if __name__=="__main__":main()

