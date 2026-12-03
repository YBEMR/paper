"""Shared finite schedule library and fair ordinary/greedy/joint comparison."""

import argparse
from collections import defaultdict,Counter
from hashlib import sha256
from itertools import product
import json

import numpy as np

from engine import (Action, CASES, EPS, FLOWS, OUT, dynamic, fixed, ledger, make_stream, metrics,
                    setup, save, csv_rows)
from thermal import Thermal, cert, independent, readings
from templates import saved_action
from sweep import action_row
from event import menu

DRAIN=.16


def gate(output):
    counts=csv_rows(output/"constant_counts.csv")
    templ=csv_rows(output/"template_counts.csv")
    applicable=any(r["profile"] in ("B","C") and r["case"]!="P4"
                   and (int(r["long_safe"])>0 or (int(r["screened"])>int(r["long_safe"]))) for r in counts)
    applicable |= any(r["case"]!="P4" and int(r["safe_start_and_period"])>0 for r in templ)
    return applicable,templ


def choices(case,profile,el,net,bypass,output):
    stats=csv_rows(output/f"constant_{case['case_id']}.csv.gz")
    steady=[r for r in stats if r["profile"]==profile and r["inherited_envelope_ok"]=="1"
            and r["periodic"] in ("hot","safe","unresolved")]
    good=[r for r in steady if r["periodic"]==r["startup_status"]=="safe"]
    heavy=[action_row(min(steady,key=lambda r:float(r["energy_j"])))] if steady else []
    if good:
        heavy.append(action_row(min(good,key=lambda r:float(r["energy_j"]))))
    if steady:
        heavy.append(action_row(min(steady,key=lambda r:float(r["hot_hi"]))))
    out={60:list(dict.fromkeys(heavy))[:2]}
    for load in (20,40):
        m,_=menu(el,load,net,bypass)
        out[load]=list(dict.fromkeys(Action(*t.freq,*t.quotas) for t in m.values()))[:2]
    return out


def command_list(stream,phases,options,template_rows,mixed_check=False):
    # Decisions occur on the registered planning grid. Where a release-window
    # straddles a workload boundary, both cohorts retain their own quota ratios.
    groups=[]
    load_changes=[]
    t=0.
    for load,duration in phases:
        if t>0:
            load_changes.append(t)
        groups.append((t,load))
        if load==60 and duration>=20:
            groups.append((t+duration/2,load))
        t+=duration
    starts=np.array([t for t,_ in groups])
    times=[0.,*(x for x in np.arange(stream.phase,stream.horizon,2.) if x>EPS)]
    choices_by_epoch=[options[l] for _,l in groups]
    if any(not items for items in choices_by_epoch):
        return []
    def bake(actions,pair=None,preset_mixed=False):
        issued=[]
        for i,t in enumerate(times):
            next_cut=times[i+1] if i+1<len(times) else stream.horizon
            effective=t
            if preset_mixed:
                effective=next((x for x in load_changes if t+EPS<x<next_cut-EPS),t)
            epoch=np.searchsorted(starts,effective+EPS,side="right")-1
            load=groups[epoch][1]
            current=pair[i%2] if pair and load==60 else actions[epoch]
            issued.append((t,{r:(current if r==load else Action(*current.freq,*(
                (options[r][0].a,options[r][0].b) if options[r] else (0,0)))) for r in options}))
        return issued
    proposed=[(bake(seq,preset_mixed=use_next),0.) for seq in product(*choices_by_epoch)
              for use_next in ([False,True] if mixed_check else [False])]
    if 60 in [l for l,_ in groups]:
        for a,b,phase in template_rows:
            proposed.append((bake([seq[0] for seq in choices_by_epoch],(a,b)),phase))
    result={}
    for issued,phase in proposed:
        key=(phase,tuple(tuple(cmd[r].text for r in sorted(cmd)) for _,cmd in issued))
        result.setdefault(key,(issued,phase))
    return list(result.items())


def slice_ledger(L,left,right):
    a,b,q=L
    p=np.searchsorted(b,left+1e-12,side="right")
    z=np.searchsorted(a,right-1e-12,side="left")
    return np.maximum(a[p:z],left),np.minimum(b[p:z],right),q[p:z]


