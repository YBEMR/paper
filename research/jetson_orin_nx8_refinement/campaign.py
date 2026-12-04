"""Small Chapter 3 adapter trial with a common candidate domain and certificate."""
from collections import defaultdict
from dataclasses import dataclass
from hashlib import sha256
import json
from time import perf_counter

import numpy as np

from common import OUT,R,dump_csv,dump_json,read_csv
from continuous import Study,action_at,certificate
from frequency import BLOB,TICK,gate,refine
from models import modes
from study import certify_schedule,ledger

ARMS=R["algorithm"]["arm"]
BUDGET=R["algorithm"]["budget_s"]

def ranked_cases(raw):
    grouped=defaultdict(list)
    for row in raw:
        if row["duration_s"]=="16" and row["entry"] in ("idle","history") and row["feedback"]=="zero":
            fields=("pair","flow","model","route","ambient_C","entry")
            grouped[tuple(row[k] for k in fields)].append(row)
    options=[]
    for key,rows in grouped.items():
        pair,flow,model,route,ambient,entry=key
        if flow not in R["algorithm"]["priority_flow"] or pair not in R["algorithm"]["priority_pair"]:
            continue
        ranked=sorted(rows,key=lambda r:float(r["energy_J"]))
        for limit in R["algorithm"]["thermal_limit_priority"]:
            state=f"status_{limit}"
            safe=[r for r in ranked if r[state]=="safe"]
            if safe and ranked[0][state]=="hot":
                options.append(dict(pair=pair,flow=flow,model=model,route=route,ambient=float(ambient),
                    limit=limit,diagnostic_entry=entry,evidence_pool=len(ranked),
                    lowest_diagnostic_peak_C=float(ranked[0]["hotspot_hi_C"]),
                    safe_diagnostic_peak_C=float(safe[0]["hotspot_hi_C"])))
    def order(c):
        return (R["algorithm"]["thermal_limit_priority"].index(c["limit"]),
                R["representative"].index(c["model"]),
                R["algorithm"]["priority_pair"].index(c["pair"]),
                R["algorithm"]["priority_flow"].index(c["flow"]),
                -c["ambient"],c["diagnostic_entry"]!="history")
    return sorted(options,key=order)

def freeze(study):
    path=OUT/"algorithm_selection.json"
    if path.exists():
        fixed=json.loads(path.read_text(encoding="utf8"))
        for nm,h in fixed["evidence_sha256"].items():
            assert sha256((OUT/nm).read_bytes()).hexdigest()==h
        return fixed["cases"]
    raw=read_csv(OUT/"continuous.csv.gz")
    eligible_pairs=R["algorithm"]["priority_pair"]
    eligible_flows=R["algorithm"]["priority_flow"]
    checks=read_csv(OUT/"timing.csv.gz")
    ctx={(x["pair"],x["flow"]) for x in checks if x["duration_s"]=="16"}
    assert all((b,f) in ctx for b in eligible_pairs for f in eligible_flows)
    raw=[x for x in raw if x["pair"] in eligible_pairs and x["flow"] in eligible_flows and
         x["duration_s"]=="16" and x["feedback"]=="zero" and x["entry"] in ("idle","history")]
    dump_csv("algorithm_screen_evidence.csv.gz",raw)
    hot=ranked_cases(raw)
    old=dict(pair="ResNet34-SSD",flow="load_40_78",model="open_200",ambient=50.,limit=97,
             basis="inherited 2.00 K/W 120 s witness; new 16 s capacity-scaled load")
    options=(next((x for x in hot if x["route"]=="compatible"),None),
             next((x for x in hot if x["model"] in ("open_gpu","open_dla")),None))
    selected=[dict(pair=old["pair"],flow=old["flow"],model="symmetric",ambient=50.,limit=97,basis="low-space control")]
    selected.append((options[0]|dict(basis="new compatible conflict")) if options[0] else
                   dict(pair=old["pair"],flow=old["flow"],model="composite",ambient=50.,limit=97,basis="compatible comparison"))
    selected.append(old)
    if options[1]:
        selected.append(options[1]|dict(basis="new asymmetric continuous conflict"))
    for i,c in enumerate(selected,1):
        entry,proven=study.valid_history(c["pair"],c["model"],c["ambient"],"freq",c["limit"])
        c.update(case=f"C{i}",history=proven,initial_C=entry.tolist() if entry is not None else None)
    assert len(selected)<=R["algorithm"]["max_cases"]
    evidence={n:sha256((OUT/n).read_bytes()).hexdigest() for n in
              ("algorithm_screen_evidence.csv.gz","menus.json","models.json")}
    dump_json("algorithm_selection.json",dict(cases=selected,evidence_sha256=evidence,
                protocol_sha256=sha256((OUT.parent/"REGISTRATION.json").read_bytes()).hexdigest(),
                trial_count=R["algorithm"]["repeats"]*len(ARMS)*sum(c["history"] is not None for c in selected),
                discarded_without_legal_history=[c["case"] for c in selected if c["history"] is None],
                native_blob=BLOB,official_source=R["source"]["formal"],
                frozen_asymmetric_conflicts=len(hot)))
    return selected

