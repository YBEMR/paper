"""Recheck compressed release bytes and reconstruct paired observations without solving."""
from collections import Counter, defaultdict
from itertools import combinations
from statistics import mean, median
import gzip
import json
import time

from mix_data import ARMS,CASES,OLD,OUT,PARTS,PEAKS,PREVIOUS,LEVELS,TIMES,data,registration,json_out,read_json,sha
from formal_data import records


def key(row):
    return int(row["mix_pct"]),row["case"],row["arm"],int(row["rep"])


def group(name):
    out=defaultdict(list)
    for row in data(name):
        out[key(row)].append(row)
    return out


def check_close(x,y):
    assert abs(float(x)-float(y))<1e-8,(x,y)


def main():
    tic,cpu=time.perf_counter(),time.process_time()
    census={key(r):r for r in data("census")}
    cells={key(r):r for r in data("cells")}
    steps, snaps, certs = group("steps"),group("snapshots"),group("certificates")
    summary=Counter()
    cases=[o["id"] for o in CASES]
    inputs=registration()
    values=defaultdict(list)
    for level in LEVELS:
        base=OUT
        for c in cases:
            folder=base/"physical"/f"A{level}"/c
            index=read_json(folder/"index.json")
            proof=read_json(folder/"verification.json")
            assert proof["mix_pct"]==level and proof["case"]==c
            assert all(sha(folder/name)==digest for name,digest in proof["archive_sha256"].items())
            assert proof["verified_plans"]==len(index["plans"]) and proof["verified_certificate_versions"]==len(index["certificates"])
            summary["new_unique_plans"]+=proof["verified_plans"]
            summary["new_certificate_versions"]+=proof["verified_certificate_versions"]
            seen=set()
            for a in ARMS:
                for rep in (1,2,3):
                    k=(level,c,a,rep)
                    registered=census[k]
                    if k not in cells:
                        assert registered["state"]=="blocked"
                        summary["blocked"]+=1
                        continue
                    r=cells[k]
                    assert registered["state"]==("success" if int(r["safe"]) else "failed")
                    d=base/"audit"/f"A{level}"/c/f"r{rep}-{a}"
                    receipt=json.loads(gzip.decompress((d/"receipt.json.gz").read_bytes()))
                    cutoff=min(60.,receipt["wall"])
                    assert receipt["bound"]==60 and receipt["arm"]==a and receipt["case"]==c and receipt["rep"]==rep
                    assert receipt["mix_pct"]==level and receipt["order"]==int(r["order"])
                    assert r["batch"]=="new" and receipt["input_sha256"]==inputs[level,c]["input_sha256"]
                    endpoints={}
                    for stream in ("search","refine"):
                        for e in records(d/(stream+".jsonl.gz")):
                            if e["event"]=="certificate":
                                ident=(stream,e["t"],e["point"]["plan"])
                                assert ident not in endpoints
                                endpoints[ident]=e["point"]
                    reported={((e["stream"],float(e["logged_t"]),e["plan"]),float(e["t"])) for e in certs[k] if e["t"]}
                    logs=[]
                    for e in records(d/"delivery.jsonl.gz"):
                        ident=(e["stream"],e["logged_t"],e["plan"])
                        assert e["t"]>=e["logged_t"] and (ident,e["t"]) in reported
                        logs.append((e["t"],ident,endpoints[ident]))
                    assert len(logs)==len(reported) and len(certs[k])==len(endpoints)
                    search_cut=55 if a=="Proposed" and any(t<min(cutoff,55) and ident[0]=="search" and p["status"]=="SAFE"
                                                            for t,ident,p in logs) else cutoff
                    valid=[(t,p) for t,ident,p in sorted(logs) if t<=cutoff and (ident[0]!="search" or t<=search_cut)]
                    assert len(valid)==int(r["certs"])
                    summary["eligible_certificates"]+=len(valid)
                    summary["logged_certificates"]+=len(endpoints)
                    for er in certs[k]:
                        seen.add(er["plan"])
                        assert er["trace_sha256"]==index["plans"][er["plan"]]["trace_sha"]
                        assert er["certificate_sha256"] in index["certificates"]
                        check_close(er["J"],sum(float(er[n]) for n in PARTS))
                        count=inputs[level,c]["requests"]
                        check_close(er["mJ_per_request"],1000*float(er["J"])/count)
                    ladder=[]
                    for t,p in valid:
                        if p["status"]=="SAFE" and (not ladder or p["bounds"][1]<ladder[-1][1]["bounds"][0]):
                            ladder.append((t,p))
                    summary["incumbents"]+=len(ladder)
                    assert [(t,p["plan"]) for t,p in ladder]==[(float(e["t"]),e["plan"]) for e in steps[k]]
                    assert tuple(int(e["seconds"]) for e in snaps[k])==TIMES
                    for e in snaps[k]:
                        p=next((p for t,p in reversed(ladder) if t<=int(e["seconds"])),{})
                        assert e["plan"]==p.get("plan","") and e["J"]==(str(p["J"]) if p else "")
                    summary["snapshots"]+=5
                    if ladder:
                        t,p=ladder[-1]
                        assert r["plan"]==p["plan"] and float(r["last_s"])==t and float(r["J"])==p["J"]
                        assert max(float(r[n]) for n in PEAKS)<=80 and float(r["slack_ms"])>=0
                        values[level,c,a].append((p["J"],*p["bounds"]))
                    else:
                        assert all(r[n]=="" for n in ("J","lo","hi","plan","first_s","last_s",*PARTS,*PEAKS))
                    summary["new_cells"]+=1
            assert seen==set(index["plans"])
            print("verified",level,c,flush=True)
    categories=data("delivery_timing")
    assert len(categories)==21
    for item in categories:
        level,method=int(item["mix_pct"]),item["arm"]
        rec=[x for key,records in certs.items() if key[0]==level and key[2]==method for x in records]
        assert sum(int(item[k]) for k in ("eligible","past_cell_cutoff","past_search_phase","unconfirmed"))==len(rec)
        assert int(item["eligible"])==sum(int(x["eligible"]) for x in rec)
    comparisons={(int(r["mix_pct"]),r["other"]):r for r in data("comparisons")}
    cross={(int(r["low_pct"]),int(r["high_pct"]),r["arm"]):r for r in data("mix_comparisons")}
    fixed={(int(r["mix_pct"]),r["arm"]):r for r in data("fixed_mix_energy")}
    fixed_savings={(int(r["mix_pct"]),r["other"]):r for r in data("fixed_pair_savings")}
    for a in ARMS:
        reliable={t:{c for c in cases if len(values[t,c,a])>=2} for t in LEVELS}
        common=set.intersection(*reliable.values())
        for t in LEVELS:
            f=fixed[t,a]
            assert int(f["n"])==len(common) and (set(f["cases"].split(",")) if f["cases"] else set())==common
            js=[median(v[0] for v in values[t,c,a]) for c in common]
            if js:
                check_close(f["mean_J"],mean(js))
                unit_values=[1000*median(v[0] for v in values[t,c,a])/inputs[t,c]["requests"] for c in common]
                check_close(f["mean_mJ_per_request"],mean(unit_values))
            else:
                assert f["mean_J"]==f["mean_mJ_per_request"]==""
            if a=="Proposed":
                continue
            outcomes,save=Counter(),[]
            psets={u:{c for c in cases if len(values[u,c,"Proposed"])>=2} for u in LEVELS}
            sc=common&set.intersection(*psets.values())
            fixed_vals=[]
            for c in cases:
                left,right=values[t,c,"Proposed"],values[t,c,a]
                if len(left)>=2 and len(right)>=2:
                    le,ll,lh=map(median,zip(*left)); re,rl,rh=map(median,zip(*right))
                    outcomes["win" if lh<rl else "loss" if rh<ll else "overlap"]+=1
                    val=100*(re-le)/re
                    save.append(val)
                    if c in sc:fixed_vals.append(val)
                else:
                    outcomes["proposed_only" if len(left)>=2 else "baseline_only" if len(right)>=2 else "neither"]+=1
            actual=comparisons[t,a]
            assert int(actual["common"])==len(save) and all(int(actual[k])==outcomes[k] for k in
                  ("win","loss","overlap","proposed_only","baseline_only","neither"))
            if save: check_close(actual["mean_saving_pct"],mean(save))
            else: assert actual["mean_saving_pct"]==""
            fs=fixed_savings[t,a]
            assert int(fs["n"])==len(sc)
            if fixed_vals: check_close(fs["mean_saving_pct"],mean(fixed_vals))
            else: assert fs["mean_saving_pct"]==""
        for lo,hi in combinations(LEVELS,2):
            s=reliable[lo]&reliable[hi]
            actual=cross[lo,hi,a]
            assert int(actual["n"])==len(s)
            unit_diff=[100*((median(v[0] for v in values[hi,c,a])/inputs[hi,c]["requests"])/(median(v[0] for v in values[lo,c,a])/inputs[lo,c]["requests"])-1) for c in s]
            if unit_diff: check_close(actual["mean_per_request_change_pct"],mean(unit_diff))
            else: assert actual["mean_per_request_change_pct"]==""
            diff=[100*(median(v[0] for v in values[hi,c,a])/median(v[0] for v in values[lo,c,a])-1) for c in s]
            if diff: check_close(actual["mean_change_pct"],mean(diff))
            else: assert actual["mean_change_pct"]==""
    for r in data("pair_subset_savings"):
        a,lo,hi,t=r["other"],int(r["low_pct"]),int(r["high_pct"]),int(r["mix_pct"])
        eligible={c for c in cases if all(len(values[level,c,arm])>=2 for level in (lo,hi) for arm in ("Proposed",a))}
        assert len(eligible)==int(r["n"])
        assert sorted(eligible)==(r["cases"].split(",") if r["cases"] else [])
        gains=[100*(1-median(v[0] for v in values[t,c,"Proposed"])/median(v[0] for v in values[t,c,a])) for c in eligible]
        if gains: check_close(r["mean_saving_pct"],mean(gains))
        else: assert r["mean_saving_pct"]==""
    assert len(census)==756 and summary["new_cells"]+summary["blocked"]==756 and summary["historical_cells"]==0
    assert summary["snapshots"]==len(cells)*5
    constraints=data("constraints"); freq=data("frequency_residency")
    n_safe=sum(int(r["has_safe"]) for r in constraints)
    assert len(constraints)==252 and len(freq)==16*n_safe
    domains=defaultdict(list)
    for row in freq:
        domains[key(row),row["domain"]].append(row)
    for r in constraints:
        if not int(r["has_safe"]):continue
        k=key(r); cell=cells[k]
        assert r["plan"]==cell["plan"] and int(r["stages"])==3*inputs[k[0],k[1]]["requests"]
        check_close(cell["slack_ms"],r["min_deadline_slack_ms"])
        for dom,count in (("cpu",3),("gpu",10),("npu",3)):
            items=domains[k,dom]
            assert len(items)==count
            h=float(items[0]["horizon_s"])
            check_close(sum(float(s["residency_s"]) for s in items),h)
            check_close(sum(float(s["frequency_GHz"])*float(s["residency_s"]) for s in items)/h,
                        items[0]["mean_residency_GHz"])
    b=read_json(OUT/"budget.json")
    assert b["issued_s"]==summary["new_cells"]*60 and b["charged_s"]<=b["issued_s"]<=45360
    assert b["unit_cpu_s"]<=b["formal"]["cpu_s"]+.5
    from verify_devices import verify
    device_audit=verify()
    json_out(OUT/"verification.json",dict(passed=True,device_audit=device_audit,**summary,observations=len(cells),registered=len(census),
             within_mix_comparisons=len(comparisons),paired_mix_comparisons=len(cross),
             fixed_two_mix_savings_rows=len(data("pair_subset_savings")),verified_representative_schedules=n_safe,
             verified_opp_residencies=len(freq),historical_observations_used=0,
             verification_cpu_s=time.process_time()-cpu,verification_wall_s=time.perf_counter()-tic))


if __name__=="__main__":
    main()
