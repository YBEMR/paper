"""Common-budget Chapter 3 Jetson search adapter with frequency and search ablations."""
import argparse
from functools import lru_cache
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter
import sys

import numpy as np

from network import HERE, OUT, REG, Plant, catalog
from replay_study import chop, electrical, estimate
from cross_validation import Replay, action, csv_rows, read, recipe_text, save, write
from thermal import verify_schedule
from dp_study import ClockPlan, fixture

sys.path[:0]=[str(HERE.parent/"jetson_orin32_ch3_migration"),
              str(HERE.parent/"jetson_orin32_ch3_dynamic_feasibility")]
from binding import bind
from catalog import analytics
import windows
from windows import Node, digest, run_beam

ARMS=("full","no_heat_guidance","ordinary_dp")
WINDOW_LIMIT=REG["compute_limit_C"]
windows.POLICIES["no_heat_guidance"]=(4,"none")


def frozen_selection():
    nets,_=catalog()
    primary=[x for x in REG["selection"]["anchored"] if x in nets]
    alternatives=[x for x in REG["selection"]["negative"] if x in nets]
    available={r["model"] for r in csv_rows(OUT/"screening_topology.csv.gz")+
               csv_rows(OUT/"screening_parameters.csv.gz") if r["pool"]=="free" and
               float(r["ambient_C"])==35 and int(r["power_legal"])>0 and int(r["common_safe"])==0}
    negative=next((x for x in alternatives if x in available),alternatives[-1])
    selected=tuple(dict.fromkeys([*primary,negative]))
    assert len(selected)<=REG["selection"]["max_models"]
    receipt=dict(models=selected,negative=negative,zero_coverage=sorted(available&set(alternatives)),
                 screening_sha256={n:sha256((OUT/n).read_bytes()).hexdigest() for n in
                                   ("screening_topology.csv.gz","screening_parameters.csv.gz")})
    path=OUT/"algorithm_selection.json"
    if path.exists():
        assert read(path)==(receipt|dict(models=list(selected))),"selection changed"
    else:
        write(path,receipt)
    return selected


@lru_cache(None)
def inputs(flow):
    frozen, provenance=bind()
    platform,capacity,book=electrical()
    phases=book[flow]
    menu, heats, receipts={}, {}, []
    for a,b,_ in phases:
        grid=capacity.grid(a,b)
        ids=np.flatnonzero(grid.allowed)
        candidates=analytics(grid,ids,platform,(a,b),frozen)
        indices={action(grid.quota[i]):i for i in ids if action(grid.quota[i]) in candidates}
        # Keep one analytically selected action per available frequency pair before
        # filling remaining slots by reference energy. This keeps the policy common.
        ordered=sorted(indices,key=lambda x:(grid.heat[indices[x]].sum(),x))
        representatives={}
        for act in ordered:
            representatives.setdefault(act.freq,act)
        keys=tuple(dict.fromkeys([*representatives.values(),*ordered]))[:REG["selection"]["common_menu_size"]]
        menu[a,b]=keys
        heats[a,b]=np.array([grid.heat[indices[x]] for x in keys])
        receipts.extend(dict(flow=flow,a=a,b=b,action=x.text,frequency_representative=x in representatives.values())
                        for x in keys)
    return phases,menu,heats,frozen,provenance,receipts


old_select=windows.select


def select(pool,width,risk,diverse):
    if risk!="none":
        return old_select(pool,width,risk,diverse)
    order=sorted(pool,key=lambda n:(n.energy,n.seq))
    if len(order)<=width:
        return order
    candidates=[dict(id=i,config=n.seq,energy=n.energy,drain=n.drain,risk=0.) for i,n in enumerate(order)]
    return [order[x["id"]] for x in diverse(candidates,False)[:width]]


def constraint_vector(x):
    return np.r_[x[:3],0.,0.,0.]


def clean(reading):
    return {k:(None if isinstance(v,float) and not np.isfinite(v) else v) for k,v in reading.items()}


