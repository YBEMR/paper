"""Frozen paired scoring plus read-only full-population diagnostics."""
from collections import Counter
import csv
import gzip
import inspect
import json
from pathlib import Path
from statistics import mean, median
import sys

HERE=Path(__file__).resolve().parent
BASE=HERE.parent/"ch4_early_direct_confirm"
sys.path.insert(0,str(BASE))
import compare
import tradeoffs

DEVELOPMENT={"A02","B07","C11","C12"}
OUT=HERE/"results"

def read(name):
    with (OUT/(name+".csv")).open(encoding="utf8",newline="") as source:
        return list(csv.DictReader(source))

def write(name, rows):
    with (OUT/(name+".csv")).open("w",encoding="utf8",newline="") as output:
        writer=csv.DictWriter(output,fieldnames=list(dict.fromkeys(k for r in rows for k in r)),lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)

def log(root,name):
    path=root/(name+".jsonl.gz")
    if not path.exists():return []
    return [json.loads(b) for b in gzip.decompress(path.read_bytes()).splitlines() if b.endswith(b"}")]

def med(numbers):
    return median(numbers) if numbers else None

def number(r,k):
    return float(r[k]) if r.get(k) not in (None,"") else None

def values(rows,k):
    return [float(r[k]) for r in rows if r.get(k) not in (None,"")]

def key(r):return (r["case"],r["arm"],str(r["rep"]))

def ledger(cells,certs,steps,slots,episodes,trades):
    phases=[]
    for cell in cells:
        case,arm,rep=key(cell)
        same=lambda table:[r for r in table if key(r)==key(cell)]
        cap=int(cell["cap"])
        folder=OUT/"logs"/case/f"r{rep}-{arm}-{cap}"
        sc,rf,ps,layer,attempted=[log(folder,n) for n in ("search","refine","pause","layers","ledger")]
        first=number(cell,"first")
        split=cap-(5 if cap==60 else 3)
        end=split if first is not None and first<split else cap
        start=ps[0] if ps else {}
        resume=ps[-1] if ps else {}
        def construction(t):
            return t<=end and (not ps or t<start["start_s"] or t>resume["t"])
        visits={e["mapping"]:e["t"] for e in reversed(attempted) if e["event"]=="full_mapping" and construction(e["t"])}
        cert=same(certs)
        search=[r for r in cert if r["stream"]=="search"]
        changes=same(steps)
        s=same(slots)
        early=next(iter(same(episodes)),{})
        ed=next((r for r in cert if r["stream"]=="early"),{})
        selection=next((e for e in rf if e["event"]=="end" and e.get("task")=="selection" and e["t"]<=cap),{})
        seedinfo={r["plan"]:r for r in search}
        hots=[r for r in s if r["status"]=="HOT"]
        original=selection.get("original_seeds",selection.get("seeds",[]))
        hot_orig=[i for i in original if seedinfo[i]["status"]=="HOT"]
        assert set(hot_orig)=={r["seed"] for r in hots}
        recovered=sum(any(r["stage"]=="map"+m["slot"][4:]+"/direct" and r["status"]=="SAFE" for r in cert) for m in hots)
        bstarts=[e for e in sc if e.get("task")=="construct" and e["event"]=="begin"]
        pass_idx=-1;post_layers=0
        for item in layer:
            if item.get("new") and item["j"]==0:pass_idx+=1
            if item["complete"] and ps:
                assert 0<=pass_idx<len(bstarts)
                post_layers+=bstarts[pass_idx]["t"]>resume["t"]
        if ps:
            assert len(ps)==2 and start["pid"]==resume["pid"] and start["seen"]==resume["seen"]
            assert start["rank"]==resume["rank"] and start["width"]==resume["width"] and abs(resume["search_deadline"]-17)<1e-8
        cert_ids=[e["candidate"] for e in sc if e["event"]=="certificate" and e["t"]<=end]
        assert len(cert_ids)==len(set(cert_ids))==len(search)
        final=changes[-1] if changes else {}
        search_mappings={r["mapping"] for r in search}
        baseline=next((r for r in trades if r["case"]==case and r["rep"]==rep),{})
        amap=baseline.get("A_final_mapping") if arm=="B" else None
        epstatus=("completed" if cell["early_finished"]=="1" else "deadline" if resume.get("rc") in (-14,-9,90) else "failed_or_incomplete") if ps else (
            "fixed_route" if arm!="B" else "no_safe_by_cutoff" if first is None else "first_safe_after_14s")
        phases.append(dict(case=case,rep=rep,arm=arm,trigger_status=epstatus,first_safe_s=first,
            pause_start_s=start.get("start_s"),early_absolute_cut_s=start.get("until"),early_receipt_s=ed.get("t"),resume_s=resume.get("t"),occupied_s=early.get("occupied_s"),
            strict_gain_J=early.get("strict_gain_J"),early_became_final=int(bool(ed) and cell["final_stage"]=="early/direct"),early_plan_equals_final=int(bool(ed) and ed["plan"]==final.get("plan")),
            before_pid=start.get("pid"),after_pid=resume.get("pid"),retained_terminal_pool_size=start.get("terminals"),seen_at_pause=start.get("seen"),seen_at_resume=resume.get("seen"),
            pause_rank=start.get("rank"),resume_rank=resume.get("rank"),pause_width=start.get("width"),resume_width=resume.get("width"),resume_deadline_s=resume.get("search_deadline"),
            layers=cell["layers"],layers_after_resume=post_layers if ps else None,search_certs=len(search),certs_after_resume=cell["search_after_resume"],
            distinct_search_candidate_ids=len(set(cert_ids)),distinct_complete_mappings_attempted=len(visits),distinct_search_mappings_certified=len(search_mappings),
            original_winner_mapping=amap,original_winner_attempted_B=int(amap in visits or amap in search_mappings) if amap else None,first_attempt_of_original_winner_s=visits.get(amap),
            original_winner_certified_B=baseline.get("A_final_mapping_raw_seen_by_B") if amap else None,
            original_winner_nominated_B=baseline.get("A_final_mapping_nominated_by_B") if amap else None,original_winner_completed_B=baseline.get("A_final_mapping_optimized_by_B") if amap else None,
            final_mapping=final.get("mapping"),final_plan=cell["plan"],final_source=cell["final_stage"],final_J=cell["J"],last_improvement_s=cell["last"],
            tail_nominated=cell["tail_nominees"],tail_started=sum(bool(r["start"]) for r in s if r["slot"]!="early"),tail_completed=cell["tail_finished"],
            hot_eligible=int(bool(selection.get("eligible"))),hot_nominated=len(hots),hot_retained=len(hot_orig),hot_started=sum(bool(m["start"]) for m in hots),hot_completed=sum(int(m["finished"]) for m in hots),hot_recovered=recovered,
            max_safe_peak_C=max(values([r for r in cert if r["status"]=="SAFE"],"peak_C"),default=None),min_safe_slack_ms=min(values([r for r in cert if r["status"]=="SAFE"],"slack_ms"),default=None)))
    write("mechanism",phases)
    return phases

