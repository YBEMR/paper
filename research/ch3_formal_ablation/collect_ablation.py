"""Seal each formal stream's original evidence and recover its delivery timeline."""
import argparse
import gzip
import io
import json
import os
import shutil
import subprocess
import tempfile
from collections import Counter, defaultdict, deque
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from ablation_data import (ARMS, CASES, HERE, OUT, POINT, REG, TIMES, cutoff, digest, dump,
                           file_hash, read_json, records, write)
from collect_formal import outcome
from physical_archive import PhysicalArchive, verify_archive

FIELDS = {
    "cells": ("case","arm","rep","safe","outcome",*POINT),
    "steps": ("case","arm","rep",*POINT),
    "certificates": ("case","arm","rep","stream","status","eligible",*POINT),
    "snapshots": ("case","arm","rep","seconds",*POINT),
    "unlogged_physical": ("case","arm","rep","source","plan","status","complete"),
}


def pack_file(src, target):
    target.parent.mkdir(parents=True, exist_ok=True)
    with src.open("rb") as input_file, target.open("wb") as output_file:
        with gzip.GzipFile(filename="", mode="wb", fileobj=output_file, compresslevel=4, mtime=0) as encoded:
            shutil.copyfileobj(input_file, encoded, length=1 << 20)


def evidence_point(path):
    cert = read_json(path / "certificate.json")
    m = cert["metrics"]
    return dict(plan=cert["plan_sha256"], J=m["E_J"], bounds=m["E_bounds"], status=m["status"],
                peak=max(m["peak_hi"]), slack=m["min_deadline_slack_ms"])


