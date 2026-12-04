"""Match candidate pools, replay physical scenarios, and certify safety windows."""
from collections import defaultdict
from functools import lru_cache
from itertools import product
import gzip
import json

import numpy as np

from candidates import BASE_SETTINGS, EXTENDED, action
from electrics import electric
from io_heat import OUT,R,packed,read,save
from physics_scan import catalog,settings
from study import replay as independent_replay
from thermal_replay import Replay,anchor_for,event_power,intervals,make_schedule,status

PROBE_SETTINGS=("dla8_t0.55","dla5_t0.55","dla3_t0.55","compat_star_top_0.0001",
                "bg_chip0","bg_chip1","bg_dla0.5","bg_gpu0.5","gamma_supported_split",
                "gamma_split_1.5","gamma_split_0.5","dla8_t0.55_freq","dla8_t0.55_all",
                "dla5_t0.55_all","combined_strong","combined_weak")
LONG_SETTINGS=("symmetric","composite","dla_local","open_dla","open_200","old_aligned",
               "dla8_t0.55","dla5_t0.55","bg_dla0.5","dla8_t0.55_all","combined_weak")

def truth(s):
    return s=="True"

def unpack(row):
    return (tuple((tuple(r),t) for r,t in json.loads(row["phases"])),
            tuple(map(action,json.loads(row["actions"]))))

def scope(pair,flow,h,variants):
    if h>16:
        return LONG_SETTINGS
    if flow=="small":
        return ("symmetric","dla_local","dla8_t0.55","old_aligned")
    if flow in R["design"]["probe_flows"]:
        if pair==R["design"]["long_pair"]:
            return tuple(variants)
        return (*BASE_SETTINGS,*PROBE_SETTINGS)
    return BASE_SETTINGS

def membership(r,s):
    in_primary=truth(r["common"])
    special=s in r["special"].split("|")
    legacy=(s in BASE_SETTINGS and truth(r["legacy"]))
    return in_primary,special,legacy

class Study:
    def __init__(self):
        self.nets,_=catalog()
        self.variants=settings(self.nets)
        self.recipes=read(OUT/"new_candidates.csv.gz")
        self.entry_log=[]
        self.hist={}
        self.stage=read(OUT/"stage_menus.csv")

    @lru_cache(maxsize=None)
    def engine(self,pair,permission,name):
        v=self.variants[name]
        el=electric(pair,v.profile,permission,v.gamma)
        return Replay(self.nets[v.model][0],el,v.feedback,v.background)

    @lru_cache(maxsize=2)
    def history_events(self,pair,permission):
        rows=[x for x in self.recipes if (x["pair"],x["permission"],x["flow"],x["s"])==
               (pair,permission,"constant_40","16")]
        rates=unpack(rows[0])[0][0][0]
        matches=[x for x in self.stage if (x["pair"],x["permission"],int(x["A"]),int(x["B"]),x["role"])==
                 (pair,permission,*rates,"energy")]
        assert len(matches)==1
        recipe=action(json.loads(matches[0]["action"]))
        data,slack=anchor_for(pair,permission,recipe,rates)
        return data,slack,recipe,rates

    @lru_cache(maxsize=4)
    def previous_power(self,pair,permission,profile,gamma):
        data,*_=self.history_events(pair,permission)
        return event_power(data,electric(pair,profile,permission,gamma))

    def entry(self,pair,permission,name,ambient,warm):
        if not warm:
            return np.full(6,float(ambient)),{}
        v=self.variants[name]
        key=(pair,permission,name,ambient)
        if key not in self.hist:
            engine=self.engine(pair,permission,name)
            _,slack,recipe,rates=self.history_events(pair,permission)
            case=dict(pair=pair,permission=permission,setting=name,ambient_C=ambient,
                      history_recipe=packed(recipe),history_rates=packed(rates),history_slack_ms=slack*1000)
            if ambient==50 and v.feedback=="zero":
                orig,proof=self.entry(pair,permission,name,35,True)
                end=orig+15
                result={**case,**{k:(x+15 if k not in ("pair","permission","setting","ambient_C",
                    "history_recipe","history_rates","history_slack_ms","entry_C") else x)
                    for k,x in proof.items() if k in ("history_hot_lo_C","history_hot_hi_C",
                                                    "history_pcb_C","history_pcb_lo_C")}}
            else:
                q=self.previous_power(pair,permission,v.profile,v.gamma)
                raw,end,_=engine.result(q,engine.idle(ambient),ambient)
                result=case|{("history_"+k):raw[k] for k in ("hot_lo_C","hot_hi_C","pcb_C","pcb_lo_C")}
            result["entry_C"]=packed(end.tolist())
            self.hist[key]=(end,result)
            self.entry_log.append(result)
        return self.hist[key]

