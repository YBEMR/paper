"""Paired continuous certification of the same frozen candidate recipes."""
from collections import defaultdict
from hashlib import sha256
import json
import math

import numpy as np

from archive import PRE, R, rows, save, write
from electrical import AlignedElectric, CLOCKS, SWITCH_W, WINDOW_TAIL
from models import Network, modes
from study import certify_schedule, ledger, replay

PROFILES=tuple(R["profiles"])
ENTRIES=("cold","idle","history60")
LIMITS=R["limits_C"]
BOARD=R["pcb_limit_C"]

def packed(item):
    return json.dumps(item,separators=(",",":"))

def load_pool():
    candidates={}
    audit=[]
    for row in rows(PRE/"results/timing.csv.gz"):
        pair=row["pair"]
        context=(pair,row["flow"],int(row["duration_s"]))
        phases=tuple((tuple(counts),sec) for counts,sec in json.loads(row["phases"]))
        actions=tuple(map(tuple,json.loads(row["actions"])))
        mapped=tuple((next(f for f in CLOCKS[0] if f>=g),d,*q) for g,d,*q in actions)
        assert all(d in CLOCKS[1] for _,d,*_ in mapped)
        exact=actions==mapped
        key=(context,mapped)
        identifier=sha256(packed(key).encode()).hexdigest()[:14]
        c=candidates.setdefault(key,dict(key=context,id=identifier,phases=phases,
                     actions=mapped,exact=False,source=[]))
        assert c["phases"]==phases
        c["exact"]|=exact
        c["source"].append(row["recipe"])
        audit.append(dict(pair=pair,flow=context[1],duration_s=context[2],frozen_recipe=row["recipe"],
             frozen_timing=row["timing"],frozen_slack_ms=row["slack_ms"],roles=row["roles"],
             original=packed(actions),exact_clocks_observed=exact,projected=packed(mapped),
             candidate=identifier))
    return list(candidates.values()),audit

def load_nets():
    raw=json.loads((PRE/"results/models.json").read_text(encoding="utf8"))
    nets={}
    for r in raw:
        if r["name"] not in R["model_ids"]:
            continue
        ns=tuple(r["nodes"])
        nets[r["name"]]=Network(r["name"],ns,np.array(r["G"]),np.array(r["C"]),
            np.array(r["injection"]),tuple(ns.index(x) for x in ("cpu","gpu","dla")),
            ((ns.index("pcb"),BOARD),),top=ns.index("sink"),board=ns.index("pcb"))
    assert set(nets)==set(R["model_ids"])
    return nets

