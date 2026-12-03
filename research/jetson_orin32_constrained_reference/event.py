"""Nonpreemptive request replay and continuous thermal checks over a finite menu."""

import argparse
import heapq
from dataclasses import dataclass
from itertools import product
import json

import numpy as np

from platform32 import Electrical, EPS, LIMIT, NODE, REG, RESULTS, SERVICE, TREF, heat_net, save
from steady import choices, describe, electrothermal, scope_mask

EPS_T = REG["event"]["temperature_guard_c"]
TILE = SERVICE["tile_s"]


@dataclass
class Tile:
    tag: str
    freq: tuple
    quotas: tuple
    tasks: list
    intervals: list


def build_tile(tag, el, gpu, dla, a_dla, b_dla, load, bypass):
    # Pre and post have dedicated cores but inject into one CPU thermal node.
    jobs, ready = [],[]
    for kind, quota, count in (("A",a_dla,2*REG["loads_a"]),("B",b_dla,2*load)):
        for j in range(count):
            dev = "dla" if ((j+1)*2*quota)//count > (j*2*quota)//count else "gpu"
            pre,post = el.cpu(kind,dev)
            base_release = j*SERVICE["release_span_s"]/count
            if kind=="B":
                base_release += 0.37*SERVICE["release_span_s"]/count
            release = SERVICE["switch_ms"]/1000+base_release
            deadline = release+SERVICE["deadline_ms"]["AB".index(kind)]/1000
            stages = [(0,pre,"pre"), *el.main(kind,dev,gpu,dla), (3,post,"post")]
            heapq.heappush(ready,(release,len(jobs),0))
            jobs.append((kind,dev,release,min(deadline,TILE),stages))
    free = np.zeros(4)
    events = []
    operations = []
    while ready:
        time,i,j = heapq.heappop(ready)
        kind,dev,release,deadline,stages = jobs[i]
        resource,dt,label = stages[j]
        begin = max(free[resource],time)
        finish = begin+dt
        if finish>deadline+EPS:
            return None
        free[resource] = finish
        if j+1<len(stages):
            heapq.heappush(ready,(finish,i,j+1))
        if resource in (0,3):
            w,node = el.power["cpu_each"],0
        else:
            node = resource
            w = el.source_power(kind,"gpu" if node==1 else "dla",gpu if node==1 else dla)
        events.extend(((begin,node,w),(finish,node,-w)))
        operations.append(dict(request=i,kind=kind,device=dev,release_s=release,deadline_s=deadline,
                               stage=label,resource=resource,start_s=begin,end_s=finish,w=w))
    base = el.base_w(gpu,dla,bypass)
    times = sorted({0.0, TILE, SERVICE["switch_ms"]/1000, *(row[0] for row in events)})
    by_time = {}
    for t,i,w in events:
        by_time.setdefault(t,np.zeros(6))[i] += w
    q = base.copy()
    ledger = []
    for start,end in zip(times,times[1:]):
        q += by_time.get(start,0)
        if end>start+1e-12:
            ledger.append((start,end,q.copy()))
    assert len(operations)==sum(len(job[-1]) for job in jobs)
    assert np.allclose(sum((end-start)*q for start,end,q in ledger).sum(),
                       TILE*base.sum()+sum((row["end_s"]-row["start_s"])*row["w"] for row in operations))
    return Tile(tag,(gpu,dla),(a_dla,b_dla),operations,ledger)


def menu(el, load, net, bypass, fixed=False):
    grid = el.capacity(load)
    if fixed:
        mask = scope_mask(grid,el.op["fixed"][-1])
    else:
        mask = scope_mask(grid,None)
    selected = np.flatnonzero(grid["cap"] & grid["budget"] & mask)
    if not len(selected):
        return {}, "D"
    e,t,_ = electrothermal(el,grid,selected,net,bypass)
    hot,margin,energy,cool,safe,ties,best,_ = choices(e,t)
    category = "A" if margin[best]<=EPS else "B" if len(safe) else "C"
    orders = {
        "energy":energy,
        "hot":cool,
        "ttp":np.lexsort((e,t[:,4])),
        "slack":np.lexsort((e,np.max(grid["u"][selected],axis=1))),
        "safe_energy":safe,
    }
    candidates = {}
    seen = {}
    suffix = str(load)
    for label,order in orders.items():
        for i in order:
            row = describe(grid,selected[i])
            key = (row["gpu_mhz"],row["dla_mhz"],row["a_dla"],row["b_dla"])
            if key not in seen:
                tag = suffix + "_" + label
                seen[key] = build_tile(tag,el,*key,load,bypass)
            if seen[key] is not None:
                tile = seen[key]
                candidates[tile.tag] = tile
                break
    return candidates,category