def shift(record,offset):
    return {k:(v+offset if k.endswith("_C") else v) for k,v in record.items()}

SHARDS=tuple(product(R["pairs"],("fixed","joint")))

def run(shard=None):
    s=Study()
    certified=[]
    timings=[]
    independent=[]
    subset=[r for r in s.recipes if shard is None or (r["pair"],r["permission"])==SHARDS[shard]]
    for index,r in enumerate(subset):
        pair,flow,h,p=r["pair"],r["flow"],int(r["s"]),r["permission"]
        phases,recipe=unpack(r)
        schedule=make_schedule(pair,phases,recipe,p)
        meta=dict(pair=pair,flow=flow,s=h,permission=p,id=r["id"])
        slack=schedule[3]
        timings.append(meta|dict(requests=schedule[4],slack_ms=slack*1000,switches=len(schedule[1]),
                               valid=slack>=-1e-9,common=r["common"],legacy=r["legacy"],
                               special=r["special"],actions=r["actions"]))
        if slack<-1e-9:
            continue
        available=[name for name in scope(pair,flow,h,s.variants) if any(membership(r,name))]
        if not available:
            continue
        mains=electric(pair,"jpe_central",p)
        events=intervals(schedule,mains.clocks)
        powers={}
        for name in available:
            v=s.variants[name]
            ck=(v.profile,v.gamma)
            if ck not in powers:
                powers[ck]=event_power(events,electric(pair,v.profile,p,v.gamma))
            dat=powers[ck]
            engine=s.engine(pair,p,name)
            flags=membership(r,name)
            warm_choices=(False,True) if (flow in R["design"]["probe_flows"] or h>16) else (False,)
            for warm in warm_choices:
                prior=None
                for temperature in R["ambient_C"]:
                    entry,history=s.entry(pair,p,name,temperature,warm)
                    if prior is not None and v.feedback=="zero":
                        result=shift(prior,temperature-35)
                    else:
                        result,_,_=engine.result(dat,entry,temperature)
                    prior=result
                    if flow=="small" and name not in {x["setting"] for x in independent}:
                        raw=list(zip(dat[0],dat[1],dat[3],np.array(mains.clocks[0])[dat[2]]))
                        legacy,_=independent_replay(engine.net,engine.el,raw,entry,temperature,v.feedback,None,independent=True)
                        delta=abs(result["hot_hi_C"]-legacy["hotspot_hi_C"])
                        edelta=abs(result["energy_J"]-legacy["energy_J"])
                        assert delta<1e-7 and edelta<1e-7
                        independent.append(meta|dict(setting=name,peak_delta_C=delta,energy_delta_J=edelta))
                    hflags={}
                    for lim in R["limits_C"]:
                        hflags[f"status_{lim}"]=status(result,lim)
                        hflags[f"history_safe_{lim}"]=(not warm or
                            history["history_hot_hi_C"]<=lim and history["history_pcb_C"]<=R["pcb_C"])
                    certified.append(meta|dict(setting=name,family=v.family,route=v.route,ambient_C=temperature,
                            entry="history60" if warm else "cold",common=flags[0],special=flags[1],legacy=flags[2],
                            slack_ms=slack*1000,**hflags,**result))
        if index%100==0:
            print("Replayed",index+1,"of",len(subset),flush=True)
    assert len(independent)>=4
    if shard is not None:
        temp=OUT/".parts"
        temp.mkdir(exist_ok=True)
        path=temp/(str(shard)+".json.gz")
        incomplete=path.with_suffix(".pending")
        with gzip.open(incomplete,"wt",encoding="utf8") as f:
            json.dump([timings,independent,s.entry_log,certified],f,separators=(",",":"),
                      default=lambda x:x.item(),allow_nan=False)
        incomplete.replace(path)
        print("Shard",shard,"completed",len(certified),"certificates",flush=True)
        return
    archive(timings,independent,s.entry_log,certified)

def archive(timings,independent,histories,certified):
    save("timing.csv.gz",timings)
    save("independent_certificates.csv",independent)
    save("histories.csv.gz",histories)
    save("certificates.csv.gz",certified)
    summarize(certified,timings)