def read_cell(src, obj, rc, physical, rows):
    arm, rep, case = rc["arm"], rc["rep"], obj["id"]
    meta = dict(case=case, arm=arm, rep=rep)
    search, refine = (records(src / (n + ".jsonl")) for n in ("search", "refine"))
    stamped = defaultdict(deque)
    for row in records(src / "delivery.jsonl"):
        stamped[row["stream"], row["plan"], row["logged_t"]].append(row["t"])
    events, proofs, observed_points = [], {}, {}
    for stream, lines in (("search", search), ("refine", refine)):
        for item in lines:
            assert all(item[k] == obj["input_sha256"] for k in ("input", "request_sha") if k in item)
            if item["event"] != "certificate":
                continue
            p = item["point"]
            times = stamped[stream, p["plan"], item["t"]]
            t = times.popleft() if times else None
            assert t is None or t >= item["t"] >= 0.
            stage = item.get("stage", "search/physical")
            folder = src / ("search/physical" if stream == "search" else stage) / "evidence" / obj["case"] / p["plan"]
            if folder not in proofs:
                proofs[folder] = physical.add(folder,p,obj)
                plan_rows = read_json(folder / "plan.json")["rows"]
                proofs[folder]["device_map_sha256"] = digest(bytes(r[0] for r in plan_rows))
                proofs[folder]["frequency_sha256"] = digest(bytes(r[1] for r in plan_rows))
                observed_points[folder] = p
            else:
                assert p == observed_points[folder]
            events.append(dict(**meta,stream=stream,stage=stage,rank=item.get("rank"),width=item.get("width"),
                               logged_t=item["t"],t=t,status=p["status"],plan=p["plan"],J=p["J"],
                               lo=p["bounds"][0],hi=p["bounds"][1],peak_C=p["peak"],slack_ms=p["slack"],
                               **proofs[folder]))
    assert not any(stamped.values())
    events.sort(key=lambda r:(r["t"] is None,r["logged_t"] if r["t"] is None else r["t"]))
    end, guard = min(60.,rc["wall"]), cutoff(arm,events,rc["wall"])
    ladder = []
    for e in events:
        limit = guard if e["stream"] == "search" else end
        e["eligible"] = int(e["t"] is not None and e["t"] <= limit)
        e["exclude"] = "" if e["eligible"] else ("no delivery stamp" if e["t"] is None else "past cutoff")
        if e["eligible"] and e["status"] == "SAFE" and (not ladder or e["hi"] < ladder[-1]["lo"]):
            ladder.append(e)
    rows["steps"].extend(ladder)
    rows["certificates"].extend(events)
    best = ladder[-1] if ladder else {}
    counts = Counter(e["status"] for e in events if e["eligible"])
    seen = {p.parent for p in src.glob("**/evidence/*/*/plan.json")}
    seen.update(p.parent for p in src.glob("**/evidence/*/*/certificate.json"))
    seen.update(p.parent for p in src.glob("**/evidence/*/*/trace.npz"))
    audit = OUT / "audit" / case / src.name
    for path in sorted(seen - set(proofs)):
        names = {p.name for p in path.iterdir()}
        whole = {"plan.json","certificate.json","trace.npz"} <= names and (path / "trace.npz").stat().st_size > 0
        status = None
        if whole:
            # A guard may interrupt a zip write. Retain partial files as original bytes.
            import zipfile
            whole = zipfile.is_zipfile(path / "trace.npz")
            try:
                read_json(path/"certificate.json")
                read_json(path/"plan.json")
            except (json.JSONDecodeError,UnicodeDecodeError):
                whole=False
        if whole:
            p = evidence_point(path)
            physical.add(path,p,obj)
            status = p["status"]
        else:
            for f in path.iterdir():
                if f.is_file():
                    pack_file(f, audit / (f.relative_to(src).as_posix() + ".gz"))
        rows["unlogged_physical"].append(dict(**meta,source=path.relative_to(src).as_posix(),plan=path.name,
                                              status=status,complete=int(whole)))
    for p in src.rglob("*"):
        rel = p.relative_to(src)
        if p.is_file() and "evidence" not in rel.parts:
            pack_file(p, audit / (rel.as_posix() + ".gz"))
    rows["cells"].append(dict(**meta,order=rc["order"],core=rc["core"],cap=rc["bound"],wall_s=rc["wall"],
        cpu_s=rc["cpu_s"],charged_s=rc["charged"],stop=rc["reason"],outcome=outcome(search,rc,events,best),
        safe=int(bool(best)),first_s=ladder[0]["t"] if ladder else None,last_s=best.get("t"),final_s=best.get("t"),
        search_cutoff_s=guard,certs=sum(counts.values()),safe_certs=counts["SAFE"],hot_certs=counts["HOT"],
        max_thermal_excess_C=max((e["thermal_excess_C"] for e in events if e["eligible"]),default=None),
        status_counts=json.dumps(counts,sort_keys=True),excluded_late=len(events)-sum(counts.values()),
        mJ_per_request=1000*best["J"]/obj["requests"] if best else None,
        thermal_margin_C=80-best["peak_C"] if best else None,**{k:best.get(k) for k in POINT if k!="t"}))
    for sec in TIMES:
        p = next((e for e in reversed(ladder) if e["t"] <= sec),{})
        rows["snapshots"].append(dict(**meta,seconds=sec,**{k:p.get(k) for k in POINT}))


def archive_flow(job):
    raw, cache, obj, source = job
    code = obj["id"]
    physical_folder = OUT / "physical" / code
    marker = physical_folder / "verification.json"
    result = cache / (code + ".json.gz")
    if marker.is_file() and result.is_file():
        verified = read_json(marker)
        if verified["source"] == source and verified["row_cache_sha256"] == file_hash(result):
            assert all(file_hash(physical_folder/k)==v for k,v in verified["archive_sha256"].items())
            return code
    assert file_hash(REG / "inputs" / obj["input"]) == obj["input_sha256"]
    physical = PhysicalArchive(physical_folder)
    assert physical.initial_C == read_json(HERE/"config/ablation_runtime.json")["runtime"]["initial_C"]
    rows = {name: [] for name in FIELDS}
    files = sorted((raw/"formal"/code).glob("*/receipt.json"),key=lambda p:read_json(p)["order"])
    prev, cores, orders = 0.,set(),set()
    for file in files:
        r = read_json(file)
        assert r["arm"] in ARMS and r["case"] == code and r["rep"] in (1,2,3)
        assert file.parent.name == f"r{r['rep']}-{r['arm']}" and r["bound"]==60
        assert r["start"] >= prev and r["order"] not in orders
        assert r.get("input_sha256",obj["input_sha256"]) == obj["input_sha256"]
        prev = r["start"] + r["wall"]
        orders.add(r["order"])
        cores.add(r["core"])
        read_cell(file.parent,obj,r,physical,rows)
    assert len(cores) <= 1
    physical.finish()
    n,v = verify_archive(physical_folder)
    with result.open("wb") as raw_cache:
        with gzip.GzipFile(filename="",fileobj=raw_cache,mode="wb",mtime=0,compresslevel=2) as compressed:
            with io.TextIOWrapper(compressed,encoding="utf8",newline="") as f:
                json.dump(rows,f,separators=(",",":"),allow_nan=False)
    sums = {p.name:file_hash(p) for p in sorted(physical_folder.glob("part-*.tar"))}
    sums["index.json"] = file_hash(physical_folder/"index.json")
    dump(marker,dict(case=code,source=source,verified_plans=n,verified_certificate_versions=v,
                     archive_sha256=sums,row_cache_sha256=file_hash(result),started=len(files)))
    print("sealed and byte-verified",code,len(files),n,v,flush=True)
    return code