def with_switch(tile, prior):
    switch_end = SERVICE["switch_ms"]/1000
    extra = np.array([0,*[w*int(a!=b) for a,b,w in
                          zip(tile.freq,prior,SERVICE["switch_extra_w"])],0,0,0])
    return [(start,end,w+(extra if end<=switch_end+EPS else 0)) for start,end,w in tile.intervals]


class Flow:
    """Exact affine propagation from the frozen attribution modal formulation."""
    def __init__(self, net, alpha):
        self.net, self.alpha = net,alpha
        self.root = np.sqrt(net.c)
        self.cache = {}

    def operators(self, q, dt):
        key = (tuple(q),round(dt,13))
        if key not in self.cache:
            beta = self.alpha*q
            g = self.net.g-np.diag(beta)
            lam,v = np.linalg.eigh(-g/np.outer(self.root,self.root))
            assert np.max(lam)<0
            factor = np.expm1(lam*dt)
            int1 = factor/lam
            int2 = (factor-lam*dt)/lam**2
            src = q+beta*(self.net.ambient-TREF)
            forward = self.root[:,None]*v
            reverse = v.T/self.root[None,:]
            semigroup = (forward*np.exp(lam*dt))@reverse
            shift = ((src/self.root @ v)*int1)@reverse
            energy_kernel = ((forward*int1)@reverse)@beta
            energy_shift = dt*src.sum()+((src/self.root @ v)*int2)@reverse@beta
            self.cache[key] = semigroup,shift,energy_kernel,energy_shift,float(-lam[0])
        return self.cache[key]


class CompiledTile:
    def __init__(self, tile, prior, flow):
        self.ambient, self.root = flow.net.ambient, flow.root
        self.alpha, self.g = flow.alpha,flow.net.g
        ops = with_switch(tile,prior)
        self.until = np.array([end for _,end,_ in ops])
        self.dt = np.array([end-start for start,end,_ in ops])
        self.q = np.array([q for _,_,q in ops])
        self.beta = self.alpha*self.q
        self.src = self.q+self.beta*(self.ambient-TREF)
        transfers, offsets = [np.eye(6)],[np.zeros(6)]
        energy_g,energy_off = np.zeros(6),0
        fastest = []
        for (_,_,q),dt in zip(ops,self.dt):
            trans,shift,e_g,e_off,rate = flow.operators(q,dt)
            g,off = transfers[-1],offsets[-1]
            energy_g += g@e_g
            energy_off += off@e_g+e_off
            transfers.append(g@trans)
            offsets.append(off@trans+shift)
            fastest.append(rate)
        self.a,self.b,self.fastest = np.array(transfers),np.array(offsets),np.array(fastest)
        self.energy_g,self.energy_off = energy_g,energy_off

    def execute(self,x,retain=False):
        values = x @ self.a + self.b
        # For each constant-power interval, bound second derivatives using a
        # contraction in the capacity-weighted coordinates (negative symmetric generator).
        first = (self.src - values[:-1]@self.g + values[:-1]*self.beta)/self.root**2
        curvature = (self.fastest*np.linalg.norm(first*self.root,axis=1))[:,None]/self.root
        width = self.dt[:,None]
        error = np.where(np.abs(first)>curvature*width+1e-12,0,curvature*width**2/8)
        upper = np.maximum(values[:-1],values[1:])+error
        lower_bound_on_max = np.max(values,axis=0)+self.ambient
        upper_c = np.max(upper,axis=0)+self.ambient
        power = np.max((self.src+self.beta*upper).sum(axis=1))
        information = [values[-1],x@self.energy_g+self.energy_off,lower_bound_on_max,upper_c,power]
        if retain:
            information.append(values+self.ambient)
        return information


def idle_state(el,net,bypass):
    initial_freq = (min(el.op["gpu"]),min(el.op["dla"]))
    idle = el.base_w(*initial_freq,bypass)
    initial = net.steady(idle,el.alpha)[0]-net.ambient
    return initial,initial_freq


