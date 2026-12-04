"""Bounded Chapter 3 adaptation with paired arms and the inherited native DP."""
from dataclasses import dataclass
from functools import lru_cache
from time import perf_counter
import json

import numpy as np

from candidates import action,score_action
from continuous import Study,unpack
from electrics import electric
from frequency import BLOB,TICK,gate,refine
from io_heat import HERE,OUT,R,digest,packed,read,save,write
from models import modes
from thermal_replay import event_power,intervals,make_schedule,status

ARMS=("full","no_search_guide","ordinary_dp")
RULE=R["algorithm"]
BUDGET=RULE["budget_s"]

def freeze():
    names=("rankings.csv.gz","new_candidates.csv.gz","networks.json","histories.csv.gz","stage_menus.csv")
    evidence={x:digest(OUT/x) for x in names}
    path=OUT/"algorithm_selection.json"
    if path.exists():
        old=json.loads(path.read_text(encoding="utf8"))
        assert old["hashes"]==evidence and old["protocol"]==digest(HERE/"REGISTRATION.json")
        return old["cases"]
    rows=read(OUT/"rankings.csv.gz")
    eligible=[r for r in rows if r["pool"]=="common" and r["s"]=="16" and
               r["history_safe"]=="True" and int(r["candidates"])>=2]
    control=next(r for r in eligible if (r["setting"],r["pair"],r["flow"],r["permission"],
                r["ambient_C"],r["limit_C"],r["entry"])==("symmetric","ResNet34-SSD","load_40_78","joint","50","80","history60")
                and r["classification"]=="minimum_safe")
    selected=[("negative_control",control)]
    choices=(
        ("compatible",lambda r:r["route"]=="compatible" and r["family"] in ("base","DLA")),
        ("DLA",lambda r:r["family"]=="DLA" or r["setting"]=="open_dla"),
        ("background",lambda r:r["family"]=="background"),
        ("gamma",lambda r:r["family"]=="gamma"),
        ("combined",lambda r:r["family"]=="combined")
    )
    absent=[]
    for name,predicate in choices:
        options=[r for r in eligible if r["classification"]=="alternative_safe" and predicate(r)
                 and all(r["setting"]!=old["setting"] for _,old in selected)]
        if not options:
            absent.append(name)
            continue
        choose=min(options,key=lambda r:(r["entry"]!="history60",R["limits_C"].index(int(r["limit_C"])),float(r["safe_cost_pct"]),
                 r["pair"],r["flow"],r["permission"],r["ambient_C"],r["setting"],r["id"] if "id" in r else r["energy_id"]))
        selected.append((name,choose))
    fields=("pair","flow","s","permission","setting","route","ambient_C","limit_C","entry","min_hot_C","safe_hot_C",
            "safe_cost_pct","energy_id","safe_id","classification")
    out=[dict(case=f"C{i+1}",selected_family=f,**{k:r[k] for k in fields}) for i,(f,r) in enumerate(selected)]
    assert len(out)<=RULE["max_cases"]
    write("algorithm_selection.json",dict(cases=out,no_eligible_conflict=absent,hashes=evidence,
              protocol=digest(HERE/"REGISTRATION.json"),formal=R["source"]["formal"],native_blob=BLOB,
              trials_registered=len(out)*len(ARMS)*RULE["repeats"]))
    return out

@dataclass
class Prefix:
    recipe: tuple
    energy: float
    risk: float
    drain: float
    x: np.ndarray

