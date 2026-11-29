"""Collect post-clock evidence for both new arrival-rate levels using the frozen cell codec."""
import argparse
from concurrent.futures import ProcessPoolExecutor
import hashlib
import multiprocessing
import os
import resource
import subprocess
import tempfile
import time
from pathlib import Path

from load_data import (ARMS,BASE_TABLES,CASES,HERE,OLD,OUT,PREVIOUS,eligible100,fieldnames,
                       json_out,metric_fields,previous,read_csv,read_json,registration,save_table,sha,write)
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
    save_table(HERE/"inputs/reuse100_manifest.csv",records,("source_commit","source_relative_path","bytes","sha256"))
    return dict(source_commit=OLD,source_manifest_sha256=hashlib.sha256(raw).hexdigest(),file_count=len(records),
                file_bytes=sum(r["bytes"] for r in records),source_validation=source,reuse_in_comparisons=eligible100())


def timeline(raw,registered):
    receipts=[]
    for p in (raw/"formal").glob("L*/N*/r*-*/receipt.json"):
        r=read_json(p)
        assert p.parts[-4]=="L"+str(r["load_pct"]) and p.parts[-3]==r["case"]
        assert r["load_pct"] in (80,120) and p.parts[-2]==f"r{r['rep']}-{r['arm']}"
        receipts.append(r)
    for obj in CASES:
        subset=sorted((r for r in receipts if r["case"]==obj["id"]),key=lambda r:r["order"])
        assert len({r["core"] for r in subset})<=1
        assert len({r["order"] for r in subset})==len(subset)
        assert all(a["start"]+a["wall"]<=b["start"] for a,b in zip(subset,subset[1:]))
        assert all(r["input_sha256"]==registered[r["load_pct"],obj["id"]]["input_sha256"] for r in subset)
    return {(r["load_pct"],r["case"],r["arm"],r["rep"]):r for r in receipts}


def bridge(path,dest):
    dest.mkdir(parents=True,exist_ok=True)
    path.symlink_to(dest,target_is_directory=True)


def archive_flow(job):
    view,work,obj,pct=job
    blocks=collect_formal.archive_flow(view,obj)
    physical=work/"physical"/obj["id"]
    n,v=physical_archive.verify_archive(physical)
    files={p.name:sha(p) for p in sorted(physical.iterdir()) if p.suffix==".tar" or p.name=="index.json"}
    json_out(physical/"verification.json",dict(load_pct=pct,case=obj["id"],verified_plans=n,
             verified_certificate_versions=v,archive_sha256=files))
    print("archived and byte-verified",pct,obj["id"],n,v,flush=True)
    return blocks


def collect_load(raw,pct,staging,receipts,registered):
    work=staging/f"L{pct}"
    work.mkdir()
    # The previous collector reads root/formal/<case>. Present the new load
    # subfolder as that same read-only view. Published archives never use symlinks.
    view=work/"source"
    view.mkdir()
    source=raw/"formal"/f"L{pct}"
    if source.exists():
        (view/"formal").symlink_to(source,target_is_directory=True)
    bridge(work/"physical",OUT/"physical"/f"L{pct}")
    bridge(work/"audit",OUT/"audit"/f"L{pct}")
    collect_formal.REG=HERE/"inputs"
    analyze_formal.CASES=[registered[pct,base["id"]] for base in CASES]
    collect_formal.OUT=stage_accounting.OUT=work
    previous.TABLES=work/"tables"
    datasets=[[],[],[],[],[]]
    # Each worker owns one flow's files. map retains registration order when
    # collecting resulting rows, independently of physical archive completion order.
    jobs=[(view,work,registered[pct,obj["id"]],pct) for obj in CASES]
    with ProcessPoolExecutor(max_workers=min(3,len(os.sched_getaffinity(0))),
                             mp_context=multiprocessing.get_context("fork")) as pool:
        for blocks in pool.map(archive_flow,jobs):
            for rows,items in zip(datasets,blocks):
                rows.extend(items)
    names=("cells","certificates","steps","snapshots","failures")
    for name,rows in zip(names,datasets):
        for r in rows:
            if name=="cells":
                receipt=receipts[pct,r["case"],r["arm"],r["rep"]]
                r["load_order"]=receipt["load_order"]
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