def power(el,counts,action):
    f=action[:2]
    heat=el.base(f).copy()
    utilization=np.zeros(4)
    for k,n in enumerate(counts):
        d=action[2+k]
        for assigned,num in enumerate((n-d,d)):
            for lane,t,w in el.stages(k,assigned,f):
                heat[0 if lane==3 else lane]+=num*t*w
                utilization[lane]+=num*t
    return heat,float(utilization.max())

@dataclass
class Prefix:
    seq: tuple
    energy: float
    drain: float
    peak: float
    risk: float
    state: np.ndarray

class Planner:
    def __init__(self,study,context):
        self.case=context
        self.b=context["pair"]
        self.el=study.electric[self.b]
        self.net=study.nets[context["model"]]
        self.ambient=context["ambient"]
        self.start=np.array(context["initial_C"])
        self.limit=context["limit"]
        self.phase=study.flows[self.b][context["flow"]]
        self.counts=tuple(rate for rate,seconds in self.phase for _ in range(seconds))
        self.records={}
        for count in dict.fromkeys(self.counts):
            options=action_at(study.menus,self.b,count)
            actions=tuple(dict.fromkeys(options.values()))[:R["algorithm"]["common_menu_max"]]
            rows=[]
            for action in actions:
                q,util=power(self.el,count,action)
                beta=self.el.slopes("freq")[action[0]]
                rate,v,w=modes(self.net,beta)
                transition=(v*np.exp(-rate))@w
                static=self.net.steady(q,self.ambient,beta)
                offset=static-transition@static
                rows.append((action,float(q.sum()),util,transition,offset))
            self.records[count]=rows

    def beam(self,thermal,elapsed):
        seed=max(self.start[:3])-self.limit
        beam=[Prefix((),0.,0.,float(seed),float(seed),self.start)]
        layers=[]
        for i,r in enumerate(self.counts):
            if elapsed()>=BUDGET*.75:
                break
            future=self.records[self.counts[min(i+1,len(self.counts)-1)]]
            proposals=[]
            for prev in beam:
                for act,e,u,transition,offset in self.records[r]:
                    if thermal:
                        state=transition@prev.state+offset
                        peak=max(prev.peak,max(state[:3])-self.limit)
                        risk=min(max((m@state+o)[:3])-self.limit for _,_,_,m,o in future)
                    else:
                        state=prev.state
                        peak=risk=0.
                    proposals.append(Prefix(prev.seq+(act,),prev.energy+e,u,peak,risk,state))
            if not proposals:
                return [],layers
            rankings=[lambda p:(p.energy,p.seq),lambda p:(p.drain,p.energy,p.seq)]
            if thermal:
                rankings.extend((lambda p:(p.peak,p.energy,p.seq),lambda p:(p.risk,p.peak,p.energy,p.seq)))
            else:
                rankings.extend((lambda p:(sum(a[2]+a[3] for a in p.seq),p.energy,p.seq),
                                 lambda p:(-sum(a[2]+a[3] for a in p.seq),p.energy,p.seq)))
            beam=[]
            for rank in rankings:
                winner=next((q for q in sorted(proposals,key=rank) if all(q.seq!=x.seq for x in beam)),None)
                if winner is not None:
                    beam.append(winner)
            layers.append(dict(window=i+1,generated=len(proposals),retained=len(beam)))
        return [p for p in beam if len(p.seq)==len(self.counts)],layers

    def evaluate(self,seq,trace=False):
        s=certify_schedule(self.el,tuple((r,1) for r in self.counts),seq)
        if s[3]<-1e-9:
            return dict(status="deadline",slack_ms=s[3]*1000),s,[]
        record,wave=self.cert(s,trace=trace)
        return record,s,wave

    def cert(self,s,trace=False,verify=False):
        data=ledger(self.el,s)
        seam=self.phase[0][1] if len(self.phase)>1 else None
        record,wave=certificate(self.net,self.el,data,self.start,self.ambient,"freq",seam,trace,verify)
        return record|dict(status=record[f"status_{self.limit}"],slack_ms=1000*s[3]),wave

    def refine(self,seq,wave,guided):
        stop=len(self.counts)+.3
        t=np.arange(round(stop/TICK)+1)*TICK
        temp=np.interp(t,[0.,*[r["t_s"] for r in wave]],[self.start[1],*[r["gpu_C"] for r in wave]])-70.
        guide=np.r_[0.,np.cumsum((temp[:-1]+temp[1:])*(TICK/2))]
        s,path,edges,score=refine(self.el,self.net,self.counts,seq,guide,"freq",guided)
        if s is None:
            return dict(status="DP_or_post_deadline",transitions=edges),None,path
        record,_=self.cert(s)
        return record|dict(transitions=edges,score_J=score),s,path

