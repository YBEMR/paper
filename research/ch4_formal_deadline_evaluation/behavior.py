"""Summarize certified request timing and frequency residence without writing request-level data."""
from collections import Counter, defaultdict
import csv
from fractions import Fraction
from hashlib import sha256
from itertools import combinations
import json
from statistics import mean, median

from analyze import ARMS, OUT, data, key, table
from registered import HERE, LEVELS, REG, REGISTRATION, parse
from restore import read_archive

DOMAINS=("cpu","gpu","npu")
UNITS=("cpu","cpu","gpu","npu")


def profiles():
    frequency,durations={},{}
    with (REG.parent/"config/diagnostic_profiles.csv").open(encoding="utf8",newline="") as f:
        for row in csv.DictReader(f):
            dom,k=row["domain"],int(row["opp_index"])
            hz=Fraction(row["frequency_GHz_exact"])
            assert frequency.get((dom,k),hz)==hz
            frequency[dom,k]=hz
            durations[row["stage"],dom,k]=int(row["duration_ticks"])
    assert [sum(dom==name for dom,k in frequency) for name in DOMAINS]==[3,10,3]
    return frequency,durations


def residence(cert, horizon, freq):
    out={}
    for i,dom in enumerate(DOMAINS):
        cursor=rate=0
        ticks=Counter()
        for begin,end,_,old,new in sorted(s for s in cert["switches"] if s[2]==i):
            assert old==rate and cursor<=begin<end<=horizon and end-begin==5
            assert (dom,new) in freq
            ticks[rate]+=end-cursor
            cursor,rate=end,new
        ticks[rate]+=horizon-cursor
        assert sum(ticks.values())==horizon
        out[dom+"_mean_GHz"]=float(sum(freq[dom,k]*n for k,n in ticks.items())/horizon)
        out[dom+"_min_opp_share"]=ticks[0]/horizon
    return out


def reconstruct(obj,plan,cert,freq,durations):
    pstatus=cert["metrics"]
    assert pstatus["status"]=="SAFE" and plan["case"]==obj["case"]
    raw=(REG/"inputs"/obj["input"]).read_bytes()
    assert sha256(raw).hexdigest()==obj["input_sha256"]
    req=parse(raw,obj["deadline_ms"])
    entries=plan["rows"]
    assert len(entries)==3*len(req)==3*obj["requests"]
    waits,queues,responses,slacks=[],[],[],[]
    for i,r in enumerate(req):
        assert r["request"]==i
        cursor=r["release_tick"]
        service=0
        for j,stage in enumerate(("pre","main","post")):
            u,k,start=entries[3*i+j]
            length=durations[r["kind"]+"."+stage,UNITS[u],k]
            assert cursor<=start and length>0
            cursor=start+length
            service+=length
        assert cursor<=r["deadline_tick"]<=obj["horizon_ticks"]
        response=Fraction(cursor,10)-r["release_ms"]
        wait=response-Fraction(service,10)
        queue=Fraction(entries[3*i][2],10)-r["release_ms"]
        slack=r["deadline_ms"]-Fraction(cursor,10)
        assert wait>=queue>=0 and slack>=0 and response+slack==obj["deadline_ms"]
        waits.append(wait)
        queues.append(queue)
        responses.append(response)
        slacks.append(slack)
    assert abs(float(min(slacks))-pstatus["min_deadline_slack_ms"])<1e-8
    result=dict(requests=len(req),mean_response_ms=float(mean(responses)),mean_initial_queue_ms=float(mean(queues)),
                mean_total_wait_ms=float(mean(waits)),mean_slack_ms=float(mean(slacks)),min_slack_ms=float(min(slacks)),
                mean_response_ratio=float(mean(responses)/obj["deadline_ms"]))
    result.update(residence(cert,obj["horizon_ticks"],freq))
    result.update(dict(zip(("peak_CPU1_C","peak_CPU2_C","peak_GPU_C","peak_NPU_C"),pstatus["peak_hi"],strict=True)))
    return result


