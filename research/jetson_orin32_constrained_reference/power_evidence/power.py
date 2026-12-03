"""PowerEstimator data, latent activity fractions, and task-energy boundaries."""

from itertools import product
from pathlib import Path
import json
import sys

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent))
from platform32 import Electrical, EPS, REG, anchor, save

EVIDENCE = json.loads((HERE/"evidence.json").read_text(encoding="utf-8"))
OUT = HERE/"results"
BACKGROUND, CPU_MID, CPU_HIGH = EVIDENCE["cpu_module"]
OBSERVATIONS = {d:{float(f):p for f,p in EVIDENCE[d+"_module"].items()} for d in ("gpu","dla")}
FAMILIES = tuple(EVIDENCE["families"])
POWER_LABELS = tuple(EVIDENCE["compare_scenarios"])
CONTROL = "frequency_only"


def apply_clock_domain(el):
    el.op = el.op | EVIDENCE["mode_mapping"][el.mode]
    return el


def equivalent_w(task, dev, is_low=False):
    row = anchor(task,dev)
    i=int(is_low)
    return 1000*row["gmac"]/(row["ms"][i]*row["efficiency"][i])


def duty_components(label, dev, f):
    data = EVIDENCE["compare_scenarios"][label]
    low,high = OBSERVATIONS[dev][float(f)]
    lo,hi = data["u_low"],data["u_high"]
    activity = (high-low)/(hi-lo)
    idle = low-BACKGROUND-lo*activity
    assert idle>0 and activity>0
    return idle,activity,lo,hi


def factors(family, dev):
    if family=="uniform":
        return (1.,1.)
    q = np.array([equivalent_w(t,dev) for t in "AB"])
    if family=="archet_excess":
        q-=BACKGROUND
    assert min(q)>0
    return tuple(q/q.mean())


class AnchoredElectrical(Electrical):
    def __init__(self, mode, family, label, timing, fallback):
        super().__init__(mode,label,timing,fallback)
        apply_clock_domain(self)
        self.power = self.power | {"background":BACKGROUND,"cpu_each":(CPU_HIGH-BACKGROUND)/2}
        self.components = {(dev,f):duty_components(label,dev,f) for dev,table in OBSERVATIONS.items()
                           for f in table}
        self.weight = {dev:factors(family,dev) for dev in OBSERVATIONS}
        self.family,self.label=family,label

    def idle(self, engine, freq):
        return self.components[engine,freq][0]

    def source_power(self, task, engine, freq):
        duty_reference=self.components[engine,freq][1]
        return duty_reference*self.weight[engine]["AB".index(task)]


def electrical(mode, family, label, timing, fallback):
    if family==CONTROL:
        return apply_clock_domain(Electrical(mode,label,timing,fallback))
    return AnchoredElectrical(mode,family,label,timing,fallback)


def single_fit():
    for family,label in product(FAMILIES,POWER_LABELS):
        el=electrical("maxn",family,label,"nominal",False)
        for stage,actual in zip(("low","mid","high"),EVIDENCE["cpu_module"]):
            load=("low","mid","high").index(stage)
            pred=BACKGROUND+el.power["cpu_each"]*load
            assert abs(pred-actual)<1e-12
            yield dict(family=family,case=label,device="cpu",level=stage,
                       observed_w=actual,predicted_w=pred,residual_w=pred-actual,cpu_increment_w=pred-BACKGROUND)
        for dev,table in OBSERVATIONS.items():
            for freq,(low,high) in table.items():
                idle,busy,lo,hi=el.components[dev,freq]
                a,b=(el.source_power(task,dev,freq) for task in "AB")
                assert abs((a+b)/2-busy)<1e-12
                for stage,actual,fraction in (("low",low,lo),("high",high,hi)):
                    pred=BACKGROUND+idle+fraction*(a+b)/2
                    assert abs(pred-actual)<1e-12
                    yield dict(family=family,case=label,device=dev,frequency_mhz=freq,level=stage,
                               estimated_utilization=fraction,observed_w=actual,predicted_w=pred,
                               residual_w=pred-actual,enable_idle_increment_w=idle,active_a_increment_w=a,
                               active_b_increment_w=b,equal_time_activity_increment_w=busy)


