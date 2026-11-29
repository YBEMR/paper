"""Collect post-clock evidence for all three new deadline levels using the frozen cell codec."""
import argparse
from concurrent.futures import ProcessPoolExecutor
import multiprocessing
import os
import resource
import tempfile
import time
from pathlib import Path

from deadline_data import (ARMS,BASE_TABLES,CASES,HERE,OUT,PREVIOUS,fieldnames,
                       json_out,metric_fields,previous,read_csv,read_json,registration,save_table,sha,write)
import analyze_formal
import collect_formal
import physical_archive
import stage_accounting


def timeline(raw,registered):
    receipts=[]
    for p in (raw/"formal").glob("D*/N*/r*-*/receipt.json"):
        r=read_json(p)
        assert p.parts[-4]=="D"+str(r["deadline_ms"]) and p.parts[-3]==r["case"]
        assert r["deadline_ms"] in (200,300,400) and p.parts[-2]==f"r{r['rep']}-{r['arm']}"
        receipts.append(r)
    for obj in CASES:
        subset=sorted((r for r in receipts if r["case"]==obj["id"]),key=lambda r:r["order"])
        assert all(int(r["tail_ms"])==401 for r in subset)
        assert len({r["core"] for r in subset})<=1
        assert len({r["order"] for r in subset})==len(subset)
        assert all(a["start"]+a["wall"]<=b["start"] for a,b in zip(subset,subset[1:]))
        assert all(r["input_sha256"]==registered[r["deadline_ms"],obj["id"]]["input_sha256"] for r in subset)
    return {(r["deadline_ms"],r["case"],r["arm"],r["rep"]):r for r in receipts}


def bridge(path,dest):
    dest.mkdir(parents=True,exist_ok=True)
    path.symlink_to(dest,target_is_directory=True)


def archive_flow(job):
    view,work,obj,level=job
    blocks=collect_formal.archive_flow(view,obj)
    physical=work/"physical"/obj["id"]
    n,v=physical_archive.verify_archive(physical)
    files={p.name:sha(p) for p in sorted(physical.iterdir()) if p.suffix==".tar" or p.name=="index.json"}
    json_out(physical/"verification.json",dict(deadline_ms=level,case=obj["id"],verified_plans=n,
             verified_certificate_versions=v,archive_sha256=files))
    print("archived and byte-verified",level,obj["id"],n,v,flush=True)
    return blocks


def collect_deadline(raw,level,staging,receipts,registered):
    work=staging/f"D{level}"
    work.mkdir()
    # The previous collector reads root/formal/<case>. Present the new deadline
    # subfolder as that same read-only view. Published archives never use symlinks.
    view=work/"source"
    view.mkdir()
    source=raw/"formal"/f"D{level}"
    if source.exists():
        (view/"formal").symlink_to(source,target_is_directory=True)
    bridge(work/"physical",OUT/"physical"/f"D{level}")
    bridge(work/"audit",OUT/"audit"/f"D{level}")
    collect_formal.REG=HERE/"inputs"
    analyze_formal.CASES=[registered[level,base["id"]] for base in CASES]
    collect_formal.OUT=stage_accounting.OUT=work
    previous.TABLES=work/"tables"
    datasets=[[],[],[],[],[]]
    # Each worker owns one flow's files. map retains registration order when
    # collecting resulting rows, independently of physical archive completion order.
    jobs=[(view,work,registered[level,obj["id"]],level) for obj in CASES]
    with ProcessPoolExecutor(max_workers=min(3,len(os.sched_getaffinity(0))),
                             mp_context=multiprocessing.get_context("fork")) as pool:
        for blocks in pool.map(archive_flow,jobs):
            for rows,items in zip(datasets,blocks):
                rows.extend(items)
    names=("cells","certificates","steps","snapshots","failures")
    for name,rows in zip(names,datasets):
        for r in rows:
            if name=="cells":
                receipt=receipts[level,r["case"],r["arm"],r["rep"]]
                r["deadline_order"]=receipt.get("deadline_order",receipt["order"])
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