def evaluate_plan(s,th,edges,keep=False,cold=False):
    L=ledger(s,th.el,th.bypass,0,float(edges[-1]))
    state=th.initial.copy()
    lo,hi=th.to_temp(state),th.to_temp(state)
    power,e=0.,0.
    windows,chart=[],[]
    for a,b in zip(edges,edges[1:]):
        sub=slice_ledger(L,a,b)
        initial=th.to_temp(state)
        state,l,h,j,v=th.run(sub,state,keep)
        p=float(np.max(sub[2].sum(axis=1)))
        lo,hi=np.maximum(lo,l),np.maximum(hi,h)
        power,e=max(power,p),e+j
        cold_status=None
        if cold:
            _,cold_lo,cold_hi,_,_=th.run(sub)
            cold_status=cert(cold_lo,cold_hi,p)
        windows.append((j,cert(l,h,p),max(h[:3]),h[4],initial,state.copy(),p,cold_status))
        if keep:
            flat=np.r_[a,sub[1]]
            samples=np.unique(np.r_[np.linspace(0,len(flat)-1,12,dtype=int),np.argmax(v[:,:3].max(axis=1)),np.argmax(v[:,4])])
            chart.extend((flat[i],*v[i]) for i in samples)
    return readings(lo,hi,power,e),windows,chart


def prefix_greedy(plans):
    indices=list(range(len(plans)))
    length=len(plans[0]["window"])
    for i in range(length):
        if len(indices)==1:
            break
        groups=defaultdict(list)
        for j in indices:
            key=plans[j]["key"]
            groups[(key[0],key[1][i])].append(j)
        def current(g):
            values=[plans[j]["window"][i] for j in g]
            # Future commands cannot alter this already committed prefix.
            for v in values[1:]:
                assert abs(v[0]-values[0][0])<1e-7 and max(abs(v[4]-values[0][4]))<1e-7
            e,status,h,ttp,*_=values[0]
            return status!="safe", (max(h-97,ttp-80) if status!="safe" else e), e
        indices=min(groups.values(),key=current)
    return indices[0]


def boundary(s,edges):
    for t in edges[1:-1]:
        mask=(s.stream.release<t-EPS)&(s.end[:,3]>t+EPS)
        machine=[]
        for r in (1,2):
            freq=s.initial[r-1]
            mid_switch=False
            for a,b,k,f in s.switches:
                if k==r and a<t-EPS:
                    if b<=t+EPS:
                        freq=f
                    else:
                        mid_switch=True
            machine.extend((freq,int(mid_switch)))
        yield dict(time_s=t,not_done=int(mask.sum()),not_done_a=int(np.sum(mask&(s.stream.kind==0))),
                   original_minimum_deadline_s=float(min(s.stream.deadline[mask])) if mask.any() else "",
                   running=int(np.sum((s.start<t-EPS)&(s.end>t+EPS))),gpu_mhz=machine[0],
                   gpu_switching=machine[1],dla_mhz=machine[2],dla_switching=machine[3])


def compact_recipe(key,issue):
    phase,seq=key
    pieces=[f"mapping_offset={phase:g}"]
    last=None
    for (time,_),code in zip(issue,seq):
        if code!=last:
            pieces.append(f"{time:g}=" + ",".join(code))
        last=code
    return "|".join(pieces)


