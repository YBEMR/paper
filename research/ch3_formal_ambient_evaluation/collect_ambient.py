"""Collect post-clock evidence for both new environments using the frozen cell codec."""
import argparse
import csv
import gzip
import hashlib
import json
import os
import subprocess
import tempfile
import time
from collections import Counter
from pathlib import Path

from ambient_data import (ARMS,BASE_TABLES,CASES,HERE,OLD,OUT,PREVIOUS,TABLES,case_at,
                          eligible35,fieldnames,json_out,previous,read_csv,read_json,save_table,sha,write)
import analyze_formal
import collect_formal
import physical_archive
import stage_accounting


def historical_manifest():
    repo=HERE.parents[1]
    manifest_rel=(PREVIOUS/"SHA256SUMS").relative_to(repo).as_posix()
    raw=subprocess.check_output(["git","-C",str(repo),"show",OLD+":"+manifest_rel])
    expected={rel:d for d,rel in (line.split("  ",1) for line in raw.decode().splitlines())}
    records=[]
    for rel,digest in expected.items():
        included=(rel.startswith(("results/tables/","results/audit/","results/physical/","config/","inputs/"))
                  or rel in ("results/verification.json","results/budget.json","PROTOCOL.md"))
        if not included:
            continue
        path=PREVIOUS/rel
        actual=sha(path)
        assert actual==digest, (rel,actual,digest)
        records.append(dict(source_commit=OLD,source_relative_path=rel,bytes=path.stat().st_size,sha256=digest))
    source=read_json(PREVIOUS/"results/verification.json")
    assert source["passed"] and source["verified_cells"]==252 and source["checked_snapshots"]==1260
    save_table(HERE/"inputs/reuse35_manifest.csv",records,("source_commit","source_relative_path","bytes","sha256"))
    return dict(source_commit=OLD,source_manifest_sha256=hashlib.sha256(raw).hexdigest(),file_count=len(records),
                file_bytes=sum(r["bytes"] for r in records),source_validation=source,reuse_in_comparisons=eligible35())


def timeline(raw):
    receipts=[]
    for p in (raw/"formal").glob("T*/N*/r*-*/receipt.json"):
        r=read_json(p)
        assert p.parts[-4]=="T"+str(r["ambient"]) and p.parts[-3]==r["case"]
        assert r["ambient"] in (25,45) and p.parts[-2]==f"r{r['rep']}-{r['arm']}"
        receipts.append(r)
    for obj in CASES:
        subset=sorted((r for r in receipts if r["case"]==obj["id"]),key=lambda r:r["order"])
        assert len({r["core"] for r in subset})<=1
        assert len({r["order"] for r in subset})==len(subset)
        assert all(a["start"]+a["wall"]<=b["start"] for a,b in zip(subset,subset[1:]))
        assert all(r["input_sha256"]==obj["input_sha256"] for r in subset)
    return {(r["ambient"],r["case"],r["arm"],r["rep"]):r for r in receipts}


def bridge(path,dest):
    dest.mkdir(parents=True,exist_ok=True)
    path.symlink_to(dest,target_is_directory=True)


def collect_temperature(raw,temp,staging,receipts,initial):
    work=staging/f"T{temp}"
    work.mkdir()
    # The previous collector reads root/formal/<case>. Present the new temperature
    # subfolder as that same read-only view. Published archives never use symlinks.
    view=work/"source"
    view.mkdir()
    registered=raw/"formal"/f"T{temp}"
    if registered.exists():
        (view/"formal").symlink_to(registered,target_is_directory=True)
    bridge(work/"physical",OUT/"physical"/f"T{temp}")
    bridge(work/"audit",OUT/"audit"/f"T{temp}")
    class AtTemperature(physical_archive.PhysicalArchive):
        def __init__(self,folder):
            super().__init__(folder)
            self.initial_C=initial
    collect_formal.PhysicalArchive=AtTemperature
    collect_formal.OUT=stage_accounting.OUT=work
    previous.TABLES=work/"tables"
    datasets=[[],[],[],[],[]]
    for obj in CASES:
        for rows,items in zip(datasets,collect_formal.archive_flow(view,case_at(obj,temp))):
            rows.extend(items)
        physical=work/"physical"/obj["id"]
        n,v=physical_archive.verify_archive(physical)
        files={p.name:sha(p) for p in sorted(physical.iterdir()) if p.suffix in (".tar",) or p.name=="index.json"}
        json_out(physical/"verification.json",dict(ambient=temp,case=obj["id"],verified_plans=n,
                 verified_certificate_versions=v,archive_sha256=files))
        print("archived and byte-verified",temp,obj["id"],n,v,flush=True)
    names=("cells","certificates","steps","snapshots","failures")
    for name,rows in zip(names,datasets):
        for r in rows:
            if name=="cells":
                receipt=receipts[temp,r["case"],r["arm"],r["rep"]]
                r["temp_order"]=receipt["temp_order"]
        previous.table(name,rows,fieldnames(PREVIOUS/"results/tables"/(name+".csv")))
    keys={(r["case"],r["arm"],r["rep"]) for r in datasets[0]}
    assert len(keys)==len(datasets[0]) and len(datasets[3])==5*len(keys)
    missing=[dict(case=obj["id"],arm=a,rep=i) for obj in CASES for a in ARMS for i in (1,2,3)
             if (obj["id"],a,i) not in keys]
    previous.table("unstarted",missing,("case","arm","rep"))
    analyze_formal.main()
    if keys:
        stage_accounting.main()
    else:
        for n in ("stage_ledger","stage_totals","failure_summary"):
            previous.table(n,[],fieldnames(PREVIOUS/"results/tables"/(n+".csv")))
    return work/"tables"