def event_power(schedule, electronics, keep_tail=True):
    staged,switches,edges,_,_=schedule
    stop=edges[-1]+(WINDOW_TAIL if keep_tail else 0)
    changes=defaultdict(lambda:np.zeros(9))
    commands=defaultdict(dict)
    for a,b,lane,p in staged:
        node=0 if lane==3 else lane
        a,b=round(a,12),round(b,12)
        changes[a][node]+=p
        changes[b][node]-=p
        changes[a][node+3]+=1
        changes[b][node+3]-=1
    for a,b,lane,f in switches:
        a,b=round(a,12),round(b,12)
        changes[a][lane]+=SWITCH_W[lane-1]
        changes[b][lane]-=SWITCH_W[lane-1]
        changes[a][lane+6]+=SWITCH_W[lane-1]
        changes[b][lane+6]-=SWITCH_W[lane-1]
        commands[a][lane-1]=f
    knots=sorted({*changes,*edges,stop})
    if keep_tail:
        assert stop==knots[-1]
    clocks=[c[0] for c in CLOCKS]
    current=np.zeros(9)
    spans=[]
    for a,b in zip(knots,knots[1:]):
        if a>=stop:
            break
        for device,f in commands[a].items():
            clocks[device]=f
        current+=changes[a]
        n=math.ceil((b-a)/.02)
        spans.extend((a+(b-a)*i/n,a+(b-a)*(i+1)/n,*clocks,*current) for i in range(n))
    t=np.array(spans)
    begin,end=t[:,0],t[:,1]
    dt=end-begin
    g,d=t[:,2],t[:,3]
    assert np.min(dt)>0 and np.max(dt)<.02000001
    old=t[:,4:7]
    busy=t[:,7:10]
    switching=t[:,10:13]
    lane_capacity=np.array([2,1,1])
    grouped_transition=np.any((busy<0)|(busy>lane_capacity),axis=1)
    # The frozen scheduler batches events within 1 ps. Distinct rounded
    # boundaries in its ledger can expose a transient overlap within that batch.
    assert np.all(dt[grouped_transition]<=1.1e-12)
    busy=np.clip(busy,0,lane_capacity)
    watt=np.zeros((len(dt),len(electronics),4))
    activity=np.zeros((len(dt),len(electronics),3))
    interaction=np.zeros((len(dt),len(electronics)))
    for fg in np.unique(g):
        for fd in np.unique(d):
            idx=np.flatnonzero((g==fg)&(d==fd))
            if not len(idx):
                continue
            for j,el in enumerate(electronics):
                freq=(fg,fd)
                watt[idx,j]=el.base(freq)
                if el.model is None:
                    a=old[idx]-switching[idx]
                else:
                    mg=el.active_scale("gpu",fg)
                    md=el.active_scale("dla",fd)
                    a=busy[idx]*np.array([el.model.core_busy,
                       el.model.curves["gpu",fg].activity*mg,
                       el.model.curves["dla",fd].activity*md])
                    interaction[idx,j]=el.model.interaction(fg,fd,mg*busy[idx,1],md*busy[idx,2])
                activity[idx,j]=a
                watt[idx,j,:3]+=a+switching[idx]
                watt[idx,j,3]+=interaction[idx,j]
    assert min(watt.flat)>=-1e-9 and min(activity.flat)>=-1e-8
    totals=np.einsum("i,ijk->jk",dt,watt)
    active=np.einsum("i,ijk->jk",dt,activity)
    totals_interaction=dt@interaction
    busy_s=dt@busy
    overlap_s=dt@(busy[:,1]*busy[:,2])
    peak=watt.sum(-1).max(0)
    return (begin,end,g,watt,totals,active,totals_interaction,busy_s,overlap_s,peak,
            int(grouped_transition.sum()))

class Propagator:
    def __init__(self,net,begin,end,watt):
        self.net=net
        self.dt=end-begin
        self.rate,self.restore,self.project=modes(net)
        dt=self.dt[:,None]
        a=np.exp(-dt*self.rate)
        self.gain=-np.expm1(-dt*self.rate)
        source_rate=net.injection/net.c[:,None]
        self.fixed=(watt@(self.project@source_rate).T)/self.rate
        self.offset=self.fixed*self.gain[:,None,:]
        self.energy=np.einsum("i,ij->j",self.dt,watt.sum(-1))
        jump=1
        while jump<len(a):
            self.offset[jump:]+=a[jump:,None,:]*self.offset[:-jump]
            a[jump:]*=a[:-jump]
            jump*=2
        self.factor=a

    def endpoint(self,entry):
        return (self.offset[-1]+self.factor[-1]*(entry@self.project.T))@self.restore.T

    def bounds(self,entry):
        entry_mode=entry@self.project.T
        end_mode=self.offset+self.factor[:,None,:]*entry_mode
        start_mode=np.concatenate((entry_mode[None,:,:],end_mode[:-1]),axis=0)
        difference=start_mode-self.fixed
        lo=np.maximum(start_mode@self.restore.T,end_mode@self.restore.T)
        tolerance=(abs(difference*self.rate**2)@abs(self.restore).T)*(self.dt[:,None,None]**2/8)
        hi=lo+tolerance
        integrals=np.einsum("i,ijk->jk",self.dt,self.fixed)
        integrals+=np.einsum("ik,ijk->jk",self.gain/self.rate,difference)
        rejected=integrals@(self.restore.T@self.net.g.sum(0))
        excursion=end_mode[-1]@self.restore.T-entry
        balance=self.energy-rejected-excursion@self.net.c
        assert np.max(abs(balance))<3e-6,(self.net.name,balance)
        return lo.max(0),hi.max(0),balance