class Problem:
    def __init__(self,plant,phases,menu,heats):
        self.plant=plant
        self.replay=Replay(plant.base,phases)
        self.rates=tuple((a,b) for a,b,t in phases for _ in range(t))
        self.menu=menu
        self.projections={}
        for rate, actions in menu.items():
            table=[]
            for obj, q in zip(actions,heats[rate]):
                j=plant.index(obj.gpu)
                v=plant.vectors[j]
                M=(v*np.exp(plant.rates[j])) @ v.T
                M *= plant.root[None,:]/plant.root[:,None]
                steady=plant.steady(q,j)
                table.append((M[:3],steady[:3]-M[:3]@steady))
            if table:
                self.projections[rate]=tuple(np.array(x) for x in zip(*table))

    def initial(self):
        y=self.plant.initial
        m=float(max(y[:3])-WINDOW_LIMIT)
        u=constraint_vector(y)
        return Node("root",(),y,u,u,0.,0.,0.,m,m,m,m)

    def step(self,parent,act,risk):
        seq=parent.seq+(act,)
        start=len(parent.seq)
        stop=len(seq)
        final=stop==len(self.rates)
        stop += self.replay.tail if final else 0.
        s=self.replay.make(seq)
        due=s.stream.deadline<=stop+1e-9
        if np.any(s.end[due,3]>s.stream.deadline[due]+1e-9):
            return None,"deadline"
        ledger=self.plant.slices(self.replay,s,start,stop)
        z,reading,l,h,_=self.plant.calc(ledger,parent.mode)
        if reading["power_lo_w"]>REG["power_limit_W"]+1e-6:
            return None,"power"
        lo=np.maximum(constraint_vector(l),parent.lo)
        hi=np.maximum(constraint_vector(h),parent.hi)
        current=parent.current
        future=current
        if risk!="none":
            initial=parent.mode
            for left in np.arange(start,stop,.25):
                initial=estimate(self.plant,initial,chop(ledger,left,min(left+.25,stop)))
                current=max(current,float(max(initial[:3])-WINDOW_LIMIT))
            future=current
            if not final and self.rates[len(seq)] in self.projections:
                transition,bias=self.projections[self.rates[len(seq)]]
                projected=(transition @ initial+bias).max(axis=1).min()-WINDOW_LIMIT
                future=max(current,float(projected))
        return Node(digest(parent.id,act),seq,z,lo,hi,parent.energy+reading["energy_j"],
                    max(parent.power,reading["power_hi_w"]),float(max(0.,s.end[:,3].max()-len(seq))),
                    current,future,future,float(max(lo[:3])-WINDOW_LIMIT)),"valid"

    def certify(self,seq,independent=True):
        s=self.replay.make(seq)
        slack=float(verify_schedule(s,deadline_relevant=False))
        if slack<-1e-9:
            return dict(status="deadline",slack_s=slack),None,s
        L=self.plant.slices(self.replay,s,0,self.replay.horizon+self.replay.tail)
        _,value,_,_,_=self.plant.qualify(L)
        if independent:
            check=self.plant.independent(L)
            err=abs(check["energy_j"]-value["energy_j"])
            assert err<2e-6, (self.plant.setting.name,err)
            value.update(independent=check["status"],independent_energy_abs_J=err)
        return clean(value|dict(slack_s=slack,switches=len(s.switches))),None,s


def may_be_safe(out):
    return out.get("status")=="safe" and out.get("independent")=="safe"


def clock_work(plant,mapping,stop,thermal,guide_override=None):
    clock=ClockPlan(plant.base,mapping,stop)
    if thermal and guide_override is None:
        guide=clock.guide(plant,mapping)
    else:
        guide=np.zeros(clock.h+1) if guide_override is None else guide_override
    if guide is None:
        return dict(status="guide_unavailable"),None,None
    s,routes,score,states=clock.solve(plant,guide,thermal)
    r,_=clock.certify(plant,s,True)
    return clean(r|dict(dp_score_J=score,dp_transitions=states,
                        gpu_route="/".join(map(str,routes[0])) if routes else "",
                        dla_route="/".join(map(str,routes[1])) if routes else "")),s,routes


def compile_gate(plant):
    clock=ClockPlan(plant.base,fixture(plant.base,"six"),1.3,edge=True)
    a,_,_,_=clock.solve(plant,np.zeros(clock.h+1),False)
    clock.certify(plant,a,True)


def summary_rows(rows):
    paired=[]
    by={(r["model"],r["flow"],r["rep"],r["arm"]):r for r in rows}
    for context in sorted({k[:3] for k in by}):
        full=by.get((*context,"full"))
        if not full:
            continue
        for arm in ARMS[1:]:
            other=by.get((*context,arm))
            if not other:
                continue
            both=full["safe"] and other["safe"]
            row=dict(model=context[0],flow=context[1],rep=context[2],comparison=arm,
                     common_safe=both,full_safe=full["safe"],other_safe=other["safe"],
                     full_first_s=full["first_s"],other_first_s=other["first_s"])
            if both:
                row.update(full_J=full["energy_j"],other_J=other["energy_j"],
                           savings_pct=100*(other["energy_j"]-full["energy_j"])/other["energy_j"])
            paired.append(row)
    return paired