def numeric_cache(raw,source):
    override=os.environ.get("ABLATION_STATS_CACHE")
    if override:
        return Path(override)
    location=Path(tempfile.gettempdir())
    # On WSL the .vhdx and the paper workspace can share a nearly full physical
    # disk. Keep transient per-flow JSON on the Windows user's normal temp volume.
    if os.environ.get("WSL_DISTRO_NAME") and shutil.which("cmd.exe") and shutil.which("wslpath"):
        result=subprocess.run(["cmd.exe","/d","/c","echo","%TEMP%"],cwd="/mnt/c",capture_output=True)
        if result.returncode==0:
            windows_temp=result.stdout.decode(errors="replace").strip()
            mapped=subprocess.run(["wslpath","-u",windows_temp],capture_output=True,text=True)
            if mapped.returncode==0 and Path(mapped.stdout.strip()).is_dir():
                location=Path(mapped.stdout.strip())
    token=digest((str(raw.resolve())+":"+str(source)).encode())[:16]
    return location/("ch3-ablation-numerics-"+token)


def collect(raw, workers):
    account=read_json(raw/"formal_account.json")
    cache=numeric_cache(raw,account.get("source"))
    cache.mkdir(exist_ok=True,parents=True)
    merged={name:[] for name in FIELDS}
    jobs=[(raw,cache,obj,account.get("source")) for obj in CASES]
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for code in pool.map(archive_flow,jobs):
            with gzip.open(cache/(code+".json.gz"),"rt",encoding="utf8") as f:
                for name, rows in json.load(f).items():
                    merged[name].extend(rows)
    for name,rows in merged.items():
        write(name,rows,FIELDS[name])
    keys={(c["case"],c["arm"],c["rep"]) for c in merged["cells"]}
    missing=[dict(case=o["id"],arm=a,rep=i,reason=account.get("errors",{}).get(str(j),"no execution receipt"))
             for j,o in enumerate(CASES) for a in ARMS for i in (1,2,3)
             if (o["id"],a,i) not in keys]
    write("unstarted",missing,("case","arm","rep","reason"))
    assert len(keys)==len(merged["cells"]) and len(keys)+len(missing)==324
    for pattern in ("*.json","guards/**/*.json","lanes/*.json","preparation/*.json","formal/*/*.json",
                    "preflight-*/*.json","preflight-*/guards/**/*.json","preflight-*/admission/*/receipt.json",
                    "preflight-*/admission/*/*.log","preflight-*/admission/*/*.jsonl",
                    "preflight-*/admission/*/map*/events.jsonl"):
        for p in sorted(raw.glob(pattern)):
            pack_file(p,OUT/"audit"/"batch"/(p.relative_to(raw).as_posix()+".gz"))
    for p in sorted((raw/"supervision").rglob("*")):
        if p.is_file():
            pack_file(p,OUT/"audit"/"batch"/(p.relative_to(raw).as_posix()+".gz"))


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("raw",type=Path)
    parser.add_argument("--workers",type=int,default=3)
    args=parser.parse_args()
    if not (args.raw/"formal_account.json").is_file():
        parser.error("formal cohort is still open")
    collect(args.raw,args.workers)
