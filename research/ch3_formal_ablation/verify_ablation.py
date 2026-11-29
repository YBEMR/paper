"""Rebuild physical delivery times, selections, ratios and budgets from release files."""
import gzip
import csv
import hashlib
import json
import math
from collections import Counter, defaultdict
from statistics import mean, median
from ablation_data import (ARMS, CASES, HERE, OUT, PAIRS, PARTS, PEAKS, REG, TIMES,
                           dump, file_hash, read, read_json, records, unit)
from physical_archive import verify_archive


def same(x,y):
    assert math.isclose(float(x),float(y),abs_tol=1e-9,rel_tol=0.),(x,y)


def grouped(name):
    result=defaultdict(list)
    for r in read(name):
        result[unit(r)].append(r)
    return result


def main():
    cells={unit(r):r for r in read("cells")}
    gaps={unit(r) for r in read("unstarted")}
    total={(o["id"],a,r) for o in CASES for a in ARMS for r in (1,2,3)}
    assert set(cells)|gaps==total and not set(cells)&gaps and len(cells)+len(gaps)==324
    cert,steps,snaps=map(grouped,("certificates","steps","snapshots"))
    stages={unit(r):r for r in read("stages")}
    values=defaultdict(list)
    np,nc,nlog,valid,nsteps=0,0,0,0,0
    with (HERE/"inputs/requests.csv").open(encoding="utf8",newline="") as f:
        registered={r["case"]:r for r in csv.DictReader(f)}
    assert set(registered)=={o["id"] for o in CASES}
    for obj in CASES:
        c=obj["id"]
        frozen=registered[c]
        source=REG/"inputs"/obj["input"]
        assert source.resolve()==(HERE.parents[1]/frozen["path"]).resolve()
        raw=source.read_bytes()
        assert hashlib.sha256(raw).hexdigest()==obj["input_sha256"]==frozen["sha256"]
        assert hashlib.sha1(b"blob "+str(len(raw)).encode()+b"\0"+raw).hexdigest()==frozen["blob"]
        assert obj["requests"]==int(frozen["requests"]) and obj["horizon_ticks"]==int(frozen["ticks_with_tail"])
        folder=OUT/"physical"/c
        marker=read_json(folder/"verification.json")
        assert all(file_hash(folder/n)==v for n,v in marker["archive_sha256"].items())
        # archive_flow already recreated every trace from independently opened tar blocks.
        # Re-reading from the release also supports standalone verification after transfer.
        n,v=verify_archive(folder)
        assert (n,v)==(marker["verified_plans"],marker["verified_certificate_versions"])
        np+=n
        nc+=v
        index=read_json(folder/"index.json")
        periods=[]
        for a in ARMS:
            for rep in (1,2,3):
                k=(c,a,rep)
                if k not in cells:
                    continue
                r=cells[k]
                dest=OUT/"audit"/c/f"r{rep}-{a}"
                rc=json.loads(gzip.decompress((dest/"receipt.json.gz").read_bytes()))
                assert unit(rc)==k and rc["bound"]==60 and rc["core"]==int(r["core"])
                begins=records(dest/"start.jsonl.gz")
                for b in begins:
                    if "core" in b:
                        assert b["core"]==[rc["core"]]
                bound=records(dest/"bindings.jsonl.gz")
                if rc["reason"]=="natural" or int(r["certs"]):
                    assert bound and bound[0]["arm"]==a and begins
                end=min(rc["wall"],rc["bound"])
                same(end,rc["charged"])
                periods.append((rc["order"],rc["core"],rc["start"],rc["start"]+rc["wall"],rc["rep"],rc["arm"]))
                indexed={}
                for e in cert[k]:
                    ident=e["stream"],float(e["logged_t"]),e["plan"]
                    assert ident not in indexed
                    indexed[ident]=e
                    assert e["certificate_sha256"] in index["certificates"]
                    assert e["trace_sha256"]==index["plans"][e["plan"]]["trace_sha"]
                    same(sum(float(e[n]) for n in PARTS),e["J"])
                native={}
                for stream in ("search","refine"):
                    for e in records(dest/(stream+".jsonl.gz")):
                        if e["event"]=="certificate":
                            native[stream,e["t"],e["point"]["plan"]]=e["point"]
                assert native.keys()==indexed.keys()
                deliveries=records(dest/"delivery.jsonl.gz")
                assert len(deliveries)==sum(bool(e["t"]) for e in indexed.values())
                nlog+=len(native)
                stamped=[]
                for d in deliveries:
                    ident=d["stream"],d["logged_t"],d["plan"]
                    e=native[ident]
                    same(d["t"],indexed[ident]["t"])
                    assert list(map(float,(indexed[ident]["lo"],indexed[ident]["hi"])))==e["bounds"]
                    stamped.append((d["t"],d["stream"],e))
                safe_early=any(t<min(end,55.) and stream=="search" and p["status"]=="SAFE" for t,stream,p in stamped)
                search_end=min(end,55.) if a!="No-Global-DVFS" and safe_early else end
                actual=[]
                eligible=0
                for t,stream,p in sorted(stamped,key=lambda x:x[0]):
                    if t>end or stream=="search" and t>search_end:
                        continue
                    eligible+=1
                    if p["status"]=="SAFE" and (not actual or p["bounds"][1]<actual[-1][2]["bounds"][0]):
                        actual.append((t,stream,p))
                valid+=eligible
                nsteps+=len(actual)
                assert eligible==int(r["certs"]) and bool(int(r["safe"]))==bool(actual)
                assert [(t,p["plan"]) for t,_,p in actual]==[(float(e["t"]),e["plan"]) for e in steps[k]]
                pre=next((p for _,s,p in reversed(actual) if s=="search"),{})
                assert stages[k]["pre_plan"]==pre.get("plan","")
                assert len(snaps[k])==len(TIMES)
                for s,e in zip(TIMES,snaps[k]):
                    p=next((p for t,_,p in reversed(actual) if t<=s),{})
                    assert e["plan"]==p.get("plan","") and s==int(e["seconds"])
                if actual:
                    t,_,p=actual[-1]
                    assert p["plan"]==r["plan"]==stages[k]["post_plan"]
                    same(t,r["last_s"])
                    same(actual[0][0],r["first_s"])
                    same(p["J"]*1000/obj["requests"],r["mJ_per_request"])
                    assert max(float(r[q]) for q in PEAKS)<=80 and float(r["slack_ms"])>=0
                    values[c,a].append((p["J"],*p["bounds"]))
                else:
                    assert not any(r[q] for q in ("J","plan","first_s","last_s",*PARTS))
        periods.sort()
        assert len({s[1] for s in periods})<=1
        assert all(prev[3]<=nxt[2] and prev[0]<nxt[0] for prev,nxt in zip(periods,periods[1:]))
        for seq,_,_,_,rep,arm in periods:
            pos=(seq-1)%9
            assert ARMS[((int(c[1:])-1)+3*(rep-1)+(-1 if rep==2 else 1)*pos)%9]==arm
    stats={r["mechanism"]:r for r in read("comparisons")}
    flow={(r["case"],r["arm"]):r for r in read("flow_results")}
    for k,r in flow.items():
        expected=values[k]
        assert int(r["safe"])==len(expected) and bool(int(r["reliable"]))==(len(expected)>=2)
        if expected:
            for column,vals in zip(("J","lo","hi"),zip(*expected)):
                same(median(vals),r[column])
    detail={(r["case"],r["mechanism"]):r for r in read("pairs")}
    for name,l,r in PAIRS:
        counts=Counter()
        gains=[]
        for obj in CASES:
            c=obj["id"]
            a,b=values[c,l],values[c,r]
            if len(a)>=2 and len(b)>=2:
                j,lo,hi=map(median,zip(*a))
                ref,low,high=map(median,zip(*b))
                pct=100*(ref-j)/ref
                same(detail[c,name]["saving_pct"],pct)
                gains.append(pct)
                counts["win" if hi<low else "loss" if high<lo else "overlap"]+=1
            else:
                assert not detail[c,name]["saving_pct"]
                counts["retained_only" if len(a)>=2 else "removed_only" if len(b)>=2 else "neither"]+=1
        s=stats[name]
        assert sum(counts.values())==12 and int(s["common"])==len(gains)
        for verdict,n in counts.items():
            assert int(s[verdict])==n
        for field,fn in (("mean",mean),("median",median),("min",min),("max",max)):
            if gains:
                same(fn(gains),s[field+"_saving_pct"])
            else:
                assert not s[field+"_saving_pct"]
    account=read_json(OUT/"budget.json")
    assert account["issued_s"]==len(cells)*60<=19440 and account["registered"]==324
    same(sum(float(r["cpu_s"]) for r in cells.values()),account["unit_cpu_s"])
    same(sum(float(r["charged_s"]) for r in cells.values()),account["charged_s"])
    assert len(detail)==108 and len(read("repeat_pairs"))==324 and len(flow)==108
    assert len(stages)==len(cells)
    for w in read("candidate_windows"):
        assert int(w["slots"])==int(w["duplicate"])+int(w["checked"])
        assert int(w["checked"])==int(w["timing"])+int(w["valid"])
        if int(w["beam_records"])==1:
            assert int(w["retained"])==min(int(w["width"]),int(w["pool"]))
    for l in read("stage_ledger"):
        same(l["charged_s"],sum(float(l[k]) for k in ("construct","dp","sort_retain","instance","cert_and_write",
                                                      "selection","handoff","other")))
    nominations=read("nominations")
    common_start=read("matched_starts")
    for m in nominations:
        if m["certified"]!="0":
            assert int(m["mapping_preserved"])==1
        if int(m["hot_recovered"]):
            assert m["source_status"]=="HOT" and int(m["safe_certified"])>0
    for row in common_start:
        if int(row["paired_safe_outputs"]):
            assert int(row["common_start"]) and row["seed_plan"] and row["seed_trace_sha256"]
            same(100*(float(row["removed_result_J"])-float(row["retained_result_J"]))/float(row["removed_result_J"]),
                 row["output_saving_pct"])
        else:
            assert not row["output_saving_pct"]
    dump(OUT/"verification.json",dict(passed=True,registered_cells=324,verified_cells=len(cells),unstarted=len(gaps),
        unique_physical_plans=np,certificate_byte_variants=nc,logged_certificates=nlog,
        eligible_deliveries=valid,incumbent_steps=nsteps,snapshots=len(cells)*5,flow_comparisons=len(detail),
        repeat_comparisons=324,registered_mechanism_contrasts=9,nominations=len(nominations),
        matched_initial_plans=sum(int(r["common_start"]) for r in common_start),
        paired_safe_map_outputs=sum(int(r["paired_safe_outputs"]) for r in common_start)))


if __name__=="__main__":
    main()
