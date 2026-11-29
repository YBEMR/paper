"""Summarize observed candidate groups, retained identities, and exclusive stage times."""
import csv
import gzip
import io
import json
from collections import Counter,defaultdict
from ablation_data import ARMS, CASES, OUT, TABLES, digest, read, records, unit, write
from stage_accounting import intervals


def phase_account(cell, search, refine, optim, sort_retain):
    guard,end=float(cell["search_cutoff_s"]),float(cell["charged_s"])
    spans,cut=intervals(search,guard,dict(instance="instance",construct="construct",
                                          search_cert="cert_and_write"))
    other,cut_ref=intervals(refine,end,dict(selection="selection",handoff="handoff",dp_cert="cert_and_write"))
    spans+=other
    live={}
    for e in optim:
        if e["t"]>end or e["event"] not in ("solve_begin","solve_end"):
            continue
        key=e["rank"],e["reserve_ticks"]
        if e["event"]=="solve_begin":
            assert key not in live
            live[key]=e["t"]
        else:
            spans.append((live.pop(key),e["t"],"dp"))
    spans.extend((begin,end,"dp") for begin in live.values())
    priorities=("cert_and_write","dp","construct","instance","selection","handoff","other")
    times=dict.fromkeys(priorities,0.)
    points=sorted({0.,end,*(x for l,r,_ in spans for x in (l,r))})
    for lo,hi in zip(points,points[1:]):
        active={s for l,r,s in spans if l <= (lo+hi)/2 < r}
        role=next((x for x in priorities if x in active),"other")
        times[role]+=hi-lo
    assert times["construct"]+1e-8>=sort_retain
    times["sort_retain"]=sort_retain
    times["construct"]-=sort_retain
    assert abs(sum(times.values())-end)<1e-7
    return dict(case=cell["case"],arm=cell["arm"],rep=cell["rep"],charged_s=end,
                interrupted_search_or_refine=",".join(cut+cut_ref),interrupted_dp=len(live),**times)


def candidates(cell, groups, beams, search, freq_writer):
    case,arm,rep=unit(cell)
    meta=dict(case=case,arm=arm,rep=rep)
    windows,freq,states=defaultdict(Counter),defaultdict(Counter),[]
    source_groups=defaultdict(list)
    guard=float(cell["search_cutoff_s"])
    starts=[e for e in search if e.get("event")=="begin" and e.get("task")=="construct" and e["t"]<=guard]
    ends=[e for e in search if e.get("event")=="end" and e.get("task")=="construct" and e["t"]<=guard]
    def width(e):
        value=e.get("width")
        if value is None:
            value=next(s["width"] for s in reversed(starts) if s["t"]<=e["t"])
        return int(value)
    for g in groups:
        if g["t"]>guard:
            continue
        key=width(g),g["window"]
        source_groups[key].append((g["parent"],g["g"],g["n"],g["slots"]))
        assert g["slots"]==g["duplicate"]+g["timing"]+g["valid"]
        for target in (windows[key],freq[(*key,g["g"],g["n"])]):
            target["groups"]+=1
            for field in ("slots","duplicate","timing","valid","generation_s","evaluation_s"):
                target[field]+=g[field]
            target["checked"]+=g["timing"]+g["valid"]
    sort_retain=0.
    for beam in beams:
        if beam["t"]>guard:
            continue
        key=width(beam),beam["window"]
        bucket=windows[key]
        bucket["beam_records"]+=1
        bucket["pool"]+=beam["pool"]
        bucket["retained"]+=len(beam["states"])
        bucket["sort_s"]+=beam["sort_s"]
        bucket["retain_s"]+=beam["retain_s"]
        sort_retain+=beam["sort_s"]+beam["retain_s"]
        for pos,s in enumerate(beam["states"],1):
            if isinstance(s["action"],(list,tuple)):
                action=list(s["action"])
            else:
                action=s["action"]
            states.append(dict(**meta,width=key[0],window=key[1],position=pos,state_id=s["id"],parent=s["parent"],
                   reference_J=s["energy"],predicted_peak_C=s["peak"],slack_ms=s["slack"]/10.,
                   slack_tick=s["slack"],risk=s["risk"],drain_tick=s["drain"],action=json.dumps(action,separators=(",",":"))))
    for (w,j,g,n),values in sorted(freq.items()):
        freq_writer.writerow(dict(**meta,width=w,window=j,g=g,n=n,**values))
    output=[]
    for (w,j),v in sorted(windows.items()):
        identities=sorted(source_groups[w,j])
        parents=sorted({g[0] for g in identities})
        def hash_list(items):
            return digest(json.dumps(items,separators=(",",":")).encode())
        output.append(dict(**meta,width=w,window=j,groups=v["groups"],slots=v["slots"],duplicate=v["duplicate"],
             checked=v["checked"],timing=v["timing"],valid=v["valid"],generation_s=v["generation_s"],
             evaluation_s=v["evaluation_s"],beam_records=v["beam_records"],pool=v.get("pool"),retained=v.get("retained"),
             sort_s=v.get("sort_s"),retain_s=v.get("retain_s"),observed_parents=len(parents),
             parent_set_sha256=hash_list(parents),parent_frequency_slots_sha256=hash_list(identities)))
    widths=[]
    for e in starts:
        finish=next((f for f in ends if f["width"]==e["width"] and f["t"]>=e["t"]),{})
        widths.append(dict(**meta,width=e["width"],begin_t=e["t"],returned=int(bool(finish)),
                           complete=int(bool(finish.get("terminals"))),end_t=finish.get("t"),terminals=finish.get("terminals")))
    return output,states,widths,sort_retain