def breakdown(cells,flows,pairs,targets,phases):
    all_cases={r["case"] for r in cells}
    summaries=[];target_groups=[];method_groups=[];flow_pairs=[]
    for name,group in (("development",DEVELOPMENT),("remaining",all_cases-DEVELOPMENT),("all",all_cases)):
        within=lambda rows:[r for r in rows if r["case"] in group]
        fl=within(flows);pa=within(pairs);events=within(phases)
        f={(r["arm"],r["case"]):r for r in fl}
        reliable={c for c in group if all(f[a,c]["reliable"]=="1" for a in "ABR")}
        d={c:100*(float(f["B",c]["median_J"])/float(f["A",c]["median_J"])-1) for c in sorted(reliable)}
        b=[r for r in events if r["arm"]=="B"]
        initial=[r for r in b if r["pause_start_s"] is not None]
        wins=Counter(r["interval_winner"] for r in pa)
        summaries.append(dict(group=name,flows=len(group),common_reliable=len(reliable),pairs=len(pa),B_win=wins["B"],tie=wins["tie"],A_win=wins["A"],unpaired=wins["unpaired"],
            mean_B_minus_A_pct=mean(d.values()) if d else None,worst_case=max(d,key=d.get) if d else None,worst_B_minus_A_pct=max(d.values(),default=None),
            B_minus_A_first_median_s=med(values(pa,"B_minus_A_first_s")),triggered=len(initial),completed=sum(r["trigger_status"]=="completed" for r in initial),
            strictly_improved=len(values(initial,"strict_gain_J")),early_final=sum(r["early_became_final"] for r in b),occupied_median_s=med(values(initial,"occupied_s")),
            not_triggered=len(b)-len(initial),resumed_certificates=sum(values(initial,"certs_after_resume")),A_winning_mapping_B_attempted=sum(values(b,"original_winner_attempted_B")),
            A_winning_mapping_B_certified=sum(values(b,"original_winner_certified_B")),A_winning_mapping_B_nominated=sum(values(b,"original_winner_nominated_B")),A_winning_mapping_B_completed=sum(values(b,"original_winner_completed_B"))))
        for arm in "ABR":
            sub=[r for r in within(cells) if r["arm"]==arm]
            pe=[r for r in events if r["arm"]==arm]
            method_groups.append(dict(group=name,arm=arm,units=len(sub),safe=int(sum(values(sub,"safe"))),reliable=sum(int(f[arm,c]["reliable"]) for c in group),
                median_first_s=med(values(sub,"first")),mean_ref_loss_pct=mean(float(f[arm,c]["gap_percent"]) for c in reliable) if reliable else None,
                strict_hits=sum(int(f[arm,c]["strict"]) for c in group),tolerance_hits=sum(int(f[arm,c]["tolerance"]) for c in group),
                issued_search=int(sum(values(sub,"search_certs"))),layers=int(sum(values(sub,"layers"))),tail_nominated=int(sum(values(pe,"tail_nominated"))),tail_started=int(sum(values(pe,"tail_started"))),
                tail_completed=int(sum(values(pe,"tail_completed"))),hot_eligible=int(sum(values(pe,"hot_eligible"))),hot_retained=int(sum(values(pe,"hot_retained"))),hot_recovered=int(sum(values(pe,"hot_recovered"))),
                peak_upper_C=max(values(pe,"max_safe_peak_C"),default=None),min_deadline_slack_ms=min(values(pe,"min_safe_slack_ms"),default=None)))
        for target in ("strict","tolerance"):
            diff=values(pa,target+"_B_minus_A_s")
            n=Counter(r[target+"_which"] for r in pa)
            hits=[r for r in within(targets) if r["target"]==target and r["hit"]=="1" and r["arm"]=="B"]
            target_groups.append(dict(group=name,target=target,total=len(pa),A_hits=n["both"]+n["A"],B_hits=n["both"]+n["B"],only_A=n["A"],only_B=n["B"],
                both=n["both"],neither=n["neither"],earlier_B=sum(t<0 for t in diff),same_time=sum(t==0 for t in diff),earlier_A=sum(t>0 for t in diff),
                B_minus_A_median_s=med(diff),B_minus_A_min_s=min(diff,default=None),B_minus_A_max_s=max(diff,default=None),
                B_hit_early=sum(r["stage"]=="early/direct" for r in hits),B_hit_search=sum(r["stage"]=="search/physical" for r in hits),B_hit_tail=sum(r["stage"].startswith("map") for r in hits)))
        if name=="all":
            for c in sorted(group):
                data=dict(case=c,group="development" if c in DEVELOPMENT else "remaining",B_minus_A_pct=d.get(c))
                for a in "ABR":
                    for k in ("safe","first_s","median_J","gap_percent","strict","tolerance"):data[a+"_"+k]=f[a,c][k]
                for t in ("strict","tolerance"):
                    part=[r for r in pa if r["case"]==c];di=values(part,t+"_B_minus_A_s")
                    data[t+"_both"]=len(di);data[t+"_B_earlier"]=sum(x<0 for x in di);data[t+"_B_minus_A_s"]=med(di)
                flow_pairs.append(data)
    for n,r in (("cohort_comparison",summaries),("cohort_methods",method_groups),("cohort_targets",target_groups),("all_flows",flow_pairs)):write(n,r)

def main():
    compare.OUT=OUT
    # Keep the frozen paired estimators; paginate twelve streams in separate figures.
    src=inspect.getsource(compare.main).split("    import matplotlib\n")[0]
    ns=dict(compare.__dict__)
    exec(compile(src,"<frozen pair and target estimators>","exec"),ns)
    ns["main"]()
    tradeoffs.main()
    c,cert,steps,slots,ep,trades=[read(n) for n in ("cells","certificates","steps","mapping_slots","early_events","search_tradeoffs")]
    p=ledger(c,cert,steps,slots,ep,trades)
    breakdown(c,read("flow_summary"),read("paired"),read("targets"),p)
if __name__=="__main__":main()
