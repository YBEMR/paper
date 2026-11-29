"""Replay request completions, stage execution and OPP residence from certified schedules."""
import csv
from bisect import bisect_right
from collections import Counter, defaultdict
from contextlib import ExitStack
from fractions import Fraction
import gzip
import hashlib
import io
import json
from itertools import groupby
from statistics import mean, median
import tarfile
import zlib

from deadline_data import HERE, OUT, TABLES, data, read_csv, read_json, registration, write

DOMAINS = ("cpu","gpu","npu")
UNIT_DOMAIN = ("cpu","cpu","gpu","npu")
UNIT_NAME = ("cpu1","cpu2","gpu","npu")
META = ("deadline_ms","case","arm","rep","plan")
REQUEST_FIELDS = (*META,"request_id","kind","stream","scene","release_ms","finish_ms","response_ms",
                  "response_ratio","slack_ms","slack_ratio","waiting_ms","release_rounding_ms",
                  "pre_wait_ms","main_wait_ms","post_wait_ms","service_ms","inference_device")
STAGE_FIELDS = (*META,"request_id","stage","unit","start_ms","end_ms","opp_index","frequency_GHz")
SWITCH_FIELDS = (*META,"domain","start_ms","end_ms","opp_index","frequency_GHz","state")


def gzip_table(stack, name, fields):
    TABLES.mkdir(parents=True,exist_ok=True)
    raw=stack.enter_context((TABLES/(name+".csv.gz")).open("wb"))
    gz=stack.enter_context(gzip.GzipFile(fileobj=raw,filename="",mode="wb",mtime=0,compresslevel=6))
    out=stack.enter_context(io.TextIOWrapper(gz,encoding="utf8",newline=""))
    writer=csv.DictWriter(out,fieldnames=fields,lineterminator="\n")
    writer.writeheader()
    return writer


def extract(folder, files, loc):
    filename,member=loc
    if filename not in files:
        files[filename]=tarfile.open(folder/filename)
    return zlib.decompress(files[filename].extractfile(member).read())


def profiles():
    frequencies,durations={},{}
    for r in read_csv(HERE/"config/diagnostic_profiles.csv"):
        dom,k=r["domain"],int(r["opp_index"])
        freq=Fraction(r["frequency_GHz_exact"])
        assert frequencies.get((dom,k),freq)==freq
        frequencies[dom,k]=freq
        durations[r["stage"],dom,k]=int(r["duration_ticks"])
    assert [sum(d==dom for d,k in frequencies) for dom in DOMAINS]==[3,10,3]
    return frequencies,durations


def operating_points(cert, horizon, frequencies):
    switching=cert["switches"]
    assert len(switching)==cert["metrics"]["switch_count"]
    intervals={}
    for idx,dom in enumerate(DOMAINS):
        result=[]
        cursor=k=0
        for begin,end,_,old,new in sorted(v for v in switching if v[2]==idx):
            assert old==k and cursor<=begin<end<=horizon and end-begin==5 and old!=new
            assert (dom,new) in frequencies
            if begin>cursor:
                result.append((cursor,begin,k,"residency"))
            result.append((begin,end,old,"switch"))
            cursor,k=end,new
        if cursor<horizon:
            result.append((cursor,horizon,k,"residency"))
        assert result and sum(b-a for a,b,_,_ in result)==horizon
        intervals[dom]=result
    return intervals


def busy_union(segments):
    """A shared CPU domain can be active on both cores at once."""
    if not segments:
        return 0
    merged=[]
    for start,end in sorted(segments):
        if merged and start<=merged[-1][1]:
            merged[-1][1]=max(merged[-1][1],end)
        else:
            merged.append([start,end])
    return sum(end-start for start,end in merged)


