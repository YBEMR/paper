"""Disjoint wall-time intervals from the actual online logs, with nested GA work removed."""
import gzip,json,collections
from evaluate import OUT,ARMS,read,write
from verify import log

def main():
    units=[];failure=[];tallies=[];modes=[]
    for r in read("cells"):
        case,arm,i=r["case"],r["arm"],r["rep"]
        d=OUT/"audit"/case/f"r{i}-{arm}"
        cap=int(r["cap"]);end=float(r["charged_s"])
        sc,early,tail,ps=[log(d/(s+".jsonl.gz")) for s in ("search","early","refine","pause")]
        first=float(r["first_s"]) if r["first_s"] else None
        split=cap-(5 if cap==60 else 3)
        search_end=min(end,split) if arm in ARMS[:3] and first and first<split else end
        # Interval unions below prevent double charging certificate work nested inside GA.
        ranges=[];kernels=[];truncated=[]
        def add(stream,stop,mapping):
            active={}
            for e in stream:
                t=e["t"]
                if t>stop:continue
                name=e.get("task")
                if name in mapping and e["event"]=="begin":active[name]=t
                close="search_cert" if e["event"]=="certificate" and "search_cert" in active else name if e["event"]=="end" else None
                if close in active:
                    b=active.pop(close)
                    ranges.append((b,t,mapping[close]))
                    if "kernel_s" in e and close in ("search_cert","dp_cert"):
                        kernels.append(float(e["kernel_s"]))
            for name,t in active.items():
                if stop>t:
                    ranges.append((t,stop,mapping[name]));truncated.append(name)
        add(sc,search_end,{"instance":"instance","construct":"construct_and_score","search_cert":"cert_and_write","ga_setup":"ga_handoff","ga_search":"genetic","optimization":"literature_adjustment"})
        for stream,stop in ((early,min(end,ps[0]["until"]) if ps else 0),(tail,end)):
            add(stream,stop,{"dp_cert":"cert_and_write","selection":"selection","handoff":"map_handoff"})
        for p in list(d.glob("map*/events.jsonl.gz"))+list(d.glob("early/events.jsonl.gz")):
            for e in log(p):
                if e.get("kind")=="dp" and e["t"]<=end:
                    ranges.append((max(0,e["t"]-e["elapsed_s"]),e["t"],"completed_dp"))
        boundaries=sorted({0,end,*[v for lo,hi,_ in ranges for v in (lo,hi)]})
        priority=("cert_and_write","completed_dp","construct_and_score","instance","map_handoff","selection","ga_handoff","genetic","literature_adjustment","unattributed")
        times=dict.fromkeys(priority,0.)
        for l,h in zip(boundaries,boundaries[1:]):
            mid=(l+h)/2
            active={name for lo,hi,name in ranges if lo<=mid<hi}
            name=next((n for n in priority if n in active),"unattributed")
            times[name]+=h-l
        assert abs(sum(times.values())-end)<1e-6
        units.append(dict(case=case,arm=arm,rep=i,actual_wall_s=float(r["wall_s"]),charged_s=end,**times,known_kernel_s=sum(kernels) if kernels else None,kernel_observations=len(kernels),interrupted_intervals=",".join(truncated)))
        nat=next((e.get("result",{}) for e in reversed(sc) if e["event"]=="natural"),{})
        stats=nat.get("stats",{})
        if not int(r["safe"]):
            outcome=r["outcome"]
            if outcome=="certificate deadline" and int(r["hot_certs"]):
                outcome="all delivered HOT; next certificate interrupted"
            failure.append(dict(case=case,arm=arm,rep=i,outcome=outcome,stop=r["stop"],hot_certificates=r["hot_certs"],last_event=sc[-1]["event"] if sc else None,last_task=sc[-1].get("task") if sc else None,missing_stages=nat.get("missing_stages"),failed_window=stats.get("failed_window"),first_unplaced=stats.get("first_unplaced_index"),timing_reject=stats.get("timing_reject"),thermal_reject=stats.get("thermal_reject"),native_stats=json.dumps(stats,sort_keys=True)))
    write("stage_ledger",units)
    if failure:write("failures",failure)
    for a in ARMS:
        rows=[x for x in units if x["arm"]==a]
        tallies.append(dict(arm=a,started=len(rows),**{k:sum(x[k] for x in rows) for k in ("actual_wall_s","charged_s",*priority)},known_kernel_s=sum(x["known_kernel_s"] or 0 for x in rows) if any(x["kernel_observations"] for x in rows) else None,kernel_observations=sum(x["kernel_observations"] for x in rows)))
        counts=collections.Counter(r["outcome"] for r in failure if r["arm"]==a)
        modes.extend(dict(arm=a,outcome=k,count=n) for k,n in counts.items())
    write("stage_totals",tallies)
    if modes:write("failure_summary",modes)
if __name__=="__main__":main()