def holdout():
    # This function is separate from the parameter construction. Report all
    # declared device/load interpretations for the underspecified middle row.
    h = EVIDENCE["holdout_hypotheses"]
    conditions=[("middle",h["middle_gpu"],d,f,CPU_MID) for d,f in product(h["middle_dla"],h["mid_position"])]
    conditions += [("highest",918,1408,1,CPU_HIGH),("native40",816,1228.8,1,CPU_HIGH)]
    for name,g,d,t,cpu in conditions:
        predicted=cpu+sum(lo+t*(hi-lo)-BACKGROUND for lo,hi in (OBSERVATIONS["gpu"][g],OBSERVATIONS["dla"][d]))
        actual=EVIDENCE["joint_holdout"][name]["w"]
        yield dict(holdout=name,gpu_assumed_mhz=g,dla_assumed_mhz=d,position_between_low_high=t,
                   cpu_only_module_w=cpu,predicted_w=predicted,observed_w=actual,
                   residual_w=predicted-actual,absolute_relative_error_pct=100*abs(predicted-actual)/actual)


def source_compatibility():
    for dev,task in product(("gpu","dla"),"AB"):
        yield dict(device=dev,task=task,scenario="raw_archet_15w",
                   public_w=equivalent_w(task,dev,True),
                   public_energy_mj=anchor(task,dev)["gmac"]/anchor(task,dev)["efficiency"][1]*1000,
                   comparison="unpaired: 15 W clocks, TPC and EMC differ from estimator campaign")
    for family,label,dev,task in product(FAMILIES,POWER_LABELS,("gpu","dla"),"AB"):
        f=max(OBSERVATIONS[dev])
        el=electrical("maxn",family,label,"nominal",False)
        idle=BACKGROUND+el.idle(dev,f)
        act=el.source_power(task,dev,f)
        pub=equivalent_w(task,dev)
        implied=(pub-idle)/act
        yield dict(family=family,case=label,device=dev,task=task,scenario="conditional_maxn_single_engine",
                   estimator_frequency_mhz=f,archet_model_frequency_mhz=max(REG["modes"]["maxn"][dev]),
                   comparison="conditional equal module boundary and adjacent top clocks",
                   public_w=pub,public_energy_mj=anchor(task,dev)["gmac"]/anchor(task,dev)["efficiency"][0]*1000,
                   candidate_idle_module_w=idle,candidate_full_module_w=idle+act,
                   full_load_residual_w=idle+act-pub,implied_active_fraction=implied,
                   activity_fraction_feasible=int(-EPS<=implied<=1+EPS))


def energy_table():
    for mode,family,label,timing,fb in product(REG["modes"],(*FAMILIES,CONTROL),POWER_LABELS,
                                               REG["latency_cases"],(False,True)):
        el=electrical(mode,family,label,timing,fb)
        for g,d,t in product(el.op["gpu"],el.op["dla"],"AB"):
            row=dict(mode=mode,family=family,case=label,timing=timing,fallback=int(fb),
                     gpu_mhz=g,dla_mhz=d,task=t)
            for dev in ("gpu","dla"):
                mains=el.main(t,dev,g,d)
                active_mj=0
                device_mj=0
                for engine,dt,_ in mains:
                    active_dev,f=("gpu",g) if engine==1 else ("dla",d)
                    act=el.source_power(t,active_dev,f)
                    active_mj+=1000*dt*act
                    device_mj+=1000*dt*(act+el.idle(active_dev,f))
                cpu_e_mj=1000*sum(el.cpu(t,dev))*el.power["cpu_each"]
                seconds=sum(dt for _,dt,_ in mains)
                # Single mapped pipeline includes device-on overhead scoped jointly
                # over the main service, but no CPU time in this diagnostic.
                runtime_engines={"gpu" if i==1 else "dla" for i,_,_ in mains}
                active_baseline=sum(el.idle(k,g if k=="gpu" else d) for k in runtime_engines)
                total_mj=active_mj+1000*seconds*(el.power["background"]+active_baseline)
                row.update({dev+suffix:value for suffix,value in (
                    ("_main_ms",seconds*1000),("_active_mj",active_mj),("_busy_increment_mj",device_mj),
                    ("_marginal_with_cpu_mj",active_mj+cpu_e_mj),("_isolated_module_mj",total_mj))})
            for metric in ("active","busy_increment","marginal_with_cpu","isolated_module"):
                v=row["gpu_"+metric+"_mj"]-row["dla_"+metric+"_mj"]
                row[metric+"_prefer"]=("gpu" if v<-1e-9 else "dla" if v>1e-9 else "tie")
            yield row


def write_evidence(output):
    save(output,"single_fit",single_fit())
    save(output,"joint_holdout",holdout())
    save(output,"archet_compatibility",source_compatibility())
    save(output,"task_energy",energy_table(),True)
