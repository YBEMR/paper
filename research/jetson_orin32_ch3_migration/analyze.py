"""Check paired results, budgeted receipts, and export diagnostic tables."""

import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import gzip
from pathlib import Path
import json

from runtime import CASES, E, HERE, OUT, save
from audit import csv_rows


def rowkey(r):
    return r["case"],r["entry"],r["flow"]


def analysis(scratch):
    all_rows=csv_rows(OUT/"results.csv")
    assert len(all_rows)==90
    pairs=defaultdict(dict)
    proof=[]
    archived=[]
    windows=[]
    totals=defaultdict(Counter)
    for r in all_rows:
        ident=rowkey(r)
        method=r["method"]
        assert method not in pairs[ident]
        pairs[ident][method]=r
        delivered=int(r["delivered"])
        summary=totals[method,r["entry"]]
        summary["runs"]+=1
        summary["safe"]+=delivered
        summary["budget_events"]+=int(r["termination"].startswith("budget"))
        if r.get("suffix"):
            summary["suffix_"+r["suffix"]]+=1
        file=scratch/("_".join((*ident,method))+".jsonl")
        raw=file.read_bytes()
        events=[json.loads(x) for x in raw.splitlines()]
        archived.append(json.dumps(dict(case=ident[0],entry=ident[1],flow=ident[2],method=method,
                             receipt_sha256=sha256(raw).hexdigest(),original_lines=raw.decode("utf8").splitlines()),
                             ensure_ascii=False,separators=(",",":")))
        final=[e for e in events if e["event"]=="final_receipt"]
        third=[e for e in events if e["event"]=="certificate"]
        assert len(final)==1 and len(third)>=1
        assert delivered==final[0]["decision"]["delivered"] and float(r["total_s"])<=60
        assert final[0]["decision"].get("recipe")==r.get("recipe")
        if delivered:
            assert r["status"]==r["independent"]=="safe"
            assert 0<float(r["first_safe_s"])<=float(r["total_s"])<=60
            assert float(r["energy_error_j"])<1e-7 and float(r["minimum_slack_ms"])>=-1e-6
        proof.append(dict(case=ident[0],entry=ident[1],flow=ident[2],method=method,
                          sha256=sha256(raw).hexdigest(),certificate_writes=len(third),
                          final_writes=len(final),wall_s=float(r["total_s"]),delivered=delivered))
        if r.get("recipe"):
            for j,action in enumerate(r["recipe"].split("|")):
                freqs, quotas=action.split(":")
                g,d=map(float,freqs.split("/"))
                a,b=map(int,quotas.split("/"))
                load=60 if ident[2]=="heavy" else (
                    (20 if j<4 else 60) if ident[2]=="light_heavy" else (60 if j<4 else 20))
                windows.append(dict(case=ident[0],entry=ident[1],flow=ident[2],method=method,
                    start_s=j*2,gpu_mhz=g,dla_mhz=d,a_dla_per_s=a,b_dla_per_s=b,b_rate=load))
    assert len(pairs)==30 and all(len(v)==3 for v in pairs.values())
    paired=[]
    for (case,entry,flow),v in sorted(pairs.items()):
        row=dict(case=case,entry=entry,flow=flow)
        for name,data in v.items():
            for key in ("delivered","first_safe_s","energy_j","hot_hi","ttp_hi","suffix"):
                row[name+"_"+key]=data.get(key)
        for name in ("ordinary","greedy"):
            if v[name]["delivered"]==v["chapter3"]["delivered"]=="1":
                x=float(v[name]["energy_j"])
                y=float(v["chapter3"]["energy_j"])
                row["chapter3_vs_"+name+"_energy_gain_j"]=x-y
                row["chapter3_vs_"+name+"_pct"]=100*(x-y)/x
        paired.append(row)
    save(OUT,"paired",paired)
    save(OUT,"coverage",[dict(method=m,entry=e,**row) for (m,e),row in sorted(totals.items())])
    save(OUT,"receipt_verification",proof)
    (OUT/"receipts.jsonl.gz").write_bytes(gzip.compress(("\n".join(archived)+"\n").encode("utf8"),mtime=0))
    save(OUT,"case_registration",(*CASES,E))
    save(OUT,"window_actions",windows,True)
    print({(m,e):dict(r) for (m,e),r in sorted(totals.items())},flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--scratch",type=Path,default=HERE/"run_checkpoint")
    analysis(p.parse_args().scratch)
