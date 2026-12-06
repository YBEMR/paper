"""Produce case-level comparisons, the 88-row regression ledger and compressed receipts."""
import argparse
import csv
import hashlib
import json
import re
from collections import Counter
from pathlib import Path
from runtime import ARCHIVE,CFG,COMP,HERE,PROJECT,read,source,write


def table(path):
    with path.open(encoding="utf-8-sig",newline="") as f:
        return list(csv.DictReader(f))


def dump(name,rows):
    with (HERE/name).open("w",encoding="utf8",newline="") as f:
        writer=csv.DictWriter(f,fieldnames=list(dict.fromkeys(k for r in rows for k in r)),lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def save_pct(ref,new):
    return 100*(1-new/ref) if ref is not None and new is not None else None


def main():
    branch={r["case"]:r for r in table(PROJECT/"mapping_diversity/entry_regression.csv")}
    files=sorted((HERE/"results").glob("*.json.gz"))
    if len(files)!=42:
        raise ValueError("Expected 42 completed case/limit files")
    bundle={f.name:read(f) for f in files}
    write(HERE/"evidence.json.gz",bundle)
    thermal=[]
    candidate=[]
    for name,r in bundle.items():
        cid=r["case"]["id"]
        for arm,a in r["arms"].items():
            certs=a["certificates"]
            win=a["winner"]
            v=certs.get(win,{})
            seeds=[certs[k] for k in a["seeds"]]
            row=dict(case=cid,classes=len(r["case"]["counts"][0]),scenes=len(r["case"]["counts"]),jobs_hash=r["jobs_hash"],
                     arm=arm,status=a.get("status","safe" if win else "no_safe_schedule_found"),seed_count=len(seeds),
                     safe_seeds=sum(s["safe"] for s in seeds),seed_maps=len({s["mapping"] for s in seeds}),
                     certificates=len(certs),winner=win,J=v.get("J"),peak_C=v.get("peak"),upper_C=v.get("upper"))
            if "limit_C" in r:
                log=a["refinements"]
                thermal.append(dict(row,limit_C=r["limit_C"],nominations=len(log),
                               initial_C=r["history"]["entry_peak"],min_seed_peak_C=min((s["peak"] for s in seeds),default=None)))
            else:
                ref=read(source(cid))
                k=ref["methods"]["Proposed"]["winner"]
                base=ref["certificates"][k]["J"]
                incumbent=float(branch[cid]["J"]) if cid in branch else base
                candidate.append(dict(row,nominations=len(a["picks"]),original_J=base,incumbent_J=incumbent,
                                     saving_original_pct=save_pct(base,v.get("J")),saving_incumbent_pct=save_pct(incumbent,v.get("J")),
                                     screened=a["pool"],paths=a["raw_paths"]))
    dump("thermal.csv",thermal)
    dump("candidates.csv",candidate)
    registered=[(r["case"],r["panel"]) for r in table(COMP/"registered.csv") if r["arm"]=="Proposed"]
    registered.extend((r["case"],"multiscene") for r in table(ARCHIVE/"multiscene/flows.csv") if r["arm"]=="Proposed")
    regression=[]
    for cid,panel in registered:
        path=source(cid)
        r=read(path)
        c=r["case"]
        old=r["methods"].get("Proposed",{})
        oldkey=old.get("winner")
        oldJ=r["certificates"].get(oldkey,{}).get("J")
        if len(c["counts"][0])==4:
            a=branch[cid]
            assert a["jobs_hash"]==r["jobs_hash"] and (a["prior_winner"] or None)==oldkey
            status=a["status"];win=a["winner"] or None;new=float(a["J"]) if a["J"] else None
            assert (win and int(a["nominated"])>0) or (status=="proven_infeasible" and int(a["certificates"])==0)
            reason="published_safe_nomination" if win else "capacity_proof"
        else:
            win=oldkey;new=oldJ
            if not r["history"]["safe"]:
                status="invalid_history";reason="history_precheck"
            else:
                assert win and any(r["certificates"][e["id"]]["safe"] for e in old["events"] if e["stage"]=="construct")
                status="safe";reason="same_safe_seeds"
        regression.append(dict(case=cid,panel=panel,classes=len(c["counts"][0]),scenes=len(c["counts"]),jobs_hash=r["jobs_hash"],
                            old_winner=oldkey,winner=win,old_J=oldJ,J=new,status=status,saving_pct=save_pct(oldJ,new),
                            evidence=reason,source=str(path.relative_to(ARCHIVE).as_posix()),source_sha256=hashlib.sha256(path.read_bytes()).hexdigest()))
    assert len(regression)==88
    dump("regression.csv",regression)
    check=HERE/"checks"
    entries=[r for p in sorted(check.glob("*.json")) if not p.name.startswith("audit_") for r in json.loads(p.read_bytes())]
    audit=[r for p in sorted(check.glob("audit_*.json")) for r in json.loads(p.read_bytes())]
    if entries:
        dump("entry_checks.csv",entries)
    if audit:
        dump("audit.csv",audit)
    print(len(candidate),len(thermal),Counter(r["status"] for r in regression),len(entries),len(audit))


if __name__=="__main__":
    ap=argparse.ArgumentParser()
    ap.add_argument("--unpack",action="store_true")
    if ap.parse_args().unpack:
        for name,data in read(HERE/"evidence.json.gz").items():
            if not re.fullmatch(r"[A-Za-z0-9_.]+\.json\.gz",name):
                raise ValueError(name)
            write(HERE/"results"/name,data)
    else:
        main()