def full_key(c):
    pair,flow,h=c["key"]
    return dict(pair=pair,flow=flow,duration_s=h,candidate=c["id"])

def historical(electronics,nets,candidates):
    out={}
    source=[]
    for pair,els in electronics.items():
        eligible=[c for c in candidates if c["key"]==(pair,"constant_78",16) and c["exact"] and c["valid"]]
        def historic_energy(c):
            schedule=certify_schedule(els[0],c["phases"],c["actions"])
            return sum((b-a)*q.sum() for a,b,q,_ in ledger(els[0],schedule))
        assert eligible,pair
        chosen=min(eligible,key=lambda c:(historic_energy(c),c["id"]))
        phases=((chosen["phases"][0][0],R["history_s"]),)
        s=certify_schedule(els[0],phases,chosen["actions"])
        assert s[3]>=-1e-9
        begin,end,_,watt,*_=event_power(s,els,keep_tail=False)
        initial=np.vstack([el.base((CLOCKS[0][0],CLOCKS[1][0])) for el in els])
        for model,net in nets.items():
            idle=np.linalg.solve(net.g,net.injection@initial.T).T
            history=Propagator(net,begin,end,watt).endpoint(idle)
            out[pair,model]=(idle,history)
            for name,entry in zip(PROFILES,history):
                source.append(dict(**full_key(chosen),model=model,profile=name,
                     recipe=packed(chosen["actions"]),rates=packed(phases[0][0]),history_s=R["history_s"],
                     slack_ms=s[3]*1000,entry_rise_C=packed(entry.tolist())))
    save("history.csv",source)
    return out

def validate_replay(c,net,els,watt,begin,end,clock,entry,lo,hi,schedule,checks):
    for j in (0,1):
        data=list(zip(begin,end,watt[:,j],clock))
        if j==0:
            prev=ledger(els[0],schedule)
            delta=float(np.max(abs(watt[:,0]-np.vstack([q for _,_,q,_ in prev]))))
            assert delta<1e-9
        else:
            delta=None
        r,_=replay(net,els[j],data,entry[j]+50,50,"zero",None,independent=True)
        pe=max(abs(r["hotspot_lo_C"]-max(lo[j][list(net.hot)])-50),
               abs(r["hotspot_hi_C"]-max(hi[j][list(net.hot)])-50))
        assert pe<1e-7
        checks.append(dict(**full_key(c),model=net.name,profile=PROFILES[j],
                           old_ledger_max_delta_W=delta,peak_delta_C=pe,
                           independent="scalar augmented matrix exponential"))