def reconstruct(row,obj,requests,plan,cert,frequency,durations,request_writers,stage_writer):
    meta={k:row[k] for k in META}
    relative=int(row["deadline_ms"])
    horizon=obj["horizon_ticks"]
    assert cert["metrics"]["status"]=="SAFE" and plan["case"]==obj["case"]
    assert len(plan["rows"])==3*len(requests)==3*obj["requests"]
    periods=operating_points(cert,horizon,frequency)
    starts={d:[x[0] for x in periods[d]] for d in DOMAINS}
    active=defaultdict(list)
    busy=[[] for _ in UNIT_NAME]
    allocations=Counter()
    waits,responses,slacks=[],[],[]
    last_finish=0
    typical=stage_writer is not None and row["case"] in ("N02","N09","N12")
    for j,req in enumerate(requests):
        release=Fraction(req["release_ms"])
        deadline=Fraction(req["deadline_ms"])
        assert deadline-release==relative and int(req["request"])==j
        boundary=int(req["release_tick"])
        assert 0<=Fraction(boundary,10)-release<Fraction(1,10)
        actual_wait=[]
        service=0
        accel=None
        for i,stage in enumerate(("pre","main","post")):
            unit,k,start=plan["rows"][3*j+i]
            dom=UNIT_DOMAIN[unit]
            end=start+durations[req["kind"]+"."+stage,dom,k]
            assert boundary<=start<end<=horizon
            state=periods[dom][bisect_right(starts[dom],start)-1]
            assert state[0]<=start<end<=state[1] and state[2:]==(k,"residency")
            active[dom,k].append((start,end))
            busy[unit].append((start,end,k))
            actual_wait.append(Fraction(start-boundary,10))
            service+=end-start
            if stage=="main":
                assert dom in ("gpu","npu")
                allocations[dom]+=1
                accel=dom
            if typical:
                stage_writer.writerow(dict(**meta,request_id=j,stage=stage,unit=UNIT_NAME[unit],
                                start_ms=start/10,end_ms=end/10,opp_index=k,frequency_GHz=float(frequency[dom,k])))
            boundary=end
        last_finish=max(last_finish,boundary)
        finish=Fraction(boundary,10)
        rounding=Fraction(int(req["release_tick"]),10)-release
        response=finish-release
        slack=deadline-finish
        waiting=sum(actual_wait)+rounding
        assert boundary<=int(req["deadline_tick"]) and slack>=0 and response+slack==relative
        assert response==waiting+Fraction(service,10)
        req_row=dict(**meta,request_id=j,kind=req["kind"],stream=req["stream"],scene=req["scene"],
                    release_ms=float(release),finish_ms=float(finish),response_ms=float(response),
                    response_ratio=float(response/relative),slack_ms=float(slack),slack_ratio=float(slack/relative),
                    waiting_ms=float(waiting),release_rounding_ms=float(rounding),pre_wait_ms=float(actual_wait[0]),
                    main_wait_ms=float(actual_wait[1]),post_wait_ms=float(actual_wait[2]),service_ms=service/10,
                    inference_device=accel)
        for writer in request_writers:
            writer.writerow(req_row)
        slacks.append(float(slack));responses.append(float(response));waits.append(float(waiting))
    assert abs(min(slacks)-float(row["slack_ms"]))<1e-8 and sum(allocations.values())==len(requests)
    device_rows=[]
    for u,segments in enumerate(busy):
        segments.sort()
        assert all(a[1]<=b[0] for a,b in zip(segments,segments[1:]))
        domain=UNIT_DOMAIN[u]
        transitions=sum(b-a for a,b,k,state in periods[domain] if state=="switch")
        activity=sum(b-a for a,b,_ in segments)
        device_rows.append(dict(**meta,unit=UNIT_NAME[u],domain=domain,active_s=activity/10000,
               idle_s=(horizon-activity-transitions)/10000,transition_s=transitions/10000,horizon_s=horizon/10000))
    freq_rows=[]
    trace_rows=[]
    for dom in DOMAINS:
        residence=Counter()
        transitions=Counter()
        for start,end,k,state in periods[dom]:
            residence[k]+=end-start
            if state=="switch":transitions[k]+=end-start
            if typical:
                trace_rows.append(dict(**meta,domain=dom,start_ms=start/10,end_ms=end/10,opp_index=k,
                                       frequency_GHz=float(frequency[dom,k]),state=state))
        assert sum(residence.values())==horizon
        average=sum(float(frequency[dom,k])*dt for k,dt in residence.items())/horizon
        for d,k in frequency:
            if dom!=d:continue
            activity=busy_union(active[d,k])
            idle=residence[k]-activity-transitions[k]
            assert idle>=0
            freq_rows.append(dict(**meta,domain=d,opp_index=k,frequency_GHz=float(frequency[d,k]),
                       residency_s=residence[k]/10000,active_s=activity/10000,idle_s=idle/10000,
                       transition_s=transitions[k]/10000,horizon_s=horizon/10000,
                       domain_switch_count=sum(s[3]=="switch" for s in periods[d]),mean_residency_GHz=average))
    diag=dict(**meta,requests=len(requests),has_safe=1,reliable=row["reliable"],thermal_margin_C=80-float(row["peak_C"]),
              peak_upper_C=row["peak_C"],min_deadline_slack_ms=min(slacks),mean_deadline_slack_ms=mean(slacks),
              median_deadline_slack_ms=median(slacks),min_slack_ratio=min(slacks)/relative,
              mean_slack_ratio=mean(slacks)/relative,median_slack_ratio=median(slacks)/relative,
              min_response_ms=min(responses),mean_response_ms=mean(responses),median_response_ms=median(responses),
              max_response_ms=max(responses),mean_response_ratio=mean(responses)/relative,
              mean_wait_ms=mean(waits),median_wait_ms=median(waits),max_wait_ms=max(waits),
              last_finish_ms=last_finish/10,gpu_requests=allocations["gpu"],npu_requests=allocations["npu"],
              gpu_fraction=allocations["gpu"]/len(requests),npu_fraction=allocations["npu"]/len(requests),
              stages=3*len(requests),switch_count=len(cert["switches"]),horizon_s=horizon/10000)
    assert len(freq_rows)==16 and len(device_rows)==4
    return diag,freq_rows,device_rows,trace_rows