class Planner:
    def __init__(self,study,c):
        self.case=c
        self.study=study
        self.pair=c["pair"]
        self.permission=c["permission"]
        self.ambient=int(c["ambient_C"])
        self.limit=int(c["limit_C"])
        self.v=study.variants[c["setting"]]
        self.el=electric(self.pair,self.v.profile,self.permission,self.v.gamma)
        self.replay=study.engine(self.pair,self.permission,self.v.name)
        warm=c["entry"]=="history60"
        self.initial,self.entry=study.entry(self.pair,self.permission,self.v.name,self.ambient,warm)
        if warm:
            assert self.entry["history_hot_hi_C"]<=self.limit and self.entry["history_pcb_C"]<=R["pcb_C"]
        else:
            assert max(self.initial[:3])<=self.limit and self.initial[5]<=R["pcb_C"]
        rows=[r for r in study.recipes if (r["pair"],r["flow"],r["s"],r["permission"],r["common"])==
               (self.pair,c["flow"],c["s"],self.permission,"True")]
        long_phases=unpack(rows[0])[0]
        self.counts=tuple(count for count,z in long_phases for _ in range(z))
        self.phases=tuple((n,1) for n in self.counts)
        self.proposals={}
        for rates in dict.fromkeys(self.counts):
            a,b=rates
            stage=[r for r in study.stage if (r["pair"],r["permission"],int(r["A"]),int(r["B"]))==
                   (self.pair,self.permission,a,b)]
            seq=[]
            raw=list(dict.fromkeys(action(json.loads(r["action"])) for r in stage))
            # A study-wide cap keeps each arm's proposal generator identical.
            menu=raw[:RULE["proposal_max"]]
            for act in menu:
                q=score_action(self.pair,rates,self.permission,self.v.profile,self.v.gamma,act)
                beta=self.el.slopes(self.v.feedback)[act[0]]
                d,v,w=modes(self.replay.net,beta)
                steady=self.replay.net.steady(q,self.ambient,beta)
                step=(v*np.exp(-d))@w
                aff=steady-step@steady
                loads=np.zeros(4)
                for k,n in enumerate(rates):
                    for dev,m in enumerate((n-act[k+2],act[k+2])):
                        for lane,t,_ in self.el.stages(k,dev,act[:2]):
                            loads[lane]+=m*t
                seq.append((act,float(q.sum()),float(max(loads)),step,aff,beta))
            self.proposals[rates]=seq
        # Common starting seed mapped by the per-window complete-energy approximation.
        independent=[]
        for n in self.counts:
            independent.append(min(self.proposals[n],key=lambda z:(z[1],z[0]))[0])
        self.seed=tuple(independent)

    def beam(self,guided,repeat,elapsed):
        prefixes=[Prefix((),0.,0.,0.,self.initial)]
        depth_log=[]
        for window,count in enumerate(self.counts):
            if elapsed()>=BUDGET-20:
                break
            children=[]
            for p in prefixes:
                for a,e,d,t,off,beta in self.proposals[count]:
                    x=t@p.x+off
                    risk=max(p.risk,max(x[:3])-self.limit)
                    if x[5]>R["pcb_C"]:
                        risk=max(risk,x[5]-R["pcb_C"])
                    # Temperature guiding is disabled only for beam ordering in the search ablation.
                    children.append(Prefix(p.recipe+(a,),p.energy+e,max(p.drain,d),risk,x))
            saturation=sum(p.drain>=.8 for p in children)/max(1,len(children))
            width=min(RULE["beam_max"],RULE["beam_start"]+window+int(6*saturation))
            methods=[lambda z:(z.energy,z.drain),lambda z:(z.drain,z.energy)]
            if guided:
                methods+=[lambda z:(z.risk,z.energy),lambda z:(z.risk,z.drain)]
            else:
                methods+=[lambda z:(z.drain,z.recipe[-1][2]+z.recipe[-1][3],z.energy),
                          lambda z:(-(z.recipe[-1][2]+z.recipe[-1][3]),z.energy)]
            layers=[iter(sorted(children,key=method)) for method in methods]
            chosen={}
            while len(chosen)<width:
                advanced=False
                for k in range(len(layers)):
                    it=layers[(k+repeat-1)%len(layers)]
                    for p in it:
                        if p.recipe not in chosen:
                            chosen[p.recipe]=p
                            advanced=True
                            break
                    if len(chosen)>=width:
                        break
                if not advanced:
                    break
            prefixes=list(chosen.values())
            depth_log.append(dict(layer=window+1,width=width,kept=len(prefixes),expanded=len(children),
                 predicted_count_safe=sum(p.risk<=0 for p in prefixes)))
        return [z for z in prefixes if len(z.recipe)==len(self.counts)],depth_log

    def certificate(self,recipe,schedule=None,trace=False):
        if schedule is None:
            schedule=make_schedule(self.pair,self.phases,recipe,self.permission)
            marked=True
        else:
            marked=False
        if schedule[3]<-1e-9:
            return None,None,schedule
        events=intervals(schedule,self.el.clocks)
        data=event_power(events,self.el,marked)
        out,_,curve=self.replay.result(data,self.initial,self.ambient,trace)
        out.update(slack_ms=schedule[3]*1000,status=status(out,self.limit))
        return out,(data[1],curve),schedule

    def frequency(self,recipe,source,guided):
        time,curve=source
        when=np.r_[0.,time]
        T=np.r_[self.initial[1],curve[:,1]]
        target=np.arange(round((len(self.counts)+.3)/TICK)+1)*TICK
        y=np.interp(target,when,T)-70
        guide=np.r_[0.,np.cumsum((y[1:]+y[:-1])*(.5*TICK))]
        return refine(self.el,self.replay.net,self.counts,recipe,guide,self.v.feedback,guided)

    def trial(self,arm,repeat):
        start=perf_counter()
        elapsed=lambda:perf_counter()-start
        best=None
        first=None
        completed=0
        staged=[]
        frequency_attempts=[]
        def observe(candidate,stage,seq):
            nonlocal best,first
            at=elapsed()
            if at<=BUDGET and candidate and candidate["status"]=="safe":
                if first is None:
                    first=at
                if best is None or candidate["energy_J"]<best[0]["energy_J"]:
                    best=candidate,stage,seq
        seed,trace,schedule=self.certificate(self.seed,trace=True)
        observe(seed,"seed",self.seed)
        if seed:
            staged.append((self.seed,seed,trace,schedule))
        paths,layers=self.beam(arm!="no_search_guide",repeat,elapsed)
        for p in paths:
            if elapsed()>BUDGET-14 or p.recipe==self.seed:
                continue
            r,trace,schedule=self.certificate(p.recipe,trace=True)
            completed+=1
            observe(r,"beam",p.recipe)
            if r:
                staged.append((p.recipe,r,trace,schedule))
        signatures=set()
        # First safe, lowest-energy and coolest mappings are eligible for nomination.
        safe=sorted((item for item in staged if item[1]["status"]=="safe"),
                    key=lambda z:z[1]["energy_J"])
        cold=sorted(staged,key=lambda z:z[1]["hot_hi_C"])
        energy=sorted(staged,key=lambda z:z[1]["energy_J"])
        order=[*safe[:1],*energy[:1],*cold[:1],*safe[1:],*energy[1:]]
        for seq,r,trace,schedule in order:
            sig=tuple(x[2:] for x in seq)
            if sig in signatures:
                continue
            reserve=max(2.,1.5+.0015*schedule[4])
            if len(signatures)>=RULE["mapping_nominations"] or elapsed()+reserve>=BUDGET:
                break
            signatures.add(sig)
            t=elapsed()
            chosen,routes,trans,score=self.frequency(seq,trace,arm!="ordinary_dp")
            output_id=None
            out=None
            changed=None
            if chosen is not None:
                out,_,_=self.certificate(seq,chosen)
                # Fixed-mapping DP schedule, relative to phase-uniform clocks.
                base=[[],[]]
                for rates,act in zip(self.counts,seq):
                    for dv,n in enumerate((sum(rates)-sum(act[2:]),sum(act[2:]))):
                        base[dv].extend([act[dv]]*n)
                changed=sum(sum(x!=y for x,y in zip(a,b)) for a,b in zip(base,routes))
                output_id=packed(routes)
                observe(out,"DP",seq)
            nomination=len(frequency_attempts)+1
            frequency_attempts.append(dict(nomination=nomination,mapping=packed(sig),
                       base_status=r["status"],base_J=r["energy_J"],base_peak_C=r["hot_hi_C"],
                       dp_status=out["status"] if out else "deadline_or_no_dp_path",
                       dp_J=out["energy_J"] if out else None,
                       dp_peak_C=out["hot_hi_C"] if out else None,dp_surrogate_score_J=score,
                       changed_requests=changed,transitions=trans,elapsed_s=elapsed()-t,
                       counted_within_budget=elapsed()<=BUDGET,paths=output_id))
        end=elapsed()
        out=dict(safe=best is not None,first_s=first,total_s=end,budget_s=BUDGET,
                 budget_overrun_s=max(0.,end-BUDGET),beam_exact_attempts=completed,
                 dp_attempts=len(frequency_attempts),initial_safe=bool(seed and seed["status"]=="safe"))
        if best:
            rec,source,seq=best
            out.update(source=source,actions=packed(seq),energy_J=rec["energy_J"],peak_C=rec["hot_hi_C"],
                       slack_ms=rec["slack_ms"])
        else:
            out.update(source="search_no_safe")
        return out,layers,frequency_attempts

def main():
    save("dp_equivalence.csv",gate())
    registered=freeze()
    allruns=[]
    all_layers=[]
    all_dp=[]
    s=Study()
    for case in registered:
        planner=Planner(s,case)
        for j in range(RULE["repeats"]):
            for k in range(len(ARMS)):
                arm=ARMS[(j+k)%len(ARMS)]
                rec,layers,options=planner.trial(arm,j+1)
                meta={key:case[key] for key in ("case","pair","flow","permission","setting","limit_C","ambient_C")}
                meta.update(arm=arm,repeat=j+1)
                allruns.append(meta|rec)
                all_layers.extend(meta|x for x in layers)
                all_dp.extend(meta|x for x in options)
                save("algorithm_runs.csv",allruns)
                save("algorithm_layers.csv.gz",all_layers)
                save("algorithm_dp.csv.gz",all_dp)
                print(case["case"],arm,j+1,"safe",rec["safe"],"elapsed",round(rec["total_s"],2),flush=True)

if __name__=="__main__":
    import sys
    if "--gate" in sys.argv:
        save("dp_equivalence.csv",gate())
        print("Inherited DP recurrence gate passed",flush=True)
    else:
        main()