def summarize(certified,timings):
    by=defaultdict(list)
    keynames=("pair","flow","s","permission","setting","family","route","ambient_C","entry")
    actions={r["id"]:r["actions"] for r in timings}
    for r in certified:
        key=tuple(r[k] for k in keynames)
        if r["common"]:
            by[key+("common",)].append(r)
        if r["common"] or r["special"]:
            by[key+("common_plus_special",)].append(r)
        if r["legacy"]:
            by[key+("legacy",)].append(r)
    ranks=[]
    curves=[]
    for key,grp in sorted(by.items()):
        data=dict(zip((*keynames,"pool"),key))
        low=min(grp,key=lambda r:(r["energy_J"],r["hot_hi_C"],r["id"]))
        board=[r for r in grp if r["pcb_C"]<=R["pcb_C"]]
        cool=min(board,key=lambda r:(r["hot_hi_C"],r["energy_J"],r["id"])) if board else None
        left=cool["hot_hi_C"] if cool else None
        right=low["hot_lo_C"] if low["pcb_C"]<=R["pcb_C"] else None
        wnd=max(0.,right-left) if left is not None and right is not None else 0.
        rank=dict(**data,candidates=len(grp),energy_id=low["id"],min_action=actions[low["id"]],
             min_J=low["energy_J"],min_hot_C=low["hot_hi_C"],min_gpu_C=low["gpu_peak_C"],
             min_dla_C=low["dla_peak_C"],min_slack_ms=low["slack_ms"],
             min_GPU_J=low["gpu_J"],min_DLA_J=low["dla_J"],min_background_J=low["background_J"],
             inlet_delta_DLA_GPU_C=low["inlet_dla_C"]-low["inlet_gpu_C"],min_PCB=low["pcb_C"],
             cool_id=cool["id"] if cool else None,cool_C=left,window_C=wnd,
             window_lower_C=left if wnd>0 else None,window_upper_C=right if wnd>0 else None,
             peak_gap_C=low["hot_hi_C"]-left if left is not None else None)
        for lim in R["limits_C"]:
            safe=sorted([r for r in grp if r[f"status_{lim}"]=="safe"],key=lambda r:(r["energy_J"],r["id"]))
            unresolved=sum(r[f"status_{lim}"]=="unresolved" for r in grp)
            classification=("minimum_safe" if low[f"status_{lim}"]=="safe" else
                "alternative_safe" if low[f"status_{lim}"]=="hot" and safe else
                "pool_no_safe" if not safe and not unresolved else "unresolved")
            best=safe[0] if safe else None
            ranks.append(rank|dict(limit_C=lim,classification=classification,safe_n=len(safe),
                       unresolved_n=unresolved,history_safe=low[f"history_safe_{lim}"],
                       safe_id=best["id"] if best else None,
                       safe_action=actions[best["id"]] if best else None,
                       safe_J=best["energy_J"] if best else None,safe_hot_C=best["hot_hi_C"] if best else None,
                       safe_cost_pct=(best["energy_J"]/low["energy_J"]-1)*100 if best else None))
        if wnd>0:
            optimum=np.inf
            for r in sorted(board,key=lambda r:(r["hot_hi_C"],r["energy_J"],r["id"])):
                if r["energy_J"]<optimum and r["hot_hi_C"]<right:
                    optimum=r["energy_J"]
                    curves.append(data|dict(budget_from_C=r["hot_hi_C"],upper_window_C=right,
                            safe_id=r["id"],min_safe_J=optimum))
    save("rankings.csv.gz",ranks)
    save("safe_energy_curves.csv.gz",curves)
    print("Certificates",len(certified),"ranking groups",len(ranks),"curve steps",len(curves),flush=True)

if __name__=="__main__":
    import sys
    if "--smoke" in sys.argv:
        n=catalog()[0]["symmetric"][0]
        e=electric("UNet","jpe_central","joint")
        a=((408,614.4,0,3),)
        q=event_power(intervals(make_schedule("UNet",(((2,3),2),),a,"joint"),e.clocks),e)
        for fb in ("zero","freq"):
            hot=Replay(n,e,fb,"original")
            initial=hot.idle(50)
            rec,_,_=hot.result(q,initial,50)
            legacy,_=independent_replay(hot.net,e,list(zip(q[0],q[1],q[3],np.array(e.clocks[0])[q[2]])),
                                      initial,50,fb,None,independent=True)
            assert abs(legacy["hotspot_hi_C"]-rec["hot_hi_C"])<1e-8
        print("Zero and frequency-dependent smoke certificates agree",flush=True)
    else:
        if "--merge" in sys.argv:
            parts=[[],[],[],[]]
            for shard in range(len(SHARDS)):
                with gzip.open(OUT/".parts"/(str(shard)+".json.gz"),"rt",encoding="utf8") as f:
                    for a,b in zip(parts,json.load(f)):
                        a.extend(b)
            assert len(parts[0])==len(Study().recipes)
            archive(*parts)
        else:
            run(int(sys.argv[2]) if len(sys.argv)>2 and sys.argv[1]=="--shard" else None)