def main():
    frequency,durations=profiles()
    cases=registration()
    diagnostics,opp,units,switch_trace=[],[],[],[]
    run_diag,run_opp,run_units=[],[],[]
    reps={(int(r["deadline_ms"]),r["case"],r["arm"]):r for r in data("representatives")}
    cells={(int(r["deadline_ms"]),r["case"],r["arm"],int(r["rep"])):r for r in data("cells")}
    with ExitStack() as outputs:
        rw=gzip_table(outputs,"request_metrics",REQUEST_FIELDS)
        all_requests=gzip_table(outputs,"run_request_metrics",REQUEST_FIELDS)
        sw=gzip_table(outputs,"typical_stages",STAGE_FIELDS)
        for (level,case),group in groupby(sorted(data("census"),key=lambda r:(int(r["deadline_ms"]),r["case"],r["arm"],int(r["rep"]))),
                                          key=lambda r:(int(r["deadline_ms"]),r["case"])):
            obj=cases[level,case]
            req=read_csv(HERE/"inputs/inputs"/obj["input"])
            folder=OUT/"physical"/f"D{level}"/case
            index=read_json(folder/"index.json")
            files={}
            try:
                for obs in group:
                    arm=obs["arm"]
                    repeat=int(obs["rep"])
                    selected=reps[level,case,arm]
                    if obs["state"]!="success":
                        run_diag.append(dict(deadline_ms=level,case=case,arm=arm,rep=repeat,state=obs["state"],
                                  has_safe=0,requests=len(req),reason=obs["reason"]))
                        continue
                    r=cells[level,case,arm,repeat]
                    r["reliable"]=selected["reliable"]
                    is_selected=selected["rep"]==r["rep"]
                    key=r["plan"]
                    p=extract(folder,files,(index["plans"][key]["archive"],key+"/plan"))
                    v=extract(folder,files,index["certificates"][r["certificate_sha256"]])
                    assert hashlib.sha256(p.strip()).hexdigest()==key and hashlib.sha256(v).hexdigest()==r["certificate_sha256"]
                    cert=json.loads(v)
                    assert cert["plan_sha256"]==key
                    diag,fr,dev,tr=reconstruct(r,obj,req,json.loads(p),cert,frequency,durations,
                                         [all_requests,rw] if is_selected else [all_requests],sw if is_selected else None)
                    run_diag.append(dict(**diag,state="success",reason=obs["reason"]))
                    run_opp.extend(fr);run_units.extend(dev)
                    if is_selected:
                        assert selected["plan"]==key and selected["certificate_sha256"]==r["certificate_sha256"]
                        diagnostics.append(diag);opp.extend(fr);units.extend(dev);switch_trace.extend(tr)
            finally:
                for f in files.values():f.close()
    for (level,case,arm),r in reps.items():
        if not r["plan"]:
            diagnostics.append(dict(deadline_ms=level,case=case,arm=arm,requests=r["requests"],has_safe=0,reliable=0))
    diagnostics.sort(key=lambda r:(int(r["deadline_ms"]),r["case"],r["arm"]))
    write("run_constraints",run_diag,(*META,"state","has_safe","reason"))
    write("run_frequency_residency",run_opp,(*META,"domain","opp_index","frequency_GHz","residency_s","active_s","idle_s","transition_s","horizon_s"))
    write("run_device_activity",run_units,(*META,"unit","domain","active_s","idle_s","transition_s","horizon_s"))
    assert len(run_diag)==756
    write("frequency_residency",opp,(*META,"domain","opp_index","frequency_GHz","residency_s","active_s","idle_s","transition_s","horizon_s"))
    write("device_activity",units,(*META,"unit","domain","active_s","idle_s","transition_s","horizon_s"))
    write("typical_frequency",switch_trace,SWITCH_FIELDS)
    write("constraints",diagnostics,(*META,"has_safe","reliable"))
    assert len(diagnostics)==252


if __name__=="__main__":
    main()