def merge_tables(per_temperature,commit):
    for name in BASE_TABLES:
        rows=[]
        for temp in (25,35,45):
            source=per_temperature[temp]/(name+".csv")
            for r in read_csv(source):
                if name in ("methods","flow_results"):
                    r["blocked"]=int(r["registered"])-int(r["started"])
                if name in ("cells","certificates","steps","representatives","snapshots") and r.get("peak_C"):
                    r["thermal_margin_C"]=80-float(r["peak_C"])
                rows.append(dict(ambient=temp,batch="historical35" if temp==35 else "new",
                                 source_commit=OLD if temp==35 else commit,**r))
        write(name,rows,("ambient","batch","source_commit",*fieldnames(PREVIOUS/"results/tables"/(name+".csv"))))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("raw_root",type=Path)
    args=parser.parse_args()
    raw=args.raw_root.resolve()
    if not (raw/"formal_account.json").is_file():
        parser.error("formal unit accounts must be closed before offline collection")
    cpu,started=time.process_time(),time.perf_counter()
    history=historical_manifest()
    formal=read_json(raw/"formal_account.json")
    commit=formal["source"]
    receipts=timeline(raw)
    phys=read_json(HERE/"config/ambient_physics.json")
    with tempfile.TemporaryDirectory(prefix="ambient_readonly_") as tmp:
        stages={35:PREVIOUS/"results/tables"}
        for temp in (25,45):
            stages[temp]=collect_temperature(raw,temp,Path(tmp),receipts,phys["temperatures"][str(temp)]["initial_C"])
        merge_tables(stages,commit)
    for pat in ("*.json","lanes/*.json","guards/**/*.json","preparation/*.json","formal/*/*.json","formal/*/*/*.json",
                "preflight-*/*.json","preflight-*/guards/**/*.json","preflight-*/admission/*/receipt.json",
                "preflight-*/admission/*/stderr.log","preflight-*/admission/T*/NEUTRAL/*/receipt.json",
                "preflight-*/admission/T*/NEUTRAL/*/stderr.log","preflight-*/admission/T*/NEUTRAL/*/binding.json"):
        for p in raw.glob(pat):
            collect_formal.archive_file(p,OUT/"audit"/"batch"/(p.relative_to(raw).as_posix()+".gz"))
    resources=[]
    for item in ("ambient_runtime","ambient_physics"):
        report=read_json(HERE/"config"/(item+".json"))
        resources.append(dict(stage=item,source="config/"+item+".json",total_cpu_s=report.get("cpu_s"),
                              total_wall_s=report.get("wall_s"),observed_cpu_lower_bound_s=report.get("cpu_s")))
    for attempt in sorted(raw.glob("preflight-*")):
        full=read_json(attempt/"admission.json") if (attempt/"admission.json").is_file() else {}
        prep=read_json(attempt/"preparation_account.json") if (attempt/"preparation_account.json").is_file() else {}
        recs=[read_json(p) for p in (attempt/"admission").glob("**/receipt.json")]
        lower=prep.get("cpu_s",0)+sum(r["cpu_s"] for r in recs)
        resources.append(dict(stage="neutral_admission",source=attempt.name,total_cpu_s=full.get("cpu_s"),
                         total_wall_s=full.get("wall_s"),observed_cpu_lower_bound_s=lower,receipts=len(recs),
                         passed=int(bool(full.get("passed")))))
    write("preflight_resources",resources,("stage","source","total_cpu_s","total_wall_s","observed_cpu_lower_bound_s"))
    totals=dict(started=len(receipts),registered=504,nominal_core_seconds=30240,history=history,formal=formal,
                issued_s=sum(r["bound"] for r in receipts.values()),unit_cpu_s=sum(r["cpu_s"] for r in receipts.values()),
                unit_wall_s=sum(r["wall"] for r in receipts.values()),charged_s=sum(r["charged"] for r in receipts.values()),
                preparation=read_json(raw/"preparation_account.json") if (raw/"preparation_account.json").is_file() else None,
                collection_cpu_s=time.process_time()-cpu,collection_wall_s=time.perf_counter()-started)
    assert totals["issued_s"]<=30240 and totals["charged_s"]<=totals["issued_s"]
    json_out(OUT/"budget.json",totals)


if __name__=="__main__":
    main()

