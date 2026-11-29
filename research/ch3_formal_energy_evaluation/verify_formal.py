"""Reconstruct all cutoffs, flow-level statistics and physical bytes from the release."""
import gzip
import json
import time
from collections import Counter, defaultdict
from statistics import mean, median

from formal_data import ARMS, CASES, OUT, PARTS, PEAKS, REG, TIMES, digest, dump, read, read_json, records
from physical_archive import verify_archive


def key(row):
    return row["case"],row["arm"],int(row["rep"])


def near(x, y):
    return abs(float(x)-float(y))<1e-9


def main():
    tic, cpu = time.perf_counter(),time.process_time()
    rows = read("cells")
    cells = {key(r):r for r in rows}
    assert len(cells)==len(rows)
    checked, records_count, plans_count, cert_variants = 0, 0, 0, 0
    values = defaultdict(list)
    snaps, steps, all_events = defaultdict(list),defaultdict(list),defaultdict(list)
    for name, target in (("snapshots",snaps),("steps",steps),("certificates",all_events)):
        for r in read(name):
            target[key(r)].append(r)
    for obj in CASES:
        c=obj["id"]
        folder=OUT/"physical"/c
        n,v=verify_archive(folder)
        plans_count+=n
        cert_variants+=v
        idx=read_json(folder/"index.json")
        assert digest((REG/"inputs"/obj["input"]).read_bytes())==obj["input_sha256"]
        seen=set()
        affinity=set()
        time_windows=[]
        for arm in ARMS:
            for rep in (1,2,3):
                k=c,arm,rep
                if k not in cells:
                    continue
                row=cells[k]
                d=OUT/"audit"/c/f"r{rep}-{arm}"
                receipt=json.loads(gzip.decompress((d/"receipt.json.gz").read_bytes()))
                assert receipt["arm"]==arm and receipt["case"]==c and receipt["rep"]==rep
                end=min(receipt["wall"],60.)
                assert receipt["bound"]==60 and near(receipt["charged"],end)
                affinity.add(receipt["core"])
                time_windows.append((receipt["start"],receipt["start"]+receipt["wall"]))
                events={}
                for stream in ("search","refine"):
                    for e in records(d/(stream+".jsonl.gz")):
                        if e["event"]=="certificate":
                            ident=stream,e["t"],e["point"]["plan"]
                            assert ident not in events
                            events[ident]=e["point"]
                stamped=[]
                for delivery in records(d/"delivery.jsonl.gz"):
                    ident=delivery["stream"],delivery["logged_t"],delivery["plan"]
                    p=events[ident]
                    assert delivery["t"]>=delivery["logged_t"]
                    stamped.append((delivery["t"],ident,p))
                timed={(ident,t) for t,ident,p in stamped}
                indexed={((e["stream"],float(e["logged_t"]),e["plan"]),float(e["t"])) for e in all_events[k] if e["t"]}
                assert timed==indexed and len(all_events[k])==len(events)
                records_count+=len(events)
                for e in all_events[k]:
                    assert e["certificate_sha256"] in idx["certificates"] and e["trace_sha256"]==idx["plans"][e["plan"]]["trace_sha"]
                    seen.add(e["plan"])
                    assert near(sum(float(e[p]) for p in PARTS),e["J"])
                cutoff=55 if arm=="Proposed" and any(t<55 and p["status"]=="SAFE" and ident[0]=="search" for t,ident,p in stamped) else end
                eligible=[(t,p) for t,ident,p in sorted(stamped) if t<=end and (ident[0]!="search" or t<=cutoff)]
                assert len(eligible)==int(row["certs"])
                actual=[]
                for t,p in eligible:
                    if p["status"]=="SAFE" and (not actual or p["bounds"][1]<actual[-1][1]["bounds"][0]):
                        actual.append((t,p))
                assert [(t,p["plan"]) for t,p in actual]==[(float(e["t"]),e["plan"]) for e in steps[k]]
                assert len(snaps[k])==5 and tuple(int(e["seconds"]) for e in snaps[k])==TIMES
                for e in snaps[k]:
                    last=next((p for t,p in reversed(actual) if t<=int(e["seconds"])),None)
                    assert e["plan"]==(last["plan"] if last else "") and e["J"]==(str(last["J"]) if last else "")
                if actual:
                    t,p=actual[-1]
                    assert p["plan"]==row["plan"] and t==float(row["last_s"]) and float(row["first_s"])==actual[0][0]
                    assert p["J"]==float(row["J"]) and max(float(row[n]) for n in PEAKS)<=80 and float(row["slack_ms"])>=0
                    values[c,arm].append((p["J"],*p["bounds"]))
                else:
                    assert int(row["safe"])==0 and all(not row[n] for n in ("J","lo","hi","plan","first_s","last_s",*PARTS,*PEAKS))
                checked+=1
        assert set(idx["plans"])==seen
        assert len(affinity)<=1 and all(lat>=prev for (_,prev),(lat,_) in zip(sorted(time_windows),sorted(time_windows)[1:]))
        print("verified",c,n,v,flush=True)

    expected_keys={(o["id"],a,i) for o in CASES for a in ARMS for i in (1,2,3)}
    unstarted={key(r) for r in read("unstarted")}
    assert not (set(cells)&unstarted) and set(cells)|unstarted==expected_keys and len(expected_keys)==252
    totals=read_json(OUT/"budget.json")
    assert totals["issued_s"]==len(cells)*60<=15120 and totals["nominal_core_seconds"]==15120
    assert abs(totals["cell_cpu_sum_s"]-sum(float(r["cpu_s"]) for r in cells.values()))<1e-4
    assert totals["charged_s"]<=totals["issued_s"] and totals["cell_cpu_sum_s"]<=totals["formal"]["cpu_s"]+.25
    results={r["other"]:r for r in read("comparisons")}
    for a in ARMS[1:]:
        wins=Counter()
        savings=[]
        for o in CASES:
            left,right=values[o["id"],"Proposed"],values[o["id"],a]
            if len(left)>=2 and len(right)>=2:
                ej,lo,hi=map(median,zip(*left))
                ref,rlo,rhi=map(median,zip(*right))
                wins["win" if hi<rlo else "loss" if rhi<lo else "overlap"]+=1
                savings.append(100*(ref-ej)/ref)
            else:
                wins["proposed_only" if len(left)>=2 else "baseline_only" if len(right)>=2 else "neither"]+=1
        actual=results[a]
        assert int(actual["common"])==len(savings) and sum(wins.values())==12
        for name,n in wins.items():
            assert int(actual[name])==n
        for label,func in (("mean",mean),("median",median),("min",min),("max",max)):
            val=actual[label+"_saving_pct"]
            assert near(val,func(savings)) if savings else not val
    assert len(read("representatives"))==len(read("flow_results"))==84
    assert len(read("flow_pairs"))==72 and len(read("coverage"))==35
    for r in read("stage_ledger"):
        x=sum(float(r[k]) for k in ("cert_and_write","completed_dp","construct_and_score","instance","map_handoff",
                                     "selection","ga_handoff","genetic","literature_adjustment","unattributed"))
        assert near(x,r["charged_s"])
    dump(OUT/"verification.json",dict(passed=True,verified_cells=checked,unstarted=len(unstarted),
         logged_certificates=records_count,confirmed_deliveries=sum(bool(r["t"]) for block in all_events.values() for r in block),
         eligible_deliveries=sum(int(r["certs"]) for r in cells.values()),unique_physical_plans=plans_count,
         raw_certificate_variants=cert_variants,verified_incumbents=sum(len(x) for x in steps.values()),
         checked_snapshots=checked*5,paired_comparisons=6,checked_input_hashes=len(CASES),
         verification_cpu_s=time.process_time()-cpu,verification_wall_s=time.perf_counter()-tic))


if __name__=="__main__":
    main()