def main():
    freq,durations=profiles()
    fixed_steps={}
    for r in data.read("steps"):
        ident=key(r)
        if ident not in fixed_steps or float(r["t"])>float(fixed_steps[ident]["t"]):
            fixed_steps[ident]=r
    valid=defaultdict(list)
    for row in data.read("cells"):
        if row["safe"]=="1":
            ident=key(row)
            step=fixed_steps[ident]
            assert (step["plan"],step["J"],step["t"])==(row["plan"],row["J"],row["last_s"])
            valid[ident[:3]].append(step)
    outputs=[]
    for name,d in sorted(k for k in REGISTRATION if k[0]!="NEUTRAL"):
        obj=REGISTRATION[name,d]
        folder=OUT/f"D{d}"/"evidence"/f"{name}.tar.gz"
        archive=read_archive(folder) if folder.exists() else {}
        for arm in ARMS:
            members=valid[d,name,arm]
            meta=dict(deadline_ms=d,case=name,arm=arm,safe_repeats=len(members),reliable=int(len(members)>=2))
            if not members:
                outputs.append(meta)
                continue
            m=median(float(r["J"]) for r in members)
            s=min(members,key=lambda r:(abs(float(r["J"])-m),int(r["rep"]),r["plan"]))
            plan,cert=archive[f"plans/{s['plan']}.json"],archive[f"certificates/{s['certificate_sha256']}.json"]
            assert sha256(plan.strip()).hexdigest()==s["plan"] and sha256(cert).hexdigest()==s["certificate_sha256"]
            doc=json.loads(cert)
            assert doc["plan_sha256"]==s["plan"] and doc["metrics"]["E_J"]==float(s["J"])
            outputs.append(dict(**meta,rep=int(s["rep"]),plan=s["plan"],median_energy_J=m,
                                representative_J=float(s["J"]),**reconstruct(obj,json.loads(plan),doc,freq,durations)))
    index={(r["deadline_ms"],r["case"],r["arm"]):r for r in outputs}
    pairs=[]
    shared=set.intersection(*({r["case"] for r in outputs if r["arm"]==a and r["deadline_ms"]==d and r["reliable"]}
                              for a in ARMS for d in LEVELS))
    metrics=("median_energy_J","mean_response_ms","mean_slack_ms","gpu_mean_GHz","npu_mean_GHz",
             "cpu_min_opp_share","gpu_min_opp_share","npu_min_opp_share")
    for arm in ARMS:
        eligible={d:{r["case"] for r in outputs if r["arm"]==arm and r["deadline_ms"]==d and r["reliable"]} for d in LEVELS}
        fixed=set.intersection(*eligible.values())
        for d,e in combinations(LEVELS,2):
            for c in sorted(eligible[d]&eligible[e]):
                left,right=index[d,c,arm],index[e,c,arm]
                effects={"delta_"+m:right[m]-left[m] for m in metrics}
                effects["energy_change_pct"]=100*(right["median_energy_J"]/left["median_energy_J"]-1)
                pairs.append(dict(arm=arm,from_ms=d,to_ms=e,case=c,fixed_all_deadlines=int(c in fixed),fixed_all_methods=int(c in shared),**effects))
    aggregate=[]
    for arm in ARMS:
        for d,e in combinations(LEVELS,2):
            group=[r for r in pairs if (r["arm"],r["from_ms"],r["to_ms"])==(arm,d,e)]
            fixed=[r for r in group if r["fixed_all_deadlines"]]
            common=[r for r in group if r["fixed_all_methods"]]
            assert len(common)==len(shared)
            summary=dict(arm=arm,from_ms=d,to_ms=e,matched=len(group),fixed_matched=len(fixed),shared_matched=len(common))
            for metric in [*("delta_"+m for m in metrics),"energy_change_pct"]:
                summary[metric]=mean(r[metric] for r in group) if group else None
                summary["fixed_"+metric]=mean(r[metric] for r in fixed) if fixed else None
                summary["shared_"+metric]=mean(r[metric] for r in common) if common else None
            aggregate.append(summary)
    table("schedule_behavior",outputs,("deadline_ms","case","arm"))
    table("deadline_pairs",pairs,("arm","from_ms","to_ms","case"))
    table("deadline_pair_summary",aggregate,("arm","from_ms","to_ms"))
    print("Verified",sum(bool(r["safe_repeats"]) for r in outputs),"representative certified schedules")


if __name__=="__main__":
    main()
