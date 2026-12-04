"""Chapter 3 search replay and common-budget fixed-mapping frequency ablations."""

from itertools import product
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter
import sys

import numpy as np

from physics import HERE, OUT, REG, Plant, grade
from screen import representative, stock
from cross_validation import LIMITS, Replay, action, decode, model_data, phase_book, recipe_text, save, write
from dp_native import ClockPlan, native
from thermal import verify_schedule

sys.path.insert(0,str(HERE.parent/"jetson_orin32_ch3_dynamic_feasibility"))
from windows import Node, POLICIES, digest, run_beam
from catalog import analytics
from binding import bind

ARMS=("full","no_heat_guidance","ordinary_dp")
POLICIES["no_heat_guidance"]=(4,"none")


def same_menu(pair,mode,flow,platform,capacity,phases,frozen,recipes):
    menus={}
    heats={}
    provenance=[]
    for a,b,_ in phases:
        rate=(a,b)
        grid=capacity.grid(a,b)
        ids=np.flatnonzero(grid.allowed)
        if not len(ids):
            return None,None,[]
        analysis=analytics(grid,ids,platform,rate,frozen)
        found={action(grid.quota[i]):i for i in ids}
        y=np.linalg.solve(platform.net.g,grid.heat[ids].T).T+50
        watts=grid.heat[ids].sum(1)
        order=[np.argsort(watts,kind="stable"),np.lexsort((watts,y[:,:3].max(1))),
               np.lexsort((watts,grid.utilization[ids].max(1))),np.lexsort((watts,y[:,1])),
               np.lexsort((watts,y[:,2]))]
        archive=list(dict.fromkeys(c for recipe in sorted(recipes[pair,mode,flow]) for c in decode(recipe)
                                   if c in found))
        direct=sorted(analysis,key=lambda c:(grid.heat[found[c]].sum(),c))
        ordered=[*archive,*[action(grid.quota[ids[x[0]]]) for x in order]]
        for i in range(REG["algorithm"]["menu_size"]):
            if i<len(direct):
                ordered.append(direct[i])
            for ranking in order:
                if i+1<len(ranking):
                    ordered.append(action(grid.quota[ids[ranking[i+1]]]))
        menus[rate]=tuple(dict.fromkeys(ordered))[:REG["algorithm"]["menu_size"]]
        heats[rate]=np.array([grid.heat[found[c]] for c in menus[rate]])
        provenance.extend(dict(pair=pair,flow=flow,a=a,b=b,action=c.text,analytic=c in analysis,archived=c in archive)
                          for c in menus[rate])
    return menus,heats,provenance


class Problem:
    def __init__(self,plant,phases,menus,heats):
        self.plant=plant
        self.replay=Replay(plant.base,phases)
        self.menu=menus
        self.heats=heats
        self.rates=tuple((a,b) for a,b,sec in phases for _ in range(sec))
        self.memo={}

    def initial(self):
        y=self.plant.initial.copy()
        m=float(max(y-LIMITS))
        return Node("root",(),y,y,y,0.,0.,0.,m,m,m,m)

    def step(self,parent,act,risk):
        seq=parent.seq+(act,)
        tag=digest(parent.id,act)
        start=len(parent.seq)
        last=len(seq)==len(self.rates)
        stop=len(seq)+(self.replay.tail if last else 0.)
        if tag in self.memo:
            z,reading,l,h,drain=self.memo[tag]
        else:
            s=self.replay.make(seq)
            due=s.stream.deadline<=stop+1e-9
            if np.any(s.end[due,3]>s.stream.deadline[due]+1e-9):
                return None,"deadline"
            L=self.plant.slices(self.replay,s,start,stop)
            z,reading,l,h,_=self.plant.calc(L,parent.mode,mesh=.002)
            drain=float(max(0.,s.end[:,3].max()-len(seq)))
            self.memo[tag]=(z,reading,l,h,drain)
        if reading["power_lo_w"]>40+1e-6:
            return None,"power"
        lo,hi=np.maximum(l,parent.lo),np.maximum(h,parent.hi)
        current=float(max(h-LIMITS))
        future=current
        if not last and risk=="future":
            target=self.rates[len(seq)]
            rows=[]
            for c,q in zip(self.menu[target],self.heats[target]):
                k=self.plant.index(c.gpu)
                v=self.plant.vectors[k]
                root=self.plant.root
                fixed=self.plant.steady(q,k)
                projected=fixed+(((z-fixed)*root@v)*np.exp(self.plant.rates[k]))@v.T/root
                rows.append(float(max(projected-LIMITS)))
            future=min(rows)
        return Node(tag,seq,z,lo,hi,parent.energy+reading["energy_j"],max(parent.power,reading["power_hi_w"]),
            drain,current,max(float(max(hi-LIMITS)),future),future,float(max(lo-LIMITS))),"valid"

    def certify(self,seq,independent=True,trace=False):
        s=self.replay.make(seq)
        slack=float(verify_schedule(s,deadline_relevant=False))
        if slack<-1e-9:
            return dict(status="deadline",slack_s=slack),None,s
        L=self.plant.slices(self.replay,s,0,self.replay.horizon+self.replay.tail)
        _,value,_,_,wave=self.plant.qualify(L,trace=trace)
        if independent and value["status"]=="safe":
            witness=self.plant.independent(L)
            assert abs(value["energy_j"]-witness["independent_energy_j"])<2e-6
            value.update(witness)
        return value|dict(slack_s=slack,switches=len(s.switches)),wave,s