def section(length,tile,prior,x,flow,compiled,keep=False):
    assert length%TILE==0
    energy=0
    lo,hi,power=np.full(6,-np.inf),np.full(6,-np.inf),0
    trace=[]
    repeat = int(length/TILE)
    for n in range(repeat):
        key = (tile.tag,prior)
        if key not in compiled:
            compiled[key] = CompiledTile(tile,prior,flow)
        op = compiled[key]
        row = op.execute(x,keep)
        x,e,l,h,p=row[:5]
        energy+=e
        lo,hi,power=np.maximum(lo,l),np.maximum(hi,h),max(power,p)
        if keep:
            times = np.r_[0,op.until]
            points = np.searchsorted(times,np.linspace(0,TILE,9),side="right")-1
            for p in np.unique(np.r_[points, np.argmax(row[5][:,:3].max(axis=1)), np.argmax(row[5][:,4])]):
                trace.append((times[p]+n*TILE, *row[5][p]))
        prior=tile.freq
    return x,energy,lo,hi,power,trace


def classification(lo,hi,power):
    if power>REG["power_limit_w"]+EPS:
        return "budget_upper_exceeded"
    if np.any(lo>LIMIT+EPS_T):
        return "violates_temperature"
    if np.all(hi<=LIMIT-EPS_T):
        return "safe"
    return "unresolved"


def evaluate(plan, phases, el, net, bypass, flow, compiled, resets=False, keep=False):
    start, default_freq = idle_state(el,net,bypass)
    x,prior = start,default_freq
    lo,hi,energy,power = np.full(6,-np.inf),np.full(6,-np.inf),0,0
    trace,boundaries = [],[]
    time=0
    last_load=None
    for tile,(load,duration) in zip(plan,phases):
        if resets and load!=last_load:
            x,prior=start,default_freq
        initial=x.copy()
        x,e,l,h,p,tr = section(duration,tile,prior,x,flow,compiled,keep)
        lo,hi,energy,power=np.maximum(lo,l),np.maximum(hi,h),energy+e,max(power,p)
        if keep:
            trace.extend((time+t,*v) for t,*v in tr)
            boundaries.append((time, duration, initial+net.ambient, x+net.ambient,l,h))
        prior=tile.freq
        last_load=load
        time+=duration
    return dict(energy_j=energy,hotspot_lo_c=max(lo[:3]),hotspot_hi_c=max(hi[:3]),ttp_lo_c=lo[4],
                ttp_hi_c=hi[4],internal_hi_c=hi[3],cpu_hi_c=hi[0],gpu_hi_c=hi[1],dla_hi_c=hi[2],
                power_upper_w=power,verdict=classification(lo,hi,power)),trace,boundaries


def select_b_conditions(output):
    from audit import csv_rows
    by_spec = {}
    for file in sorted(output.glob("steady_*_*.csv.gz")):
        for row in csv_rows(file):
            if row["scope"]!="full" or row["category"]!="B":
                continue
            group=(row["mode"],row["power"],float(row["rpa"]))
            priority=(row["thermal"]!="symmetric",float(row["bypass"]),int(row["fallback"]),
                      row["timing"],row["thermal"],float(row["ambient_c"]),int(row["b_per_s"]))
            if group not in by_spec or priority<by_spec[group][0]:
                by_spec[group]=(priority,row)
    for (mode,power,rpa),(_,row) in sorted(by_spec.items()):
        yield [mode,power,row["thermal"],bool(int(row["fallback"])),float(row["ambient_c"]),
               rpa,1,float(row["bypass"])],row["timing"]


def split_phases(phases):
    for load,duration in phases:
        if load==max(REG["loads_b"]) and duration>TILE:
            yield load,TILE
            yield load,duration-TILE
        else:
            yield load,duration


def greedy(options,phases,el,net,bypass,flow,compiled):
    state,prior=idle_state(el,net,bypass)
    plan,windows=[],[]
    for load,duration in phases:
        for _ in range(int(duration/TILE)):
            scored=[]
            for tile in options[load].values():
                nxt,e,lo,hi,watts,_=section(TILE,tile,prior,state,flow,compiled)
                status=classification(lo,hi,watts)
                scored.append(((status!="safe",watts>40,max(hi-LIMIT) if status!="safe" else e,e),
                               tile,nxt))
            _,tile,state=min(scored,key=lambda item:item[0])
            prior=tile.freq
            if plan and windows[-1][0]==load and plan[-1].tag==tile.tag:
                windows[-1]=(load,windows[-1][1]+TILE)
            else:
                plan.append(tile)
                windows.append((load,TILE))
    return tuple(plan),tuple(windows)