def trial(planner,arm):
    start=perf_counter()
    elapsed=lambda:perf_counter()-start
    plans,layers=planner.beam(arm!="no_heat_guidance",elapsed)
    incumbent,seed,first=None,None,None
    candidates=[]
    exact_count=0
    for node in plans:
        if elapsed()>=.75*BUDGET:
            break
        result,s,wave=planner.evaluate(node.seq,True)
        exact_count+=1
        if result["status"]=="deadline":
            continue
        candidates.append((node,result,s,wave))
        if result["status"]=="safe" and elapsed()<=BUDGET and (
                incumbent is None or result["energy_J"]<incumbent[0]["energy_J"]):
            incumbent=(result,s)
            seed=(node,wave)
            if first is None:
                first=elapsed()
    beam_s=elapsed()
    if seed is None and candidates:
        node,reading,_,wave=min(candidates,key=lambda item:(item[1]["energy_J"],item[0].seq))
        seed=(node,wave)
    opt=dict(status="not_attempted")
    routes=None
    delivered=None
    seed_result=incumbent[0] if incumbent else None
    if seed and elapsed()<BUDGET-1:
        opt,refined,routes=planner.refine(seed[0].seq,seed[1],arm!="ordinary_dp")
        delivered=elapsed()
        if opt["status"]=="safe" and delivered<=BUDGET and (
                incumbent is None or opt["energy_J"]<incumbent[0]["energy_J"]-1e-9):
            incumbent=(opt,refined)
            if first is None:
                first=delivered
    selected=None
    final=None
    if incumbent and elapsed()<=BUDGET:
        # Repeat the common analytic certificate on the selected event ledger
        # inside the clock. A separate expm audit follows outside the benchmark.
        final,_=planner.cert(incumbent[1])
        if elapsed()<=BUDGET and final["status"]=="safe":
            selected=incumbent[1]
    receipt=dict(safe=selected is not None,elapsed_s=elapsed(),first_s=first if selected else None,
                 beam_s=beam_s,timing_candidates=exact_count,dp_status=opt["status"],
                 dp_elapsed_s=delivered,dp_score_J=opt.get("score_J"),dp_transitions=opt.get("transitions"),
                 seed_energy_J=seed_result["energy_J"] if seed_result else None,
                 dp_energy_J=opt.get("energy_J"),frequency_adopted=(incumbent is not None and incumbent[0] is opt),
                 status=final["status"] if selected else "budget_or_no_pool_safe")
    if selected:
        receipt.update(energy_J=final["energy_J"],peak_C=final["hotspot_hi_C"],peak_W=final["peak_W_hi"],
                       slack_ms=final["slack_ms"])
    return receipt,layers,seed,selected

def compare_same_mapping(pl,seed):
    rows=[]
    for modulation in (False,True):
        reading,s,path=pl.refine(seed[0].seq,seed[1],modulation)
        rows.append((reading,path))
    a,pa=rows[0]
    b,pb=rows[1]
    changes=sum(sum(x!=y for x,y in zip(p,q)) for p,q in zip(pa,pb)) if pa is not None and pb is not None else None
    return dict(ordinary_status=a["status"],guided_status=b["status"],ordinary_J=a.get("energy_J"),
                guided_J=b.get("energy_J"),changed_requests=changes,ordinary_score=a.get("score_J"),
                guided_score=b.get("score_J"))

def checks():
    import sys
    if "--gate" in sys.argv:
        dump_csv("native_equivalence.csv",gate())
        print("Inherited native DP gate passed",flush=True)
        return
    study=Study()
    cases=freeze(study)
    dump_csv("native_equivalence.csv",gate())
    rows,layers,same,audits=[],[],[],[]
    for case in cases:
        if case["history"] is None:
            continue
        p=Planner(study,case)
        for i in range(R["algorithm"]["repeats"]):
            for shift in range(len(ARMS)):
                arm=ARMS[(i+shift)%len(ARMS)]
                reading,trace,seed,delivered=trial(p,arm)
                meta={key:case[key] for key in ("case","pair","flow","model","ambient","limit")}
                meta.update(arm=arm,repeat=i+1,budget_s=BUDGET)
                rows.append(meta|reading)
                layers.extend(meta|row for row in trace)
                print("Adapter",case["case"],arm,i+1,reading["safe"],round(reading["elapsed_s"],3),flush=True)
                if i==0 and arm=="full" and seed:
                    same.append(meta|compare_same_mapping(p,seed))
                    if delivered:
                        independent,_=p.cert(delivered,verify=True)
                        assert independent["status"]=="safe"
                        audits.append(meta|{"energy_abs_J":abs(independent["energy_J"]-reading["energy_J"]),
                                           "classification":independent["status"]})
                dump_csv("algorithm.csv",rows)
                dump_csv("algorithm_layers.csv.gz",layers)
                dump_csv("algorithm_same_mapping.csv",same)
                dump_csv("algorithm_certificates.csv",audits)

if __name__=="__main__":
    checks()
