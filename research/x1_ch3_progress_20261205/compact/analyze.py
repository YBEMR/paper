"""Compare matched full-flow receipts; enforce coverage and per-class quality gates."""
import csv
import json
import sys
from collections import defaultdict
from statistics import mean,median
from study import HERE,CFG,table,read,path_for,references,condition,evidence,inherited
from controls import ROWS,config,signature,registry,target


def write(name,rows):
    with (HERE/name).open("w",encoding="utf8",newline="") as f:
        out=csv.DictWriter(f,fieldnames=list(dict.fromkeys(k for r in rows for k in r)),lineterminator="\n")
        out.writeheader();out.writerows(rows)


def compare(ref,new,tag,arm,group,origin,classes):
    assert new["jobs_hash"]==ref["jobs_hash"],tag
    old=float(ref["J"]) if ref.get("J") else None
    value=float(new["J"]) if new.get("J") else None
    assert (value is not None)==(new["status"]=="safe")
    return dict(panel=group,tag=tag,arm=arm,classes=classes,full_status=ref["status"],status=new["status"],
                full_J=old,J=value,increase_pct=100*(value/old-1) if value and old else None,
                full_winner=ref.get("winner"),winner=new.get("winner"),jobs_hash=ref["jobs_hash"],
                full_peak_C=ref.get("peak_C"),peak_C=new.get("peak_C"),upper_C=new.get("upper_C"),
                attempts=new.get("attempts"),seeds=new.get("seeds"),nominations=new.get("nominations"),
                certificates=new.get("certificates"),source=origin)


def resolve(refs,tag,arm,panel):
    ref=refs[tag];d=len(condition(tag)["counts"][0])
    path=evidence(tag,arm)
    if path:
        r=read(path)
        assert signature(r["case"])==signature(condition(tag))
        return compare(ref,r,tag,arm,panel,path.relative_to(HERE).as_posix(),d)
    if arm=="Adaptive" or inherited(tag,arm):
        return compare(ref,ref,tag,arm,panel,"ea52538/synthesis:" + tag,d)
    return None


def controls(refs,arm):
    rows=[]
    for r in ROWS:
        c=config(r);tag=registry().get(signature(c))
        if tag:
            m=resolve(refs,tag,arm,"controlled")
            if m:
                assert m["full_winner"]==r["winner"] and m["jobs_hash"]==r["jobs_hash"]
                rows.append(dict(m,tag=r["run"]))
            continue
        source=target(r["run"],arm)
        if not source.exists() and arm=="Mixed":source=target(r["run"],"MixedPrefix")
        if source.exists():
            rows.append(compare(r,read(source),r["run"],arm,"controlled",source.relative_to(HERE).as_posix(),2))
        elif arm in ("Lean","LeanPrefix","KeepAnchors","Adaptive"):
            assert not 1<len(set(map(tuple,c["counts"])))<len(c["counts"])
            rows.append(compare(r,r,r["run"],arm,"controlled","ea52538/synthesis/controlled.csv",2))
    return rows


def measurements():
    refs=references()
    panels={"development":CFG["development"],"challenge":CFG["challenge"],
            "formal":[r["case"] for r in table("synthesis/regression.csv")],
            "thermal":[k for k in refs if "@" in k and k!="alternate_8@52.9"],
            "mixed_thermal":["alternate_8@52.9"],
            "prior_holdout":[r["case"] for r in table("synthesis/holdout.csv") if r["arm"]=="Adaptive"]}
    rows=[];summaries=[];decisions={}
    for arm in CFG["order"]:
        eligible=True;complete=True
        for panel,tags in list(panels.items())+[("controlled",[r["run"] for r in ROWS])]:
            measured=controls(refs,arm) if panel=="controlled" else [
                m for t in tags if (m:=resolve(refs,t,arm,panel)) is not None]
            rows+=measured
            complete &= len(measured)==len(tags)
            for dim in (2,4):
                subset=[r for r in measured if r["classes"]==dim]
                if not subset:continue
                paired=[r["increase_pct"] for r in subset if r["increase_pct"] is not None]
                lost=sum(r["full_status"]=="safe" and r["status"]!="safe" for r in subset)
                avg=mean(paired) if paired else None
                worst=max(paired) if paired else None
                passed=not lost and (avg is None or avg<=CFG["acceptance"]["mean_increase_pct"]) and (worst is None or worst<=CFG["acceptance"]["max_increase_pct"])
                eligible &= passed
                summaries.append(dict(arm=arm,panel=panel,classes=dim,observed=len(subset),paired=len(paired),
                              full_safe=sum(r["full_status"]=="safe" for r in subset),safe=sum(r["status"]=="safe" for r in subset),
                              lost=lost,mean_increase_pct=avg,worst_increase_pct=worst,pass_observed=bool(passed)))
        decisions[arm]=(bool(eligible),bool(complete))
    return rows,summaries,decisions