def flow_report(output,mixed_check=False):
    eligible,template=gate(output)
    prefix="boundary_control_" if mixed_check else ""
    release=[]
    for name,phases in FLOWS.items():
        streams={k:make_stream(k,phases) for k in "ABC"}
        assert np.array_equal(streams["B"].release,streams["C"].release)
        assert np.array_equal(streams["B"].deadline,streams["C"].deadline)
        for k,s in streams.items():
            h=sha256(np.column_stack((s.release,s.deadline,s.kind)).tobytes()).hexdigest()
            release.append(dict(flow=name,profile=k,requests=len(s.release),deadline_hash=h,
                                boundaries_sha256=sha256(s.cut.tobytes()).hexdigest(),
                                last_release_s=float(max(s.release)),last_true_deadline_s=float(max(s.deadline)),
                                drain_end_s=s.horizon+DRAIN))
    if not mixed_check:
        save(output,"release_audit",release)
        (output/"strategy_gate.json").write_text(json.dumps({"run":eligible},indent=2)+"\n",encoding="utf-8",newline="\n")
    if not eligible:
        return
    selected=[]
    lister=[]
    traces=[]
    audit=[]
    carries=[]
    for case,profile in product(CASES,"C" if mixed_check else "BC"):
        cid=case["case_id"]
        el,net,bypass=setup(case)
        th=Thermal(net,el,bypass)
        opts=choices(case,profile,el,net,bypass,output)
        tr=next(r for r in template if (r["case"],r["profile"])==(cid,profile))
        add=[]
        for label in ("minimum_energy","safe_min","lowest_hot"):
            if tr.get(label+"_action0"):
                p=(saved_action(tr[label+"_action0"]),saved_action(tr[label+"_action1"]),float(tr[label+"_offset"]))
                if p[0]!=p[1] and p not in add:
                    add.append(p)
        for name,phases in FLOWS.items():
            if mixed_check and name!="light_heavy":
                continue
            stream=make_stream(profile,phases)
            meta=dict(case=cid,profile=profile,flow=name)
            plans=[]
            library=command_list(stream,phases,opts,add,mixed_check)
            for index,(key,(issue,offset)) in enumerate(library):
                s=dynamic(stream,el,issue,offset)
                m=metrics(s)
                edges=np.array([t for t,_ in issue]+[stream.horizon+DRAIN])
                recipe=compact_recipe(key,issue)
                if m["deadline_misses"]:
                    lister.append(dict(**meta,id=index,recipe=recipe,status="deadline",**m))
                    continue
                values,windows,_=evaluate_plan(s,th,edges)
                lister.append(dict(**meta,id=index,recipe=recipe,**values,**m))
                if values["status"]!="power":
                    plans.append(dict(key=key,id=index,recipe=recipe,s=s,values=values,window=windows,edges=edges,metrics=m))
            if not plans:
                selected.append(dict(**meta,policy="all",status="no_service_plan",library=len(library),admitted=0))
                continue
            # Each decision sees the same cached physical evaluations. Restrict
            # the common search library only by nonthermal service constraints.
            energy=min(range(len(plans)),key=lambda i:plans[i]["values"]["energy_j"])
            greedy=prefix_greedy(plans)
            alternatives=[i for i,p in enumerate(plans) if p["values"]["status"]=="safe"]
            joint=min(alternatives,key=lambda i:plans[i]["values"]["energy_j"]) if alternatives else None
            checked={}
            heat_diagnostics={}
            for policy,i in (("energy",energy),("greedy",greedy),("joint",joint)):
                shared=dict(**meta,policy=policy,library=len(library),admitted=len(plans),certified_safe=len(alternatives))
                if i is None:
                    selected.append(dict(**shared,status="no_safe_menu_plan"))
                    continue
                point=plans[i]
                s,edges=point["s"],point["edges"]
                r=point["values"]
                if i not in checked:
                    checked[i]=independent(s,th,0,edges[-1])
                    assert {checked[i]["status"],r["status"]}!={"safe","hot"}
                    audit.append(dict(**meta,id=point["id"],primary=r["status"],**checked[i]))
                if i not in heat_diagnostics:
                    _,ww,_=evaluate_plan(s,th,edges,cold=True)
                    heat_diagnostics[i]=sum(v[1]!=v[7] for v in ww)
                selected.append(dict(**shared,id=point["id"],recipe=point["recipe"],**r,**point["metrics"],
                    excess_j=r["energy_j"]-plans[energy]["values"]["energy_j"],clock_switches=len(s.switches),
                    heat_inheritance_changed_windows=heat_diagnostics[i]))
                if not mixed_check and name in ("heavy","light_heavy") and policy in ("energy","joint"):
                    _,win,chart=evaluate_plan(s,th,edges,True)
                    for time,*vals in chart:
                        traces.append(dict(**meta,policy=policy,time_s=time,
                                           **dict(zip(("cpu","gpu","dla","internal","ttp","sink"),vals))))
                    for i_boundary,record in enumerate(boundary(s,edges),1):
                        state=win[i_boundary][4]
                        carries.append(dict(**meta,policy=policy,**record,**dict(zip(
                            ("cpu_c","gpu_c","dla_c","internal_c","ttp_c","sink_c"),state))))
        print(cid,profile,Counter(x["status"] for x in selected if (x["case"],x["profile"])==(cid,profile)),flush=True)
    save(output,prefix+"strategies",selected)
    save(output,prefix+"strategy_candidates",lister,True)
    if audit:
        save(output,prefix+"strategy_independent",audit)
    if traces:
        save(output,"strategy_traces",traces,True)
        save(output,"boundary_witness",carries,True)


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--output",type=lambda name:OUT.parent/name,default=OUT)
    p.add_argument("--mixed-check",action="store_true")
    a=p.parse_args()
    flow_report(a.output,a.mixed_check)