def window_history(plan,segments,el,net,bypass,flow,compiled):
    state,prior=idle_state(el,net,bypass)
    pos=0
    for tile,(_,duration) in zip(plan,segments):
        for _ in range(int(duration/TILE)):
            cold=net.steady(el.base_w(*prior,bypass),el.alpha)[0]-net.ambient
            nxt,_,l,h,watts,_=section(TILE,tile,prior,state,flow,compiled)
            _,_,cl,ch,cw,_=section(TILE,tile,prior,cold,flow,compiled)
            yield dict(time_s=pos,tile=tile.tag,verdict=classification(l,h,watts),
                       cold_verdict=classification(cl,ch,cw),hotspot_hi_c=max(h[:3]),
                       cold_hotspot_hi_c=max(ch[:3]),ttp_hi_c=h[4],cold_ttp_hi_c=ch[4],
                       initial_hotspot_c=max(state[:3])+net.ambient,
                       initial_ttp_c=state[4]+net.ambient,initial_internal_c=state[3]+net.ambient)
            state,prior=nxt,tile.freq
            pos+=TILE


def run(output):
    policy_rows=[]; all_policies=[]; task_rows=[]; traces=[]; sections=[]; witness=[]; menus=[]; histories=[]
    specs=REG["event"]["conditions"]
    # Max fixed controls add all observed category representatives for the first
    # three registered scenarios. Low fixed is a predeclared capacity control.
    cases=[(f"E{i+1}","full",spec,"nominal") for i,spec in enumerate(specs)]
    cases.extend((f"E{i+1}_fixed","high_fixed",specs[i],"nominal") for i in (0,1,2))
    cases.append(("E1_low_fixed","low_fixed",specs[0],"nominal"))
    conflicts=[(f"B{i+1}","full",spec,timing) for i,(spec,timing) in enumerate(select_b_conditions(output))]
    cases.extend(conflicts)
    for r in sorted({spec[5] for _,_,spec,_ in conflicts}):
        label,scope,spec,timing=min((v for v in conflicts if v[2][5]==r),
            key=lambda v:(v[2][0]!="maxn",v[2][1]!="nominal",v[2][1]))
        for c in (0.5,2):
            cases.append((f"{label}_C{c:g}",scope,[*spec[:6],c,spec[7]],timing))
    for label,scope,spec,timing in cases:
        mode,power,family,fb,amb,rpa,scale,bypass=spec
        net=heat_net(family,rpa,amb,scale)
        el=Electrical(mode,power,timing,fb)
        flow,compiled=Flow(net,el.alpha),{}
        options={}
        for load in REG["loads_b"]:
            if scope=="low_fixed":
                original=el.op
                el.op=original|{"fixed":[original["fixed"][0]]}
                options[load],category=menu(el,load,net,bypass,True)
                el.op=original
            else:
                options[load],category=menu(el,load,net,bypass,scope=="high_fixed")
            menus.append(dict(case=label,scope=scope,mode=mode,power=power,family=family,
                              timing=timing,fallback=int(fb),ambient_c=amb,rpa=rpa,c_scale=scale,bypass=bypass,
                              b_per_s=load,steady_category=category,menu_size=len(options[load])))
            for tag,tile in options[load].items():
                task_rows.extend(dict(case=label,tile=tag,gpu_mhz=tile.freq[0],dla_mhz=tile.freq[1],
                                      a_dla=tile.quotas[0],b_dla=tile.quotas[1],**row)
                                 for row in tile.tasks)
        for flow_name,phases in REG["event"]["flows"].items():
            windows=tuple(split_phases(phases))
            pools=[tuple(options[load].values()) for load,_ in windows]
            common=dict(case=label,scope=scope,flow=flow_name)
            if any(not pool for pool in pools):
                for policy in ("energy","independent","joint"):
                    policy_rows.append(dict(**common,policy=policy,verdict="empty_menu",combinations=0))
                continue
            independent=greedy(options,phases,el,net,bypass,flow,compiled)
            plans={}
            for plan,segments in [(p,windows) for p in product(*pools)]+[independent]:
                signature="|".join(f"{t.tag}@{seconds:g}" for t,(_,seconds) in zip(plan,segments))
                plans.setdefault(signature,(plan,segments))
            all_rows=[]
            for signature,(plan,segments) in plans.items():
                row,_,_=evaluate(plan,segments,el,net,bypass,flow,compiled)
                reset,_,_=evaluate(plan,segments,el,net,bypass,flow,compiled,resets=True)
                all_rows.append((row,reset,plan,segments))
                all_policies.append(dict(**common,plan=signature,**row,
                                         reset_verdict=reset["verdict"],reset_hot_hi_c=reset["hotspot_hi_c"],
                                         reset_ttp_hi_c=reset["ttp_hi_c"]))
            allowed=[v for v in all_rows if v[0]["verdict"]!="budget_upper_exceeded"]
            energy=min(allowed or all_rows,key=lambda v:v[0]["energy_j"])[2:]
            safe=[v for v in allowed if v[0]["verdict"]=="safe"]
            joint=min(safe,key=lambda v:v[0]["energy_j"])[2:] if safe else None
            min_energy=min((v[0]["energy_j"] for v in allowed),default=float("nan"))
            for policy,selection in (("energy",energy),("independent",independent),("joint",joint)):
                shared=dict(**common,policy=policy, combinations=len(all_rows),safe_combinations=len(safe),
                            changed_verdict=sum(a["verdict"]!=b["verdict"] for a,b,_,_ in all_rows))
                if selection is None:
                    policy_rows.append(dict(**shared,verdict="no_certified_safe_menu_plan"))
                    continue
                plan,segments=selection
                row,tr,bd=evaluate(plan,segments,el,net,bypass,flow,compiled,keep=True)
                reset,_,_=evaluate(plan,segments,el,net,bypass,flow,compiled,resets=True)
                signature="|".join(f"{t.tag}@{duration:g}" for t,(_,duration) in zip(plan,segments))
                policy_rows.append(dict(**shared,plan=signature,**row,extra_j=row["energy_j"]-min_energy,
                    reset_verdict=reset["verdict"],reset_hot_hi_c=reset["hotspot_hi_c"],reset_ttp_hi_c=reset["ttp_hi_c"]))
                witness.append(dict(case=label,flow=flow_name,policy=policy,plan=plan,phases=segments,
                                    result=row,spec=spec,timing=timing))
                if policy=="energy":
                    histories.extend(dict(**common,**entry) for entry in
                        window_history(plan,segments,el,net,bypass,flow,compiled))
                for t,*values in tr:
                    traces.append(dict(case=label,flow=flow_name,policy=policy,time_s=t,
                                       **{n+"_c":v for n,v in zip(NODE,values)}))
                for j,(time,duration,start,end,lower,upper) in enumerate(bd):
                    tile=plan[j]
                    sections.append(dict(**common,policy=policy,time_s=time,duration_s=duration,
                        gpu_mhz=tile.freq[0],dla_mhz=tile.freq[1],a_dla_per_s=tile.quotas[0],b_dla_per_s=tile.quotas[1],
                        **{f"{phase}_{name}_c":v for phase,values in
                           zip(("start","end","peak_lo","peak_hi"),(start,end,lower,upper))
                           for name,v in zip(NODE,values)}))
        print(label, {b:len(v) for b,v in options.items()},flush=True)
    save(output,"event_menu",menus)
    save(output,"event_selected",policy_rows)
    save(output,"event_candidates",all_policies,True)
    save(output,"event_sections",sections)
    save(output,"event_window_history",histories,True)
    labels=[label for label,_,_,_ in cases]
    for n,first in enumerate(range(0,len(labels),4),1):
        selected=set(labels[first:first+4])
        save(output,f"event_trace_{n:02d}",[r for r in traces if r["case"] in selected],True)
        save(output,f"event_tasks_{n:02d}",[r for r in task_rows if r["case"] in selected],True)
    return witness


if __name__=="__main__":
    from audit import independent_event_checks
    parser=argparse.ArgumentParser()
    parser.add_argument("--output",type=lambda s:RESULTS.parent/s,default=RESULTS)
    output=parser.parse_args().output
    independent_event_checks(output,run(output))