def certify():
    candidates,audit=load_pool()
    nets=load_nets()
    electronics={pair:[AlignedElectric(("ResNet50",pair),p) for p in PROFILES]
                 for pair in sorted({c["key"][0] for c in candidates})}
    timing=[]
    for c in candidates:
        el=electronics[c["key"][0]][0]
        s=certify_schedule(el,c["phases"],c["actions"])
        c["valid"]=s[3]>=-1e-9
        timing.append(dict(**full_key(c),eligible_exact=c["exact"],phases=packed(c["phases"]),
            timing="pass" if c["valid"] else "deadline_miss",slack_ms=s[3]*1000,requests=s[4],
            switches=len(s[1]),actions=packed(c["actions"]),frozen_recipes="|".join(c["source"])))
    save("timing_projection.csv",audit)
    save("timing_recertification.csv",timing)
    histories=historical(electronics,nets,candidates)
    electrical=[]
    thermal=[]
    checks=[]
    for index,c in enumerate(candidates):
        if not c["valid"]:
            continue
        pair,flow,h=c["key"]
        els=electronics[pair]
        schedule=certify_schedule(els[0],c["phases"],c["actions"])
        begin,end,clock,watt,totals,active,interaction,busy,overlap,peak,grouped=event_power(schedule,els)
        for j,p in enumerate(PROFILES):
            electrical.append(dict(**full_key(c),eligible_exact=c["exact"],profile=p,
                actions=packed(c["actions"]),mapping=packed([a[2:] for a in c["actions"]]),
                energy_J=totals[j].sum(),peak_W=peak[j],cpu_J=totals[j,0],
                gpu_J=totals[j,1],dla_J=totals[j,2],background_J=totals[j,3],
                cpu_activity_J=active[j,0],gpu_activity_J=active[j,1],dla_activity_J=active[j,2],
                interaction_J=interaction[j],cpu_busy_s=busy[0],gpu_busy_s=busy[1],dla_busy_s=busy[2],
                gpu_dla_overlap_s=overlap,analysis_s=end[-1],clipped_scheduler_tie_intervals=grouped))
        for model,net in nets.items():
            prop=Propagator(net,begin,end,watt)
            assert np.max(abs(prop.energy-totals.sum(1)))<1e-6
            idle,history=histories[pair,model]
            for kind,entry in zip(ENTRIES,(np.zeros_like(idle),idle,history)):
                lo,hi,balance=prop.bounds(entry)
                if (pair=="ResNet34-SSD" and flow=="constant_40" and c["exact"] and
                    kind=="history60" and not any(r["model"]==model for r in checks)):
                    validate_replay(c,net,els,watt,begin,end,clock,entry,lo,hi,schedule,checks)
                for ambient in R["ambient_C"]:
                    for j,p in enumerate(PROFILES):
                        hot_lo=float(np.max(lo[j,list(net.hot)])+ambient)
                        hot_hi=float(np.max(hi[j,list(net.hot)])+ambient)
                        pcb_lo=lo[j,net.board]+ambient
                        pcb_hi=hi[j,net.board]+ambient
                        flags={f"status_{lim}":"safe" if hot_hi<=lim and pcb_hi<=BOARD else
                            "hot" if hot_lo>lim or pcb_lo>BOARD else "unresolved" for lim in LIMITS}
                        thermal.append(dict(**full_key(c),eligible_exact=c["exact"],model=model,profile=p,
                              ambient_C=ambient,entry=kind,energy_J=totals[j].sum(),
                              inlet_hot_C=np.max(entry[j,list(net.hot)])+ambient,
                              hotspot_lo_C=hot_lo,hotspot_hi_C=hot_hi,pcb_lo_C=pcb_lo,pcb_hi_C=pcb_hi,
                              cpu_hi_C=hi[j,net.hot[0]]+ambient,gpu_hi_C=hi[j,net.gpu]+ambient,
                              dla_hi_C=hi[j,net.dla]+ambient,balance_J=balance[j],**flags))
        if index%12==0:
            print("Certified candidate",index+1,"of",len(candidates),flush=True)
    assert len(checks)==2*len(nets)
    save("independent_replay_checks.csv",checks)
    save("event_energy.csv.gz",electrical)
    save("thermal_certificates.csv.gz",thermal)
    return timing,electrical,thermal

