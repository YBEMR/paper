"""Certify new capacity-scaled schedules and carry a sustained-load heat history."""
from collections import defaultdict
from functools import lru_cache
from itertools import product
import json

import numpy as np

from common import B_NAMES,LIMITS,OUT,PAIRS,R,dump_csv,dump_json,read_csv
from models import Electric, modes
from physics import catalog
from study import certify_schedule,ledger,replay

def state_end(net,el,data,ambient,feedback,entry):
    # Reuse the same constant-power affine transitions as the frozen replay.
    t=np.array([b-a for a,b,_,_ in data])
    q=np.vstack([w for _,_,w,_ in data])
    f=np.array([k for _,_,_,k in data])
    n=len(net.c)
    a=np.empty((len(data),n,n))
    b=np.empty((len(data),n))
    for clock,beta in el.slopes(feedback).items():
        take=np.flatnonzero(f==clock)
        if not len(take):
            continue
        rate,v,w=modes(net,beta)
        heat=q[take]@net.injection.T
        heat[:,net.gpu]+=beta*(ambient-70.)
        steady=np.linalg.solve(net.matrix(beta),heat.T).T
        a[take]=(v[None,:,:]*np.exp(-t[take,None]*rate)[:,None,:])@w
        b[take]=steady-np.einsum("ijk,ik->ij",a[take],steady)
    jump=1
    while jump<len(data):
        b[jump:]+=np.einsum("ijk,ik->ij",a[jump:],b[:-jump])
        a[jump:]=a[jump:]@a[:-jump]
        jump*=2
    return b[-1]+a[-1]@(entry-ambient)+ambient

def idle_entry(net,el,ambient,feedback):
    clocks=tuple(f[0] for f in el.clocks)
    return net.steady(el.base(clocks),ambient,el.slopes(feedback)[clocks[0]])

def load_deck():
    raw=json.loads((OUT/"flows.json").read_text(encoding="utf8"))
    return {b:{f:tuple((tuple(r),s) for r,s in pp) for f,pp in flows.items()} for b,flows in raw.items()}

def menu_deck():
    raw=json.loads((OUT/"menus.json").read_text(encoding="utf8"))
    return {k:{name:tuple(x) for name,x in roles.items()} for k,roles in raw.items()}

def action_at(menus,b,rate):
    return menus[f"{b}:{rate[0]}/{rate[1]}"]

def recipes(menus,b,phases,roles=None):
    records=[action_at(menus,b,rate) for rate,_ in phases]
    if not all(records):
        return {}
    labels=roles or tuple(dict.fromkeys(key for row in records for key in row))[:R["screen"]["pool_limit"]]
    pool=defaultdict(list)
    for label in labels:
        recipe=tuple(row.get(label,row["minimum"]) for row in records)
        pool[recipe].append(label)
    return pool

def activity(s):
    stages,switches,edges,slack,n=s
    loads=[0.]*4
    for a,b,resource,_ in stages:
        loads[resource]+=b-a
    return {**{k:loads[i]/edges[-1] for i,k in enumerate(("cpu_pre","gpu","dla","cpu_post"))},
            "reserved_switch_s":sum(b-a for a,b,_,_ in switches),"requests":n,
            "slack_ms":1000*slack,"switches":len(switches)}

def certificate(net,el,dat,entry,ambient,feedback,seam=None,trace=False,independent=False):
    record,points=replay(net,el,dat,entry,ambient,feedback,seam,trace=trace,independent=independent)
    return record,points

