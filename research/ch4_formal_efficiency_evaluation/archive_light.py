"""Validate every delivery and retain only the evidence needed for the published comparisons."""
from collections import Counter, defaultdict
from hashlib import sha256
import gzip
import io
import json
import os
from pathlib import Path
import shutil
import tarfile
import time

import numpy as np
from formal_data import PARTS, REG, dump, records, read_json

HERE=Path(__file__).resolve().parent
OUT=HERE/"results"
PLOTS={"N02","N08","N10","N12"}
CHAPTERS={"Ch4","Ch3-20","Ch3-60"}
ARMS=("Ch4","Ch3-20","Ch3-60","Zhou-P1","Li-P1","GA","C2","ZQ","LQ")
BANDS=("init","construct_score","certify_write","early_refine","tail_refine","baseline","other")
FILES=("cells","certificates","steps","snapshots","stage_ledger","unstarted")


def digest(raw):
    return sha256(raw).hexdigest()


def add(tar,name,raw):
    entry=tarfile.TarInfo(name)
    entry.size=len(raw)
    tar.addfile(entry,io.BytesIO(raw))


def checked(folder,p,obj):
    plan=(folder/"plan.json").read_bytes()
    cert=(folder/"certificate.json").read_bytes()
    doc=json.loads(cert)
    v=doc["metrics"]
    assert digest(plan.strip())==doc["plan_sha256"]==p["plan"]
    assert len(json.loads(plan)["rows"])==3*obj["requests"]
    assert (v["status"],v["E_J"],v["E_bounds"],max(v["peak_hi"]),v["min_deadline_slack_ms"])==(
        p["status"],p["J"],p["bounds"],p["peak"],p["slack"])
    t=(folder/"trace.npz").read_bytes()
    with np.load(io.BytesIO(t),allow_pickle=False) as npz:
        tr=npz["events"]
    assert tr.shape[1]==31 and tr[0,0]==0 and tr[-1,1]==obj["horizon_ticks"]
    assert np.isfinite(tr).all() and np.all(tr[:,1]>tr[:,0]) and np.array_equal(tr[1:,0],tr[:-1,1])
    actual=tr[:,26:30].sum()+v["external_J"]
    assert np.array_equal(tr[:-1,18:22],tr[1:,14:18]) and v["E_bounds"][0]<=actual<=v["E_bounds"][1]
    assert abs(sum(v[k] for k in PARTS)-v["E_J"])<1e-8
    if v["status"]=="SAFE":
        assert p["peak"]<=80 and p["slack"]>=0
    return plan,cert,t,digest(tr.tobytes())


def stage_ledger(streams,pause,end,search_end):
    spans=[]
    role={"instance":"init","construct":"construct_score","search_cert":"certify_write",
          "dp_cert":"certify_write","ga_setup":"baseline","ga_search":"baseline","optimization":"baseline"}
    for stream,stop in (("search",search_end),("early",min(end,pause[0]["until"]) if pause else 0),("refine",end)):
        active={}
        for e in streams[stream]:
            t=e["t"]
            if t>stop:break
            task=e.get("task")
            if e["event"]=="begin" and task in role: active[task]=t
            if e["event"]=="certificate" and "search_cert" in active:
                spans.append((active.pop("search_cert"),t,"certify_write"))
            if e["event"]=="end" and task in active:
                spans.append((active.pop(task),t,role[task]))
        spans.extend((t,stop,role[k]) for k,t in active.items())
    if pause:
        a=pause[0]["start_s"]
        b=min(end,pause[-1]["t"] if len(pause)>1 else pause[0]["until"])
        spans.append((a,b,"early_refine"))
    if streams["refine"]:
        spans.append((streams["refine"][0]["t"],end,"tail_refine"))
    times=dict.fromkeys(BANDS,0.)
    # Nested physical certification is counted once, then the residual parent stage.
    priority=("certify_write","early_refine","tail_refine","init","construct_score","baseline","other")
    points=sorted({0.,end,*(t for a,b,_ in spans for t in (a,b) if 0<=t<=end)})
    for a,b in zip(points,points[1:]):
        m=(a+b)/2
        k=next((k for k in priority if any(s<=m<t and role==k for s,t,role in spans)),"other")
        times[k]+=b-a
    assert abs(sum(times.values())-end)<1e-7
    return times