def rankings(electrical,thermal):
    by_power={(r["candidate"],r["profile"]):r for r in electrical}
    pools=defaultdict(list)
    fields=("pair","flow","duration_s","model","ambient_C","entry","profile")
    for r in thermal:
        key=tuple(r[f] for f in fields)
        if r["eligible_exact"]:
            pools[key+("exact",)].append(r)
        pools[key+("projected",)].append(r)
    ranking=[]
    for key,group in sorted(pools.items()):
        out=dict(zip(fields+("pool",),key))
        energy=lambda r:(r["energy_J"],r["hotspot_hi_C"],r["candidate"])
        thermal_key=lambda r:(r["hotspot_hi_C"],r["energy_J"],r["candidate"])
        low=min(group,key=energy)
        cooler=min(group,key=thermal_key)
        boardclean=[r for r in group if r["pcb_hi_C"]<=BOARD]
        window=min((r["hotspot_hi_C"] for r in boardclean),default=None)
        window_hi=low["hotspot_lo_C"] if low["pcb_hi_C"]<=BOARD else None
        window_size=max(0.,window_hi-window) if window is not None and window_hi is not None else 0.
        pe=by_power[low["candidate"],low["profile"]]
        for lim in LIMITS:
            tag=f"status_{lim}"
            safe=[r for r in group if r[tag]=="safe"]
            unresolved=sum(r[tag]=="unresolved" for r in group)
            best=min(safe,key=energy) if safe else None
            if low[tag]=="safe":
                state="minimum_safe"
            elif low[tag]=="hot" and safe:
                state="alternative_safe"
            elif not safe and not unresolved:
                state="pool_no_safe"
            else:
                state="indeterminate"
            ranking.append(dict(**out,limit_C=lim,candidates=len(group),safe=len(safe),
                unresolved=unresolved,classification=state,min_id=low["candidate"],
                min_action=pe["actions"],min_mapping=pe["mapping"],min_J=low["energy_J"],
                min_hot_C=low["hotspot_hi_C"],min_gpu_J=pe["gpu_J"],min_dla_J=pe["dla_J"],
                min_gpu_C=low["gpu_hi_C"],min_dla_C=low["dla_hi_C"],min_pcb_C=low["pcb_hi_C"],
                coldest_id=cooler["candidate"],coldest_hot_C=cooler["hotspot_hi_C"],
                coldest_J=cooler["energy_J"],hot_gap_C=low["hotspot_hi_C"]-cooler["hotspot_hi_C"],
                safe_id=best["candidate"] if best else None,safe_J=best["energy_J"] if best else None,
                safe_hot_C=best["hotspot_hi_C"] if best else None,
                safe_cost_pct=(best["energy_J"]/low["energy_J"]-1)*100 if best else None,
                interval_start_C=window if window_size else None,interval_end_exclusive_C=window_hi if window_size else None,
                interval_width_C=window_size))
    paired=[]
    matching=defaultdict(dict)
    common=("pair","flow","duration_s","model","ambient_C","entry","pool","limit_C")
    for r in ranking:
        matching[tuple(r[k] for k in common)][r["profile"]]=r
    for key, group in matching.items():
        old=group["old_aligned"]
        for new in group.values():
            if new["profile"]=="old_aligned":
                continue
            paired.append(dict(zip(common,key),profile=new["profile"],candidates=old["candidates"],
                old_state=old["classification"],new_state=new["classification"],
                old_winner=old["min_id"],new_winner=new["min_id"],
                mapping_changed=old["min_mapping"]!=new["min_mapping"],
                action_changed=old["min_action"]!=new["min_action"],
                gpu_heat_delta_J=new["min_gpu_J"]-old["min_gpu_J"],
                dla_heat_delta_J=new["min_dla_J"]-old["min_dla_J"],
                min_energy_delta_J=new["min_J"]-old["min_J"],
                winner_peak_delta_C=new["min_hot_C"]-old["min_hot_C"],
                old_safe=old["safe"],new_safe=new["safe"],old_gap_C=old["hot_gap_C"],
                new_gap_C=new["hot_gap_C"],old_interval_width_C=old["interval_width_C"],
                new_interval_width_C=new["interval_width_C"]))
    save("thermal_rankings.csv.gz",ranking)
    save("paired_changes.csv.gz",paired)

if __name__=="__main__":
    _,powers,certificates=certify()
    rankings(powers,certificates)