def retention_pairs(windows,states):
    def key(r):
        return r["case"],r["rep"],r["width"],r["window"]
    ix=defaultdict(dict)
    picks=defaultdict(list)
    for row in windows:
        ix[row["arm"]][key(row)]=row
    for s in states:
        picks[s["arm"],key(s)].append(s["state_id"])
    result=[]
    for arm in ("No-Analytic-Quota","No-Thermal-Risk","Energy-Only-Beam","Clustered-Assignment"):
        for k in sorted(set(ix["Full"])|set(ix[arm])):
            a,b=ix["Full"].get(k,{}),ix[arm].get(k,{})
            x,y=picks["Full",k],picks[arm,k]
            both=bool(x and y)
            result.append(dict(case=k[0],rep=k[1],width=k[2],window=k[3],retained="Full",removed=arm,
                retained_beam_observed=int(bool(x)),removed_beam_observed=int(bool(y)),
                both_retained=int(both),same_parent_ids=int(a["parent_set_sha256"]==b["parent_set_sha256"]) if a and b else None,
                same_parent_frequency_slots=int(a["parent_frequency_slots_sha256"]==b["parent_frequency_slots_sha256"]) if a and b else None,
                same_valid_count=int(a["valid"]==b["valid"]) if a and b else None,
                full_count=len(x) if x else None,other_count=len(y) if y else None,
                common_states=len(set(x)&set(y)) if both else None,
                equal_order=int(x==y) if both else None,equal_set=int(set(x)==set(y)) if both else None))
    write("retention_pairs",result,("case","rep","width","window","retained","removed","both_retained","equal_set"))


def main():
    windows,states,widths,phases,summary=[],[],[],[],[]
    with (TABLES/"candidate_frequency.csv.gz").open("wb") as stream:
        with gzip.GzipFile(filename="",fileobj=stream,mode="wb",mtime=0,compresslevel=5) as packed:
            with io.TextIOWrapper(packed,encoding="utf8",newline="") as file:
                freq=csv.DictWriter(file,fieldnames=("case","arm","rep","width","window","g","n","groups","slots",
                    "duplicate","checked","timing","valid","generation_s","evaluation_s"),lineterminator="\n")
                freq.writeheader()
                for cell in read("cells"):
                    c,a,r=unit(cell)
                    folder=OUT/"audit"/c/f"r{r}-{a}"
                    def log(name):
                        return records(folder/(name+".jsonl.gz"))
                    search=log("search")
                    win,keep,completed,sort_retain=candidates(cell,log("candidate_groups"),log("beam"),search,freq)
                    windows.extend(win)
                    states.extend(keep)
                    widths.extend(completed)
                    phases.append(phase_account(cell,search,log("refine"),log("optimization"),sort_retain))
                    counts=json.loads(cell["status_counts"])
                    summary.append(dict(case=c,arm=a,rep=r,quota_slots=sum(v["slots"] for v in win),
                        duplicate=sum(v["duplicate"] for v in win),timing_invalid=sum(v["timing"] for v in win),
                        valid=sum(v["valid"] for v in win),certified=cell["certs"],safe_certified=cell["safe_certs"],
                        hot_certified=counts.get("HOT",0),outside_model_certified=counts.get("OUT_OF_MODEL",0),
                        max_thermal_excess_C=cell["max_thermal_excess_C"],construction_attempts=len(completed),
                        construction_completed=sum(v["complete"] for v in completed)))
    write("candidate_windows",windows,("case","arm","rep","width","window","groups","slots","valid","retained","pool"))
    write("retained_states",states,("case","arm","rep","width","window","state_id","parent","predicted_peak_C","slack_ms"))
    retention_pairs(windows,states)
    write("construction_widths",widths,("case","arm","rep","width","begin_t","end_t","complete","terminals"))
    write("candidate_cells",summary,("case","arm","rep","timing_invalid","valid","hot_certified"))
    write("stage_ledger",phases,("case","arm","rep","charged_s","construct","sort_retain","cert_and_write","dp"))
    totals=[]
    for a in ARMS:
        sub=[p for p in phases if p["arm"]==a]
        totals.append(dict(arm=a,started=len(sub),**{n:sum(p[n] for p in sub) for n in
             ("charged_s","construct","sort_retain","cert_and_write","dp","selection","handoff","instance","other")}))
    write("stage_totals",totals)


if __name__=="__main__":
    main()