def collect_case(base,obj):
    out=dict.fromkeys(FILES)
    for k in out:out[k]=[]
    code=obj["id"]
    assert digest((REG/"inputs"/obj["input"]).read_bytes())==obj["input_sha256"]
    evidence=OUT/"evidence"/(code+".tar.gz")
    evidence.parent.mkdir(parents=True,exist_ok=True)
    audit=OUT/"audit"/code
    audit.mkdir(parents=True,exist_ok=True)
    packed={}
    failed_saved=set()
    seen=set()
    with tarfile.open(evidence,"x:gz",compresslevel=5) as tar:
        for path in sorted((base/code).glob("*/receipt.json"),key=lambda p:read_json(p)["order"]):
            rc=read_json(path)
            arm=rc["arm"];rep=rc["rep"];dest=path.parent
            meta=dict(case=code,arm=arm,rep=rep)
            assert rc["case"]==code and (arm,rep) not in seen
            seen.add((arm,rep))
            out_end=min(rc["wall"],rc["bound"])
            streams={s:records(dest/(s+".jsonl")) for s in ("search","early","refine")}
            pause=records(dest/"pause.jsonl")
            stamps={(r["stream"],r["plan"],r["logged_t"]):r["t"] for r in records(dest/"delivery.jsonl")}
            first=next((stamps[s,e["point"]["plan"],e["t"]] for s,lines in streams.items() if s=="search"
                        for e in lines if e["event"]=="certificate" and e["point"]["status"]=="SAFE"
                        and (s,e["point"]["plan"],e["t"]) in stamps
                        and stamps[s,e["point"]["plan"],e["t"]]<=out_end),None)
            split=rc["bound"]-(5 if arm=="Ch3-60" else 3)
            cutoff=split if arm in CHAPTERS and first is not None and first<split else out_end
            ended={"search":cutoff,"early":min(out_end,pause[0]["until"]) if pause else 0,"refine":out_end}
            lines=[]
            for s,events in streams.items():
                for e in events:
                    assert all(e[k]==obj["input_sha256"] for k in ("request_sha","input") if k in e)
                    if e["event"]!="certificate":continue
                    p=e["point"];t=stamps.pop((s,p["plan"],e["t"]),None)
                    if t is not None:assert t>=e["t"]
                    lines.append((t,s,e,p))
            assert not stamps
            ladder=[]
            counts=Counter()
            for t,s,e,p in sorted(lines,key=lambda r:(r[0] is None,r[0] if r[0] is not None else r[2]["t"])):
                key=p["plan"]
                stage=e.get("stage","search")
                folder=dest/("search/physical" if s=="search" else stage)/"evidence"/obj["case"]/key
                plan,cert,trace,tr_sha=checked(folder,p,obj)
                eligible=t is not None and t<=ended[s]
                cs=digest(cert)
                row=dict(**meta,t=t,logged_t=e["t"],stream=s,stage=stage,plan=key,J=p["J"],
                    lo=p["bounds"][0],hi=p["bounds"][1],status=p["status"],peak_C=p["peak"],
                    slack_ms=p["slack"],eligible=int(eligible),trace_sha256=tr_sha,certificate_sha256=cs)
                out["certificates"].append(row)
                if eligible:counts[p["status"]]+=1
                improving=eligible and p["status"]=="SAFE" and (not ladder or row["hi"]<ladder[-1]["lo"])
                witness=(arm,p["status"]) not in failed_saved and eligible and p["status"]!="SAFE"
                if improving or witness:
                    for n,raw in ((f"plans/{key}.json",plan),(f"certificates/{cs}.json",cert)):
                        if n not in packed:
                            add(tar,n,raw)
                            packed[n]=digest(raw)
                    if code in PLOTS and improving:
                        name=f"traces/{key}.npz"
                        if name not in packed:
                            add(tar,name,trace)
                            packed[name]=digest(trace)
                if witness:failed_saved.add((arm,p["status"]))
                if improving:ladder.append(row)
            out["steps"].extend(ladder)
            best=ladder[-1] if ladder else {}
            if best:reason="SAFE"
            elif counts:reason="/".join(sorted(counts))
            elif rc["reason"]=="wall":reason="no complete delivery before time limit"
            else:reason=rc["reason"] if rc["reason"]!="natural" else "no legal terminal schedule"
            out["cells"].append(dict(**meta,safe=int(bool(best)),outcome=reason,
                first_s=ladder[0]["t"] if ladder else None,last_s=best.get("t"),stop=rc["reason"],
                **{k:rc[k] for k in ("bound","wall","charged","cpu_s","core","order")},
                **{k:best.get(k) for k in ("plan","J","lo","hi","peak_C","slack_ms","stage")}))
            cut=(5,10,15,20,30,60) if rc["bound"]==60 else (5,10,15,20)
            for sec in cut:
                row=next((r for r in reversed(ladder) if r["t"]<=sec),{})
                out["snapshots"].append(dict(**meta,seconds=sec,J=row.get("J"),plan=row.get("plan")))
            durations=stage_ledger(streams,pause,out_end,cutoff)
            out["stage_ledger"].append(dict(**meta,wall_s=out_end,early_invoked=bool(pause),
                resumed=bool(pause and pause[-1]["event"]=="resume"),**durations))
            receipt=dict(receipt=rc,pause=pause,
                refine=[e for e in streams["refine"] if e["event"] in ("map_start","map_end")],
                stderr=(dest/"stderr.log").read_text(errors="replace")[-4000:])
            dump(audit/(dest.name+".json"),receipt)
        add(tar,"index.json",json.dumps(packed,sort_keys=True).encode())
    with tarfile.open(evidence,"r:gz") as tar:
        reread={m.name:digest(tar.extractfile(m).read()) for m in tar if m.name!="index.json"}
    assert reread==packed
    out["unstarted"]=[dict(case=code,arm=a,rep=r,reason="disk reserve within wave")
                      for a in ARMS for r in (1,2,3) if (a,r) not in seen]
    dump(OUT/"audit"/(code+".json"),out)
    return evidence