def rows_for(role):
    registered=REG["algorithm"]
    mode=registered["mode"]
    ambient=registered["ambient_C"]
    cap=registered["budget_s"]
    frozen,bind_sources=bind()
    allrecipes=stock()
    group=[]
    provenance=[]
    ledgers=[]
    layers_all=[]
    pairs=[]
    for pair,flow in registered["scenarios"]:
        _,capacity,p=model_data(pair,"uniform",mode,REG["rpa"])
        platform=p["frozen"]
        phases=phase_book(pair,mode)[flow]
        choices,heats,ma=same_menu(pair,mode,flow,platform,capacity,phases,frozen,allrecipes)
        provenance.extend(ma)
        plant=Plant(platform,representative()[role],mode,ambient)
        for rep in range(registered["repeats"]):
            for shift in range(len(ARMS)):
                arm=ARMS[(rep+shift)%len(ARMS)]
                meta=dict(role=role,pair=pair,flow=flow,repeat=rep+1,arm=arm,budget_s=cap,
                          mode=mode,ambient_C=ambient)
                if choices is None:
                    group.append(meta|dict(status="empty_common_menu",safe=False))
                    continue
                problem=Problem(plant,phases,choices,heats)
                started=perf_counter()
                with TemporaryDirectory() as work:
                    seed,layers,_=run_beam(problem,"no_heat_guidance" if arm=="no_heat_guidance" else "chapter3",
                        "full_menu_per_prefix",frozen["diverse"],Path(work)/"receipt.jsonl",
                        stage="registered_bounded_adapter",limit=.75*cap,trials_on=False)
                layers_all.extend(meta|item for item in layers)
                witness=seed["disposition"]=="safe_witness"
                elapsed=seed["first_safe_s"]
                stop=problem.replay.horizon+problem.replay.tail
                best=dict(status=seed.get("status",seed["disposition"]),safe=witness,
                          evaluated=seed["evaluated"],first_safe_s=elapsed,beam_s=seed["total_s"],
                          seed_energy_j=seed.get("energy_j",""),seed_recipe=recipe_text(tuple(action(q) for q in seed["recipe"])),
                          diagnostic_recipe=recipe_text(tuple(action(q) for q in seed["diagnostic_recipe"])))
                result={k:seed[k] for k in ("energy_j","hot_hi_c","ttp_hi_c","power_hi_w","slack_s","switches") if k in seed}
                if witness:
                    seq=tuple(action(q) for q in seed["recipe"])
                    mapping=problem.replay.make(seq)
                    clock=ClockPlan(platform,mapping,stop)
                    guide=clock.guide(plant,mapping)
                    block=[]
                    for guided in (False,True):
                        if perf_counter()-started>=cap-1:
                            break
                        schedule,routes,score,states=clock.solve(plant,guide,guided)
                        verdict,_=clock.certify(plant,schedule,True)
                        duration=perf_counter()-started
                        pair_row=meta|dict(temperature_guide=guided,elapsed_s=duration,dp_states=states,guide_score=score,
                            on_time=duration<=cap,route_gpu="/".join(map(str,routes[0])) if routes else "",
                            route_dla="/".join(map(str,routes[1])) if routes else "")|verdict
                        pairs.append(pair_row)
                        block.append((schedule,pair_row))
                    if len(block)>int(arm!="ordinary_dp"):
                        elected,obj=block[int(arm!="ordinary_dp")]
                        best["refine_status"]=obj["status"]
                        if obj["on_time"] and obj["status"]=="safe" and obj["energy_j"]<result["energy_j"]:
                            best["refinement_selected"]=True
                            result={k:obj[k] for k in ("energy_j","hot_hi_c","ttp_hi_c","power_hi_w","slack_s","switches")}
                            if rep==0:
                                for i in range(len(elected.mapped)):
                                    ledgers.append(meta|dict(kind="request",index=i,dev=elected.mapped[i],
                                        release=elected.stream.release[i],deadline=elected.stream.deadline[i],
                                        main_start=elected.start[i,1],main_end=elected.end[i,1],post_end=elected.end[i,3]))
                                for t,u,r,f in elected.switches:
                                    ledgers.append(meta|dict(kind="switch",main_start=t,main_end=u,dev=r,frequency=f))
                group.append(meta|best|result|dict(total_s=perf_counter()-started))
                print(role,pair,rep+1,arm,best["safe"],result.get("energy_j"),flush=True)
    for file,data in dict(algorithm=group,mapping_menu=provenance,search_layers=layers_all,
                          algorithm_pairs=pairs,selected_events=ledgers).items():
        save(OUT/(f"{file}_{role}.csv.gz"),data)
    write(OUT/"binding_manifest.json",bind_sources)


if __name__=="__main__":
    for role in sys.argv[1:] or REG["algorithm"]["roles"]:
        rows_for(role)