class Study:
    def __init__(self):
        self.nets,self.provenance=catalog()
        self.flows=load_deck()
        self.menus=menu_deck()
        self.electric={b:Electric("MAXN",(PAIRS[i][0],b)) for i,b in enumerate(B_NAMES)}

    @lru_cache(maxsize=12)
    def history_data(self,b,pct,role,return_to_idle=False):
        phase=self.flows[b][f"constant_{pct}"][0][0]
        options=action_at(self.menus,b,phase)
        el=self.electric[b]
        act=options.get(role,options["minimum"])
        horizon=R["replay"]["history_s"]
        s=certify_schedule(el,[(phase,horizon)],[act])
        if return_to_idle and s[3]>=-1e-9:
            stages,switches,edges,slack,n=s
            tail=[]
            for j,f in enumerate(act[:2]):
                if f==el.clocks[j][0]:
                    continue
                release=max(horizon,max((end for _,end,lane,_ in stages if lane==j+1),default=0.))
                if release+.0005>horizon+.3:
                    return None,slack,phase,None
                tail.append((release,release+.0005,j+1,el.clocks[j][0]))
            s=(stages,[*switches,*tail],edges,slack,n)
        return (ledger(el,s),s[3],phase,options.get(role,options["minimum"])) if s[3]>=-1e-9 else (None,s[3],phase,None)

    @lru_cache(maxsize=200)
    def entry(self,b,model,ambient,feedback,style):
        net,el=self.nets[model],self.electric[b]
        if style=="cold":
            return np.full(len(net.c),ambient)
        idle=idle_entry(net,el,ambient,feedback)
        if style=="idle":
            return idle
        data,_,_,_,_=self.diagnostic_history(b)
        return state_end(net,el,data,ambient,feedback,idle)

    @lru_cache(maxsize=4)
    def diagnostic_history(self,b):
        for pct,role in product((78,60,40),("minimum","balance","compat_cool","open_cool")):
            data,slack,rate,act=self.history_data(b,pct,role)
            if data is not None:
                return data,pct,role,rate,act
        raise RuntimeError("No timing-admissible history for "+b)

    def valid_history(self,b,model,ambient,feedback,limit):
        net,el=self.nets[model],self.electric[b]
        idle=idle_entry(net,el,ambient,feedback)
        # The choice rule prefers the highest certified prior throughput, then
        # the thermal-neutral energy role before a bounded pool alternative.
        for pct in (78,60,40):
            seen=set()
            for role in ("minimum","compat_cool","open_cool","open_dla_cool"):
                data,slack,rate,act=self.history_data(b,pct,role,return_to_idle=True)
                if data is None or act in seen:
                    continue
                seen.add(act)
                record,_=certificate(net,el,data,idle,ambient,feedback)
                if record[f"status_{limit}"]=="safe":
                    return state_end(net,el,data,ambient,feedback,idle),dict(load_pct=pct,role=role,rate=rate,
                           action=act,slack_ms=1000*slack,history_peak_C=record["hotspot_hi_C"],
                           minimum_clocks_at_handoff=True)
        return None,None

def settings(b,flow,h):
    if h!=16:
        return product(R["replay"]["long_models"],(50,),("idle","history"),("zero",))
    if b==B_NAMES[2] and flow in ("load_40_78","composition_78","constant_78","constant_90"):
        return product(R["replay"]["short_models"],(35,50),("cold","idle","history"),("zero",))
    if b==B_NAMES[0] and flow=="constant_78":
        return product(("symmetric","gpu_local","composite","open_200","open_gpu","open_dla"),
                       (35,50),("cold","history"),("zero","uniform","freq"))
    if b==B_NAMES[2]:
        return product(("symmetric","composite","open_200","open_dla"),(35,50),("cold","idle"),("zero","freq"))
    return product(("symmetric","composite","open_200"),(35,50),("cold","history"),("zero",))

def main():
    study=Study()
    timings,rows,trace=[],[],[]
    for b,el in study.electric.items():
        for flow,p16 in study.flows[b].items():
            for horizon in (16,*R["replay"]["long_s"]):
                long=horizon!=16
                if long and (b!=R["replay"]["long_pair"] or flow not in R["replay"]["long_flows"]):
                    continue
                phases=tuple((rate,seconds*horizon//16) for rate,seconds in p16)
                pool=recipes(study.menus,b,phases,R["replay"]["long_roles"] if long else None)
                for i,(actions,roles) in enumerate(pool.items()):
                    s=certify_schedule(el,phases,actions)
                    meta=dict(pair=b,flow=flow,duration_s=horizon,recipe=i,roles="|".join(roles),
                              actions=json.dumps(actions), phases=json.dumps(phases))
                    meta.update(activity(s))
                    meta["timing"]="pass" if s[3]>=-1e-9 else "deadline"
                    timings.append(meta)
                    if meta["timing"]!="pass":
                        continue
                    if i>=3 and b!=B_NAMES[2] and not any(x in roles for x in ("minimum","compat_cool","open_cool")):
                        continue
                    dat=ledger(el,s)
                    seam=s[2][1] if len(phases)>1 else None
                    for model,ambient,entry,feedback in settings(b,flow,horizon):
                        net=study.nets[model]
                        initial=study.entry(b,model,ambient,feedback,entry)
                        record_context=meta|dict(model=model,route=study.provenance[model]["registered_route"],
                                ambient_C=ambient,entry=entry,feedback=feedback,entry_peak_C=max(initial[:3]))
                        if entry=="history":
                            _,level,history_role,_,_=study.diagnostic_history(b)
                            record_context.update(history_load_pct=level,history_role=history_role)
                        wave=(b==B_NAMES[2] and flow=="load_40_78" and ambient==50 and entry=="idle"
                              and model in ("symmetric","open_200","open_gpu","open_dla")
                              and any(label in roles for label in ("minimum","open_cool","open_dla_cool")))
                        verify=(b==B_NAMES[2] and flow=="constant_40" and horizon==16 and i==0
                                and ambient==50 and entry=="cold" and feedback=="zero")
                        record,ts=certificate(net,el,dat,initial,ambient,feedback,seam,wave,verify)
                        rows.append(record_context|record|dict(independent=verify))
                        trace.extend(record_context|p for p in ts)
            dump_csv("timing.csv.gz",timings)
            dump_csv("continuous.csv.gz",rows)
            dump_csv("trace.csv.gz",trace)
            print("replay",b,flow,len(rows),flush=True)

if __name__=="__main__":
    main()