def archive_wave(base,cases,initial_free,runtime):
    ROOT=Path(os.environ["WARM_ROOT"]).resolve()
    MOUNT=Path("/mnt/f")
    bytes_used=lambda path:sum(x.stat().st_blocks*512 for x in path.rglob("*") if x.is_file())
    t=time.perf_counter();cpu=time.process_time()
    assert base.resolve().parent==ROOT.resolve()/"issued" and base.name.startswith("wave-")
    raw=bytes_used(base)
    hard_free=shutil.disk_usage(MOUNT).free
    for case in cases:collect_case(base,case)
    kept=[OUT/"evidence"/(o["id"]+".tar.gz") for o in cases]
    audited=[OUT/"audit"/(o["id"]+".json") for o in cases]
    verified={p.relative_to(OUT).as_posix():digest(p.read_bytes()) for p in (*kept,*audited)}
    for p in audited: assert read_json(p)["cells"] or read_json(p)["unstarted"]
    for o in cases:
        path=OUT/"audit"/o["id"]
        for receipt in (base/o["id"]).glob("*/receipt.json"):
            assert read_json(receipt)==read_json(path/(receipt.parent.name+".json"))["receipt"]
    ledger=dict(wave=base.name,cases=[o["id"] for o in cases],raw_allocated_bytes=raw,
        free_at_start_bytes=initial_free,free_before_archive_bytes=hard_free,
        archive_sha256=verified,archive_cpu_s=time.process_time()-cpu,archive_wall_s=time.perf_counter()-t,**runtime)
    marker=OUT/"audit"/(base.name+".json")
    dump(marker,ledger)
    assert all(digest((OUT/k).read_bytes())==h for k,h in read_json(marker)["archive_sha256"].items())
    shutil.rmtree(base)
    ledger.update(cleaned_raw_bytes=raw,free_after_cleanup_bytes=shutil.disk_usage(MOUNT).free)
    dump(marker,ledger)
    print("verified, archived and cleaned",ledger["wave"],ledger["cases"],flush=True)
    return ledger


def finish(ledger,remaining,reason,source,preparation):
    from formal_data import table
    import formal_data
    formal_data.TABLES=OUT/"tables"
    merged={k:[] for k in FILES}
    for wave in ledger:
        for c in wave["cases"]:
            rows=read_json(OUT/"audit"/(c+".json"))
            for k in merged:merged[k].extend(rows[k])
    merged["unstarted"].extend(dict(case=o["id"],arm=a,rep=r,reason=reason)
        for o in remaining for a in ARMS for r in (1,2,3))
    assert len(merged["cells"])+len(merged["unstarted"])==324
    for k,rows in merged.items():table(k,rows,("case","arm","rep","reason"))
    total=sum(p.stat().st_size for p in OUT.rglob("*") if p.is_file())
    dump(OUT/"storage_ledger.json",dict(waves=ledger,nominal_core_seconds=7920,registered=324,
        started=len(merged["cells"]),unstarted=len(merged["unstarted"]),source=source,
        preparation_cpu_s=preparation,archive_bytes_before_figures=total,
        raw_peak_bytes=max((r["raw_allocated_bytes"] for r in ledger),default=0),
        cleaned_raw_bytes=sum(r["cleaned_raw_bytes"] for r in ledger)))