def merge_tables(per_load,commit,registered):
    for name in BASE_TABLES:
        rows=[]
        for pct in (80,100,120):
            source=per_load[pct]/(name+".csv")
            for r in read_csv(source):
                if name in ("methods","flow_results"):
                    r["blocked"]=int(r["registered"])-int(r["started"])
                if name in ("cells","certificates","steps","representatives","snapshots") and r.get("peak_C"):
                    r["thermal_margin_C"]=80-float(r["peak_C"])
                if r.get("case"):
                    rc=registered[pct,r["case"]]["requests"]
                    r["requests"]=rc
                    metric_fields(r,rc)
                rows.append(dict(load_pct=pct,batch="historical100" if pct==100 else "new",
                                 source_commit=OLD if pct==100 else commit,**r))
        write(name,rows,("load_pct","batch","source_commit",*fieldnames(PREVIOUS/"results/tables"/(name+".csv"))))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("raw_root",type=Path)
    args=parser.parse_args()
    raw=args.raw_root.resolve()
    if not (raw/"formal_account.json").is_file():
        parser.error("formal unit accounts must be closed before offline collection")
    cpu,started=time.process_time(),time.perf_counter()
    children_before=resource.getrusage(resource.RUSAGE_CHILDREN)
    history=historical_manifest()
    formal=read_json(raw/"formal_account.json")
    commit=formal["source"]
    registered=registration()
    receipts=timeline(raw,registered)
    with tempfile.TemporaryDirectory(prefix="load_readonly_") as tmp:
        stages={100:PREVIOUS/"results/tables"}
        for pct in (80,120):
            stages[pct]=collect_load(raw,pct,Path(tmp),receipts,registered)
        merge_tables(stages,commit,registered)
    for pat in ("*.json","lanes/*.json","guards/**/*.json","preparation/*.json","formal/*/*.json","formal/*/*/*.json",
                "input-check-*/*.json","input-check-*/guards/**/*.json",
                "preflight-*/*.json","preflight-*/guards/**/*.json","preflight-*/admission/*/receipt.json",
                "preflight-*/admission/*/stderr.log","preflight-*/admission/L*/NEUTRAL/*/receipt.json",
                "preflight-*/admission/L*/NEUTRAL/*/stderr.log","preflight-*/admission/L*/NEUTRAL/*/binding.json"):
        for p in raw.glob(pat):
            collect_formal.archive_file(p,OUT/"audit"/"batch"/(p.relative_to(raw).as_posix()+".gz"))
    resources=[]
    for item in ("load_runtime","load_prior_input_check","load_input_gate","load_physics"):
        if not (HERE/"config"/(item+".json")).is_file():
            continue
        report=read_json(HERE/"config"/(item+".json"))
        resources.append(dict(stage=item,source="config/"+item+".json",total_cpu_s=report.get("cpu_s"),
                              total_wall_s=report.get("wall_s"),observed_cpu_lower_bound_s=report.get("cpu_s"),
                              accounting_note="after admission timer; separately metered" if item=="load_physics" else "separate process"))
    for attempt in sorted(raw.glob("preflight-*")):
        full=read_json(attempt/"admission.json") if (attempt/"admission.json").is_file() else {}
        prep=read_json(attempt/"preparation_account.json") if (attempt/"preparation_account.json").is_file() else {}
        recs=[read_json(p) for p in (attempt/"admission").glob("**/receipt.json")]
        lower=prep.get("cpu_s",0)+sum(r["cpu_s"] for r in recs)
        resources.append(dict(stage="neutral_admission",source=attempt.name,total_cpu_s=full.get("cpu_s"),
                         total_wall_s=full.get("wall_s"),observed_cpu_lower_bound_s=lower,receipts=len(recs),
                         passed=int(bool(full.get("passed")))))
    write("preflight_resources",resources,("stage","source","total_cpu_s","total_wall_s","observed_cpu_lower_bound_s"))
    children=resource.getrusage(resource.RUSAGE_CHILDREN)
    workers_cpu=children.ru_utime+children.ru_stime-children_before.ru_utime-children_before.ru_stime
    totals=dict(started=len(receipts),registered=504,nominal_core_seconds=30240,history=history,formal=formal,
                issued_s=sum(r["bound"] for r in receipts.values()),unit_cpu_s=sum(r["cpu_s"] for r in receipts.values()),
                unit_wall_s=sum(r["wall"] for r in receipts.values()),charged_s=sum(r["charged"] for r in receipts.values()),
                preparation=read_json(raw/"preparation_account.json") if (raw/"preparation_account.json").is_file() else None,
                collection_cpu_s=time.process_time()-cpu+workers_cpu,collection_wall_s=time.perf_counter()-started)
    assert totals["issued_s"]<=30240 and totals["charged_s"]<=totals["issued_s"]
    json_out(OUT/"budget.json",totals)


if __name__=="__main__":
    main()