def merge_tables(per_deadline,commit,registered):
    for name in BASE_TABLES:
        rows=[]
        for level in (200,300,400):
            source=per_deadline[level]/(name+".csv")
            for r in read_csv(source):
                if name in ("methods","flow_results"):
                    r["blocked"]=int(r["registered"])-int(r["started"])
                if name in ("cells","certificates","steps","representatives","snapshots") and r.get("peak_C"):
                    r["thermal_margin_C"]=80-float(r["peak_C"])
                if r.get("case"):
                    rc=registered[level,r["case"]]["requests"]
                    r["requests"]=rc
                    metric_fields(r,rc)
                rows.append(dict(deadline_ms=level,batch="new",
                                 source_commit=commit,**r))
        write(name,rows,("deadline_ms","batch","source_commit",*fieldnames(PREVIOUS/"results/tables"/(name+".csv"))))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("raw_root",type=Path)
    args=parser.parse_args()
    raw=args.raw_root.resolve()
    if not (raw/"formal_account.json").is_file():
        parser.error("formal unit accounts must be closed before offline collection")
    cpu,started=time.process_time(),time.perf_counter()
    children_before=resource.getrusage(resource.RUSAGE_CHILDREN)
    formal=read_json(raw/"formal_account.json")
    commit=formal["source"]
    registered=registration()
    receipts=timeline(raw,registered)
    with tempfile.TemporaryDirectory(prefix="deadline_readonly_") as tmp:
        stages={}
        for level in (200,300,400):
            stages[level]=collect_deadline(raw,level,Path(tmp),receipts,registered)
        merge_tables(stages,commit,registered)
    for pat in ("*.json","lanes/*.json","guards/**/*.json","preparation/*.json","formal/*/*.json","formal/*/*/*.json",
                "input-check-*/*.json","input-check-*/guards/**/*.json","preflight-*/*.json","preflight-*/guards/**/*.json",
                "preflight-*/admission/D*/NEUTRAL/*/receipt.json","preflight-*/admission/D*/NEUTRAL/*/stderr.log",
                "preflight-*/admission/D*/NEUTRAL/*/binding.json","preflight-*/historical/D*/NEUTRAL/*/receipt.json",
                "preflight-*/historical/D*/NEUTRAL/*/binding.json","preflight-*/historical/D*/NEUTRAL/*/stderr.log"):
        for p in raw.glob(pat):
            collect_formal.archive_file(p,OUT/"audit"/"batch"/(p.relative_to(raw).as_posix()+".gz"))
    resources=[]
    runtime=HERE/"config/deadline_runtime.json"
    if runtime.is_file():
        report=read_json(runtime)
        resources.append(dict(stage="runtime_identity",source="config/deadline_runtime.json",
                              total_cpu_s=report["comparison"]["cpu_s"],total_wall_s=report["comparison"]["wall_s"],
                              observed_cpu_lower_bound_s=report["comparison"]["cpu_s"],receipts=0,
                              passed=int(report["comparison"]["passed"]),accounting_note="outer audit process timer"))
    for stage,pattern in (("input_and_physics","input-check-*"),("neutral_admission","preflight-*")):
        for attempt in sorted(raw.glob(pattern)):
            whole=read_json(attempt/"account.json") if (attempt/"account.json").is_file() else {}
            prep=read_json(attempt/"preparation_account.json") if (attempt/"preparation_account.json").is_file() else {}
            recs=[read_json(p) for name in ("historical","admission") for p in (attempt/name).glob("**/receipt.json")]
            lower=prep.get("cpu_s",0)+sum(r["cpu_s"] for r in recs)
            resources.append(dict(stage=stage,source=attempt.name,total_cpu_s=whole.get("cpu_s"),
                             total_wall_s=whole.get("wall_s"),observed_cpu_lower_bound_s=lower,receipts=len(recs),
                             passed=int(not whole["error"]) if whole else None,accounting_note="process-tree total including preparation"))
    write("preflight_resources",resources,("stage","source","total_cpu_s","total_wall_s","observed_cpu_lower_bound_s","receipts","passed"))
    children=resource.getrusage(resource.RUSAGE_CHILDREN)
    workers_cpu=children.ru_utime+children.ru_stime-children_before.ru_utime-children_before.ru_stime
    totals=dict(started=len(receipts),registered=756,nominal_core_seconds=45360,formal=formal,
                issued_s=sum(r["bound"] for r in receipts.values()),unit_cpu_s=sum(r["cpu_s"] for r in receipts.values()),
                unit_wall_s=sum(r["wall"] for r in receipts.values()),charged_s=sum(r["charged"] for r in receipts.values()),
                preparation=read_json(raw/"preparation_account.json") if (raw/"preparation_account.json").is_file() else None,
                collection_cpu_s=time.process_time()-cpu+workers_cpu,collection_wall_s=time.perf_counter()-started)
    assert totals["issued_s"]<=45360 and totals["charged_s"]<=totals["issued_s"]
    json_out(OUT/"budget.json",totals)


if __name__=="__main__":
    main()