def lock():
    rows,sums,decisions=measurements()
    selected=next(arm for arm in CFG["order"] if decisions[arm]==(True,True))
    for arm in CFG["order"][:CFG["order"].index(selected)]:
        assert not decisions[arm][0],("Simpler candidate still unresolved",arm)
    path=HERE/"selection.json"
    result=dict(baseline=CFG["base"],selected=selected,decisions={k:dict(pass_observed=v[0],complete=v[1]) for k,v in decisions.items()},
                decision_set="development, challenge, 88 registered, 14 critical limits, mixed heat, 4 prior holdouts, 18 controlled; no new holdout")
    if path.exists():assert json.loads(path.read_bytes())["selected"]==selected
    path.write_bytes((json.dumps(result,indent=2)+"\n").encode())
    write("screen.csv",[r for r in rows if r["panel"] in ("development","challenge")])
    write("comparison.csv",sums)
    write("regression.csv",[r for r in rows if r["arm"]==selected and r["panel"] not in ("development","challenge")])
    print(selected,decisions,flush=True)
    return selected


def finish():
    arm=json.loads((HERE/"selection.json").read_bytes())["selected"]
    hold=[]
    for t in CFG["holdouts"]:
        ref=read(path_for(t,"Adaptive",0));r=read(path_for(t,arm,0))
        hold.append(compare(ref,r,t,arm,"new_holdout",path_for(t,arm,0).relative_to(HERE).as_posix(),len(r["case"]["counts"][0])))
    for d in (2,4):
        sub=[r for r in hold if r["classes"]==d]
        assert all(r["status"]=="safe" for r in sub)
        pct=[r["increase_pct"] for r in sub]
        assert max(pct)<=CFG["acceptance"]["max_increase_pct"] and mean(pct)<=CFG["acceptance"]["mean_increase_pct"]
    write("holdout.csv",hold)
    new_by_tag={r["tag"]:r for r in hold}
    raw=[];summary=[]
    for t in CFG["timing"]["cases"]:
        for a in ("Adaptive",arm):
            runs=[read(path_for(t,a,i)) for i in range(1,CFG["timing"]["reps"]+1)]
            quality=(new_by_tag[t] if t in new_by_tag else resolve(references(),t,a,"check"))
            expected=quality["full_winner" if a=="Adaptive" else "winner"]
            assert all(r["winner"]==expected for r in runs)
            for r in runs:
                raw.append(dict(tag=t,arm=a,rep=r["rep"],status=r["status"],winner=r["winner"],J=r["J"],wall_s=r["wall_s"],
                                first_safe_s=r["first_safe_s"],**r["stages"]))
            summary.append(dict(tag=t,arm=a,repeats=len(runs),median_s=median(r["wall_s"] for r in runs),
                                first_safe_median_s=median(r["first_safe_s"] for r in runs),
                                min_s=min(r["wall_s"] for r in runs),max_s=max(r["wall_s"] for r in runs)))
    write("timing.csv",raw);write("timing_summary.csv",summary)


if __name__=="__main__":
    if sys.argv[1]=="select":lock()
    elif sys.argv[1]=="finish":finish()
    else:raise ValueError(sys.argv[1])
