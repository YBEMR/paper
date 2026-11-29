"""One offline release command, requiring that the formal supervisor has already closed."""
import argparse
from pathlib import Path
import resource
import time
from ablation_data import CASES, HERE, OUT, read, read_json, dump, write
import analyze_ablation
import appendix_ablation
import collect_ablation
import mapping_ablation
import search_ablation
import verify_ablation


def cpu():
    child=resource.getrusage(resource.RUSAGE_CHILDREN)
    return time.process_time()+child.ru_utime+child.ru_stime


def resources(raw):
    formal=read_json(raw/"formal_account.json")
    rc=read("cells")
    rows=[
        dict(stage="fixed_pool_dependency_start",source="REPRODUCE.md",passed=0,
             accounting_note="initial NumPy import failed; no complete CPU or wall receipt"),
        dict(stage="fixed_pool_common_identity_check",source="REPRODUCE.md",passed=0,
             accounting_note="incomplete neutral equality check on nominal aliases; no complete timing receipt"),
        dict(stage="fixed_pool_retention_binding_check",source="REPRODUCE.md",passed=0,
             accounting_note="incomplete retention helper resolution; no complete timing receipt"),
        dict(stage="neutral_WSL_connection",source="execution startup record",passed=0,
             accounting_note="host connection not established; no numerical call or measured receipt"),
        dict(stage="neutral_NumPy_import",source="execution startup record",passed=0,
             accounting_note="failed during import; no numerical call or measured receipt"),
        dict(stage="clustered_integer_window_count",source="verify_clustered.py / execution startup record",passed=0,
             accounting_note="initial static count assertion used 96 instead of 138 windows; no solve or timing receipt"),
    ]
    for p in sorted(raw.glob("preflight-*")):
        gate=read_json(p/"admission.json") if (p/"admission.json").is_file() else {}
        prep=read_json(p/"preparation_account.json") if (p/"preparation_account.json").is_file() else {}
        receipts=[read_json(f) for f in p.glob("admission/*/receipt.json")]
        lower=prep.get("cpu_s",0.)+sum(r["cpu_s"] for r in receipts)
        rows.append(dict(stage="neutral_admission",source=p.name,total_cpu_s=gate.get("cpu_s"),
                         total_wall_s=gate.get("wall_s"),observed_cpu_lower_bound_s=lower,
                         receipts=len(receipts),passed=int(bool(gate.get("passed")))))
    for name in ("candidate_pools","ablation_runtime","registry_gate","clustered_assignment"):
        path=HERE/"config"/(name+".json")
        if path.is_file():
            doc=read_json(path)
            d=doc.get("comparison",doc)
            rows.append(dict(stage=name,source="config/"+path.name,total_cpu_s=d.get("cpu_s"),
                 total_wall_s=d.get("wall_s"),observed_cpu_lower_bound_s=d.get("cpu_s"),passed=d.get("passed")))
    write("preflight_resources",rows,("stage","source","total_cpu_s","total_wall_s","observed_cpu_lower_bound_s"))
    nominal=324*60
    budget=dict(registered=324,nominal_core_seconds=nominal,started=len(rc),blocked=324-len(rc),
        issued_s=sum(float(r["cap"]) for r in rc),charged_s=sum(float(r["charged_s"]) for r in rc),
        unit_cpu_s=sum(float(r["cpu_s"]) for r in rc),unit_wall_s=sum(float(r["wall_s"]) for r in rc),
        formal=formal,preparation=read_json(raw/"preparation_account.json"),
        historical_formal_cells=0,per_flow_verified={o["id"]:read_json(OUT/"physical"/o["id"]/"verification.json")["started"] for o in CASES})
    assert budget["charged_s"]<=budget["issued_s"]<=nominal and formal["nominal"]==nominal
    dump(OUT/"budget.json",budget)


def main():
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("closed_raw_root",type=Path)
    cli.add_argument("--workers",type=int,default=3)
    args=cli.parse_args()
    raw=args.closed_raw_root.resolve()
    if not (raw/"formal_account.json").is_file():
        cli.error("a closed formal_account.json is required")
    costs=[]
    def meter(label, action):
        c,w=cpu(),time.perf_counter()
        action()
        costs.append(dict(stage=label,cpu_s=cpu()-c,wall_s=time.perf_counter()-w))
        write("offline_ledger",costs)
        print(label,round(costs[-1]["wall_s"],2),flush=True)
    meter("archive_and_byte_verify",lambda:collect_ablation.collect(raw,args.workers))
    meter("paired_statistics",analyze_ablation.main)
    meter("candidate_and_stage_ledger",search_ablation.main)
    meter("map_and_common_start",mapping_ablation.main)
    meter("resource_account",lambda:resources(raw))
    meter("independent_verification",verify_ablation.main)
    meter("numerical_appendix",appendix_ablation.main)


if __name__=="__main__":
    main()