def run(models=None,one=False):
    nets,_=catalog()
    platform,_,_=electrical()
    selected=frozen_selection()
    models=models or selected
    assert all(n in selected for n in models)
    windows.select=select
    compile_gate(Plant(platform,nets["nominal"],35))
    contrasts, menus, layers_all, pairs=[],[],[],[]
    selection=REG["selection"]
    capacity=selection["budget_s"]
    repeats=1 if one else selection["repeats"]
    for name in models:
        plant=Plant(platform,nets[name],35)
        for flow in selection["scenarios"]:
            phases,menu,heats,frozen,provenance,current_menu=inputs(flow)
            if name==models[0]:
                menus.extend(current_menu)
            pending={}
            for repeat in range(repeats):
                for shift in range(len(ARMS)):
                    arm=ARMS[(repeat+shift)%len(ARMS)]
                    context=dict(model=name,flow=flow,rep=repeat+1,arm=arm,budget_s=capacity)
                    p=Problem(plant,phases,menu,heats)
                    with TemporaryDirectory() as d:
                        start=perf_counter()
                        seed,layers,_=run_beam(p,"no_heat_guidance" if arm=="no_heat_guidance" else "chapter3",
                                              "full_menu_per_prefix",frozen["diverse"],Path(d)/"receipt.jsonl",
                                              stage="jetson_platform_adapter",limit=capacity*.75,trials_on=False)
                        beam_time=perf_counter()-start
                    layers_all.extend(context | row for row in layers)
                    incumbent=seed if may_be_safe(seed) else {}
                    first=seed["first_safe_s"]
                    chosen=seed["recipe"] or seed["diagnostic_recipe"]
                    selection_reason="search" if incumbent else "no_safe_candidate"
                    opt={}
                    if len(chosen)==len(p.rates) and beam_time<capacity-1:
                        seq=tuple(action(q) for q in chosen)
                        mapping=p.replay.make(seq)
                        stop=p.replay.horizon+p.replay.tail
                        target=arm!="ordinary_dp"
                        opt,_,_=clock_work(plant,mapping,stop,target)
                        delivered=perf_counter()-start
                        if may_be_safe(opt) and delivered<=capacity and (
                            not incumbent or opt["energy_j"]<incumbent["energy_j"]-1e-9):
                            incumbent=opt
                            first=delivered if first is None else first
                            selection_reason="refinement"
                        key=recipe_text(seq)
                        pending.setdefault(key,(mapping,stop,[]))[2].append(context)
                    contrast=context|dict(status="safe" if incumbent else opt.get("status",seed["disposition"]),
                        safe=bool(incumbent),first_s=first,elapsed_s=perf_counter()-start,beam_s=beam_time,
                        seed_status=seed.get("status",seed["disposition"]),
                        seed_energy_j=seed.get("energy_j"),seed_recipe=recipe_text(tuple(action(q) for q in chosen)),
                        evaluated=seed["evaluated"],adopted=selection_reason,dp_status=opt.get("status"),
                        dp_energy_J=opt.get("energy_j"),dp_transitions=opt.get("dp_transitions"))
                    if incumbent:
                        contrast.update({k:incumbent.get(k) for k in ("energy_j","hot_hi_c","ttp_hi_c",
                                        "native_status","power_hi_w","slack_s","independent")})
                    contrasts.append(contrast)
                    print("algorithm",name,flow,repeat+1,arm,contrast["safe"],round(contrast["elapsed_s"],3),flush=True)
            for recipe,(mapping,stop,contexts) in pending.items():
                thermal,_,p=clock_work(plant,mapping,stop,True)
                ordinary,_,q=clock_work(plant,mapping,stop,False)
                changed=sum(int(np.sum(a!=b)) for a,b in zip(p,q)) if p is not None and q is not None else None
                common=may_be_safe(thermal) and may_be_safe(ordinary)
                payload=dict(recipe=recipe,guided_J=thermal.get("energy_j"),ordinary_J=ordinary.get("energy_j"),
                             guided_status=thermal["status"],ordinary_status=ordinary["status"],
                             changed_tasks=changed,common_safe=common,
                             savings_pct=100*(ordinary["energy_j"]-thermal["energy_j"])/ordinary["energy_j"] if common else None)
                pairs.extend(c|payload for c in contexts)
        tag="_pilot" if one else "_"+models[0] if len(models)==1 else ""
        for f,data in dict(algorithm=contrasts,algorithm_pairs=summary_rows(contrasts),
                           fixed_mapping_pairs=pairs,layers=layers_all,algorithm_menu=menus).items():
            if data:
                save(OUT/f"{f}{tag}.csv.gz",data)
        write(OUT/f"algorithm_sources{tag}.json",provenance)


def combine():
    selected=frozen_selection()
    for family in ("algorithm","algorithm_pairs","fixed_mapping_pairs","layers","algorithm_menu"):
        rows=[]
        for model in selected:
            p=OUT/f"{family}_{model}.csv.gz"
            if p.exists():
                rows.extend(csv_rows(p))
        if family=="algorithm":
            expected=len(selected)*len(REG["selection"]["scenarios"])*REG["selection"]["repeats"]*len(ARMS)
            assert len(rows)==expected,(len(rows),expected)
        if family=="algorithm_menu":
            rows=list({tuple(r.values()):r for r in rows}.values())
        save(OUT/f"{family}.csv.gz",rows)
    write(OUT/"algorithm_sources.json",read(OUT/f"algorithm_sources_{selected[0]}.json"))


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--model",action="append")
    parser.add_argument("--pilot",action="store_true")
    parser.add_argument("--combine",action="store_true")
    parser.add_argument("--cpu",type=int)
    args=parser.parse_args()
    if args.cpu is not None:
        import psutil
        psutil.Process().cpu_affinity([args.cpu])
    if args.combine:
        combine()
    else:
        run(args.model,args.pilot)
