"""Conditional decomposition of categorical module-power readings."""
from dataclasses import dataclass
from functools import lru_cache
import numpy as np

from archive import INPUT,R,rows
from models import Electric as FrozenElectric

DEVICES=("gpu","dla")
READS=rows(INPUT/"user_readings.csv")
OBSERVED={r["reading_id"]:float(r["som_W"]) for r in READS}
CLOCKS=tuple(tuple(R["clock_domain"][f"{dev}_MHz"]) for dev in DEVICES)
LEVELS=("LOW","MEDIUM","HIGH")
WINDOW_TAIL=.3
SWITCH_W=(.5,.3)

@dataclass(frozen=True)
class Curve:
    idle: float
    activity: float
    u: dict
    def at(self,util):
        return self.idle+self.activity*util

class Conditions:
    def __init__(self,name):
        self.name=name
        cfg=R["profiles"][name]
        self.latent=OBSERVED.copy()
        sign=np.sign(cfg["parallel_shift_W"])
        e=.0499*sign
        # The same true CPU-LOW reading is used in all subtractions.
        # Adjust underlying (unrounded) inputs together at each rounding corner.
        for tag in ("C01","P01","P02"):
            self.latent[tag]+=e
        for tag in ("G07","G09","D03","D04"):
            self.latent[tag]-=e
        cpu_low,cpu_mid,cpu_high=(self.latent[f"C{i:02d}"] for i in (1,2,3))
        self.baseline=cpu_low
        self.cpu_util={"LOW":cfg["cpu_u_low"],"HIGH":cfg["cpu_u_high"]}
        self.cpu_gain=(cpu_high-cpu_low)/(6*(self.cpu_util["HIGH"]-self.cpu_util["LOW"]))
        self.cpu_util["MEDIUM"]=self.cpu_util["LOW"]+(cpu_mid-cpu_low)/(6*self.cpu_gain)
        self.cpu_low_W=6*self.cpu_gain*self.cpu_util["LOW"]
        self.background=cpu_low-self.cpu_low_W
        self.core_busy=self.cpu_gain*(1-self.cpu_util["LOW"])
        self.curves={}
        for device,clocks in zip(DEVICES,CLOCKS):
            for f in clocks:
                k=f"{device}_MHz"
                data={r[f"{device}_load"]:self.latent[r["reading_id"]]-cpu_low
                      for r in READS if r["reading_id"].startswith(device[0].upper())
                      and float(r[k])==f}
                idle=cfg["idle_fraction"]*min(data.values())
                activity=(data["HIGH"]-idle)/cfg["u_high"]
                self.curves[device,f]=Curve(idle,activity,{tag:(w-idle)/activity for tag,w in data.items()})
        top=(CLOCKS[0][-1],CLOCKS[1][-1])
        self.top=top
        self.parallel=tuple(self.latent[id_]-self.baseline-
            sum(self.curves[d,f].at(self.curves[d,f].u[l])
                for d,f,l in zip(DEVICES,top,labels))
            for id_,labels in (("P01",("LOW","MEDIUM")),("P02",("HIGH","HIGH"))))

    def interaction(self,g,d,ug,ud):
        if (g,d)!=self.top:
            return 0.
        a=self.curves["gpu",g].u
        b=self.curves["dla",d].u
        x=np.clip((ug-a["LOW"])/(a["HIGH"]-a["LOW"]),0.,1.)
        y=np.clip((ud-b["MEDIUM"])/(b["HIGH"]-b["MEDIUM"]),0.,1.)
        present=np.minimum(np.clip(ug/a["LOW"],0.,1.),np.clip(ud/b["MEDIUM"],0.,1.))
        return present*(self.parallel[0]+(self.parallel[1]-self.parallel[0])*x*y)

    def predict_reading(self,r):
        cpu=self.background+6*self.cpu_gain*self.cpu_util[r["cpu_load"]]
        f=[float(r[f"{d}_MHz"]) for d in DEVICES]
        u=[self.curves[d,x].u[r[f"{d}_load"]] if x else 0. for d,x in zip(DEVICES,f)]
        enabled=sum(self.curves[d,x].at(y) for d,x,y in zip(DEVICES,f,u) if x)
        return cpu+enabled+self.interaction(*f,*u)

class AlignedElectric(FrozenElectric):
    def __init__(self,pair,profile="old_aligned",cpu_exp=1.):
        super().__init__("MAXN",pair)
        self.clocks=CLOCKS
        self.profile=profile
        self.model=Conditions(profile) if profile!="old_aligned" else None
        self.cpu_scale=(R["cpu_reference_old_MHz"]/R["measurement"]["cpu_cap_MHz"])**cpu_exp
        self.use_observed_high_as_busy=profile=="jpe_high_activity_anchor"

    def active_scale(self,device,clock):
        if self.use_observed_high_as_busy:
            return self.model.curves[device,clock].u["HIGH"]
        return 1.

    @lru_cache(maxsize=None)
    def shape(self,task,dev,clock):
        duration,activity=super().shape(task,dev,clock)
        if self.model:
            activity=self.model.curves[dev,clock].activity*self.active_scale(dev,clock)
        return duration,activity

    @lru_cache(maxsize=None)
    def base(self,freq):
        if not self.model:
            return super().base(freq)
        m=self.model
        g,d=freq
        return np.array([m.cpu_low_W,m.curves["gpu",g].idle,m.curves["dla",d].idle,m.background])

    @lru_cache(maxsize=None)
    def stages(self,k,target,freq):
        before,main,after=super().stages(k,target,freq)
        handoff=R["cpu_timing"]["handoff_cpu_ms"][target]/1000
        active=self.model.core_busy if self.model else before[2]
        scaled=lambda t:(t-handoff)*self.cpu_scale+handoff
        return ((0,scaled(before[1]),active),main,(3,scaled(after[1]),active))

def activity_parameters():
    rows=[]
    for name in R["profiles"]:
        if name=="old_aligned":
            continue
        model=Conditions(name)
        for d,f in model.curves:
            c=model.curves[d,f]
            rows.append(dict(profile=name,device=d,f_MHz=f,enable_at_latent_idle_W=c.idle,
                 full_delta_W=c.activity,u_low=c.u.get("LOW"),u_medium=c.u.get("MEDIUM"),
                 u_high=c.u["HIGH"],cpu_base_W=model.cpu_low_W,background_W=model.background,
                 cpu_per_active_lane_increment_W=model.core_busy,delta_first_W=model.parallel[0],delta_second_W=model.parallel[1]))
    return rows
