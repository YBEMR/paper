"""Reconstruct resource occupancy, deadline slack and domain frequencies for actual representatives."""
from bisect import bisect_right
from fractions import Fraction
from itertools import groupby
from statistics import median
import hashlib
import json
import tarfile
import zlib

from mix_data import HERE,OUT,PREVIOUS,data,read_csv,read_json,registration,write

DOMAINS=("cpu","gpu","npu")
UNIT_DOMAINS=("cpu","cpu","gpu","npu")
UNIT_NAMES=("cpu1","cpu2","gpu","npu")


def extract(folder,files,loc):
    name,member=loc
    if name not in files:
        files[name]=tarfile.open(folder/name)
    return zlib.decompress(files[name].extractfile(member).read())


def reconstruct(row,obj,req,plan,cert,frequencies,durations):
    pct=int(row["mix_pct"])
    meta={k:row[k] for k in ("mix_pct","case","arm","rep","plan","requests")}
    horizon=obj["horizon_ticks"]
    assert cert["metrics"]["status"]=="SAFE" and plan["case"]==obj["case"]
    assert len(plan["rows"])==3*len(req)==3*obj["requests"]
    frequency_rows=[]
    switches=cert["switches"]
    assert len(switches)==cert["metrics"]["switch_count"]
    boundaries={}
    restricted={}
    for i,domain in enumerate(DOMAINS):
        domain_sw=sorted(s for s in switches if s[2]==i)
        previous_t=previous_k=0
        residence={k:0 for d,k in frequencies if d==domain}
        switching={k:0 for k in residence}
        ends=[0]
        states=[0]
        starts=[]
        for begin,end,_,old,new in domain_sw:
            assert old==previous_k and previous_t<=begin<end<=horizon and end-begin==5
            residence[old]+=end-previous_t
            switching[old]+=end-begin
            starts.append(begin);ends.append(end);states.append(new)
            previous_t,previous_k=end,new
        residence[previous_k]+=horizon-previous_t
        assert sum(residence.values())==horizon
        mean_freq=sum(float(frequencies[domain,k])*dt for k,dt in residence.items())/horizon
        boundaries[domain]=(ends,states)
        restricted[domain]=(starts,[s[1] for s in domain_sw])
        for k,dt in residence.items():
            frequency_rows.append(dict(**meta,domain=domain,opp_index=k,frequency_GHz=float(frequencies[domain,k]),
                    residency_s=dt/10000,transition_s=switching[k]/10000,horizon_s=horizon/10000,
                    domain_switch_count=len(domain_sw),mean_residency_GHz=mean_freq))
    occupied=[[] for _ in UNIT_DOMAINS]
    slack=[]
    for j,request in enumerate(req):
        previous_end=int(request["release_tick"])
        for i,task in enumerate(("pre","main","post")):
            unit,k,start=plan["rows"][3*j+i]
            domain=UNIT_DOMAINS[unit]
            end=start+durations[request["kind"]+"."+task,domain,k]
            assert previous_end<=start<end<=horizon
            ends,states=boundaries[domain]
            assert states[bisect_right(ends,start)-1]==k
            starts,stops=restricted[domain]
            jnext=bisect_right(stops,start)
            assert jnext==len(starts) or starts[jnext]>=end
            occupied[unit].append((start,end))
            previous_end=end
        assert previous_end<=int(request["deadline_tick"])
        slack.append(float(Fraction(request["deadline_ms"])-Fraction(previous_end,10)))
    busy={}
    for unit,segments in zip(UNIT_NAMES,occupied):
        segments.sort()
        assert all(a[1]<=b[0] for a,b in zip(segments,segments[1:]))
        busy[unit+"_busy_fraction"]=sum(e-s for s,e in segments)/horizon
    assert abs(min(slack)-float(row["slack_ms"]))<1e-8
    diag=dict(**meta,has_safe=1,thermal_margin_C=80-float(row["peak_C"]),
              peak_upper_C=row["peak_C"],min_deadline_slack_ms=min(slack),median_deadline_slack_ms=median(slack),
              stages=3*len(req),switch_count=len(switches),**busy)
    return frequency_rows,diag


def main():
    frequencies={}
    durations={}
    for r in read_csv(HERE/"config/diagnostic_profiles.csv"):
        d,k=r["domain"],int(r["opp_index"])
        freq=Fraction(r["frequency_GHz_exact"])
        assert (d,k) not in frequencies or frequencies[d,k]==freq
        frequencies[d,k]=freq
        durations[r["stage"],d,k]=int(r["duration_ticks"])
    assert [sum(d==dom for d,k in frequencies) for dom in DOMAINS]==[3,10,3]
    profiles={(r["stage"],r["domain"],int(r["opp_index"])):r for r in read_csv(HERE/"config/diagnostic_profiles.csv")}
    cases=registration()
    records,diagnostics=[],[]
    allocations,device_rows=[],[]
    reps=sorted(data("representatives"),key=lambda r:(int(r["mix_pct"]),r["case"],r["arm"]))
    for (pct,c),rows in groupby(reps,key=lambda r:(int(r["mix_pct"]),r["case"])):
        obj=cases[pct,c]
        req=read_csv(HERE/"inputs/inputs"/obj["input"])
        folder=OUT/"physical"/f"A{pct}"/c
        index=read_json(folder/"index.json")
        files={}
        try:
            for row in rows:
                if not row["plan"]:
                    diagnostics.append(dict(mix_pct=pct,case=c,arm=row["arm"],requests=len(req),has_safe=0))
                    continue
                key=row["plan"]
                p=extract(folder,files,(index["plans"][key]["archive"],key+"/plan"))
                v=extract(folder,files,index["certificates"][row["certificate_sha256"]])
                assert hashlib.sha256(p.strip()).hexdigest()==key
                assert hashlib.sha256(v).hexdigest()==row["certificate_sha256"] and json.loads(v)["plan_sha256"]==key
                fr,diag=reconstruct(row,obj,req,json.loads(p),json.loads(v),frequencies,durations)
                from mix_devices import device_observations
                ar,dev=device_observations(row,obj,req,json.loads(p),cert=json.loads(v),folder=folder,index=index,
                                          files=files,profiles=profiles,frequency=fr)
                allocations.extend(ar);device_rows.extend(dev)
                records.extend(fr); diagnostics.append(diag)
        finally:
            for f in files.values():
                f.close()
    write("frequency_residency",records,("mix_pct","case","arm","domain","opp_index","frequency_GHz","residency_s"))
    write("device_allocation",allocations,("mix_pct","case","arm","kind","device","requests_on_device"))
    write("device_activity",device_rows,("mix_pct","case","arm","device","activity_J"))
    write("constraints",diagnostics,("mix_pct","case","arm","has_safe"))
    assert len(diagnostics)==252 and len(records)==16*sum(r["has_safe"] for r in diagnostics)


if __name__=="__main__":
    main()

