"""Construct the registered variants and certify variable-frequency feedback."""

from dataclasses import dataclass, replace
from functools import lru_cache
from itertools import product
import json
from pathlib import Path
import subprocess
import sys

import numpy as np
from numba import njit
from scipy.linalg import expm
from scipy.optimize import brentq

HERE=Path(__file__).resolve().parent
OUT=HERE/"results"
REG=json.loads((HERE/"REGISTRATION.json").read_text(encoding="utf8"))
sys.path.insert(0,str(HERE.parent/"jetson_task_thermal_cross_validation"))
from cross_validation import (CASES, LIMITS, NODES, Action, Replay, csv_rows,
                              decode, model_data, phase_book, read, recipe_text, save, write)
from thermal import verify_schedule

EYE=np.eye(6)
MIGRATE=EYE[1]-EYE[2]
BALANCED=np.array([13/48,13/48,13/48,3/16,0,0])
RPA=REG["rpa"]
EXP_EPS=1e-6
FEEDBACK_SOURCE=HERE.parent/"jetson_orin32_temperature_feedback"/"results/edgeengine_opp_slopes.csv"
REF_T=70.


def spectral(g,c):
    root=np.sqrt(c)
    rate,v=np.linalg.eigh(-g/np.outer(root,root))
    assert rate[-1]<0.
    return rate,v,root


def modes_value(g,c,vector):
    rate,v,root=spectral(g,c)
    return -1/rate, v*((vector/root)@v/-rate)/root[:,None]


def transient(t,tau,amplitude):
    return -np.expm1(-np.asarray(t)[...,None]/tau)@amplitude.T


def reached(tau,amp,which,fraction):
    y=amp[which]
    target=y.sum()*fraction
    def f(t):
        return -np.expm1(-t/tau)@y-target
    bounds=np.r_[0,np.geomspace(1e-7,5000,500)]
    i=next(i for i,t in enumerate(bounds) if f(t)>=0)
    return brentq(f,bounds[i-1],bounds[i],xtol=1e-12)


def key(r,t,b):
    return f"R{r:g}_T{t:g}_{b}"


@dataclass(frozen=True)
class Setting:
    name: str
    r_target: float
    half_target: float
    beta: str
    source: str


def catalog():
    primary=CASES["maxn",RPA]
    g,c=(np.array(primary[k]) for k in ("thermal_conductance_w_per_k","capacity_j_per_k"))
    tau,amp=modes_value(g,c,MIGRATE)
    half=reached(tau,amp,1,.5)
    out={}
    for r in REG["transfer_K_W"]:
        name=key(r,half,"zero")
        out[name]=Setting(name,r,half,"zero","single_resistance" if r!=.96 else "nominal")
    for t in REG["half_s"]:
        name=key(.96,t,"zero")
        out[name]=Setting(name,.96,t,"zero","single_time")
    for b in REG["beta"]:
        if b!="zero":
            name=key(.96,half,b)
            out[name]=Setting(name,.96,half,b,"single_feedback")
    for r,t,b in product(*REG["factor"].values()):
        name=key(r,t,b)
        out[name]=Setting(name,r,t,b,"factorial")
    out["archived_small"]=Setting("archived_small",.96,np.nan,"zero","archived_small")
    return out,half


@lru_cache
def scales(r,target):
    primary=CASES["maxn",RPA]
    base,c=(np.array(primary[k]) for k in ("thermal_conductance_w_per_k","capacity_j_per_k"))
    for j in (1,2):
        u=EYE[j]-EYE[3]
        base+=np.outer(u,u)*(1/r-1/.96)
    if np.isnan(target):
        return base,np.array([.05,.05,.02,7.38,17.5,50.])
    def v(scale):
        out=c.copy()
        out[1:3]*=scale
        out[3]+=sum(c[1:3]-out[1:3])
        return out
    def root(scale):
        tau,amp=modes_value(base,v(scale),MIGRATE)
        return reached(tau,amp,1,.5)-target
    scale=brentq(root,.0003,(c[3]+sum(c[1:3])-.10)/sum(c[1:3]),xtol=1e-10)
    ans=v(scale)
    assert np.all(ans>0) and abs(ans.sum()-75)<1e-9 and abs(root(scale))<1e-7
    return base,ans


@lru_cache
def beta_curve(mode, name):
    f=np.array([408.,612.,816.,918.] if mode=="maxn" else [408.,612.,816.])
    constant={"zero":0,"u0051":.0051,"u008":.008,"u020":.020}
    if name in constant:
        return f,np.full(len(f),constant[name])
    rows=csv_rows(FEEDBACK_SOURCE)
    task="mobilenetv2" if name=="mobile" else "resnet"
    val=sorted((float(r["gpu_mhz"]),float(r["median"])) for r in rows if r["task"]==task)
    sf,sv=np.array(val).T
    curve=np.interp((f-f[0])/(f[-1]-f[0]),(sf-sf[0])/(sf[-1]-sf[0]),sv)
    if name=="resnet_mean008":
        curve *= .008/curve.mean()
        assert abs(curve.mean()-.008)<1e-14
    if name=="resnet_strong":
        curve *= 2
    return f,curve


@njit(cache=True)
def exact(left,right,powers,modes,initial,rates,vectors,root,ks,ambient,reject,trace):
    xyz=(initial-ambient)*root
    lo=initial.copy()
    hi=initial.copy()
    pl=pu=energy=lost=0.
    path=np.zeros((len(left)+1 if trace else 1,6))
    path[0]=initial
    for i in range(len(left)):
        dt=right[i]-left[i]
        k=modes[i]
        alpha=ks[k]
        v=vectors[k]
        lam=rates[k]
        q=powers[i].copy()
        q[1]+=alpha*(ambient-REF_T)
        y=xyz@v
        grad=y*lam+(q/root)@v
        a=np.expm1(dt*lam)/lam
        finish=y+a*grad
        prior=xyz/root+ambient
        xyz=finish@v.T
        after=xyz/root+ambient
        tops=np.maximum(prior,after)
        d=(grad@v.T)/root
        curve=(np.abs(grad*lam)@np.abs(v).T)/root
        high=tops+np.where(np.abs(d)>curve*dt+1e-12,0.,curve*dt*dt/8.)
        lo=np.maximum(lo,tops)
        hi=np.maximum(hi,high)
        pl=max(pl,powers[i].sum()+alpha*(tops[1]-REF_T))
        pu=max(pu,powers[i].sum()+alpha*(high[1]-REF_T))
        area=((y*dt+(a-dt)/lam*grad)@v.T)/root
        energy+=q.sum()*dt+alpha*area[1]
        lost+=area@reject
        if trace:
            path[i+1]=after
    return xyz/root+ambient,lo,hi,pl,pu,energy,lost,path


def join_ledger(ledger,limit):
    a,b,p,j=ledger
    if not limit:
        return ledger
    first,last=a[0],b[-1]
    grid=np.round(np.arange(np.floor(first/limit),np.ceil(last/limit)+1)*limit,11)
    edges=np.unique(np.r_[a,last,grid[(grid>first)&(grid<last)]])
    idx=np.searchsorted(a,edges[:-1],side="right")-1
    return edges[:-1],edges[1:],p[idx],j[idx]


def grade(lo,hi,pl,pu):
    if pl>40+EXP_EPS:
        return "power"
    if np.any(lo>LIMITS+EXP_EPS):
        return "hot"
    if pu<=40+EXP_EPS and np.all(hi<=LIMITS-EXP_EPS):
        return "safe"
    return "unresolved"


class Plant:
    def __init__(self,base,setting,mode,ambient):
        self.base=base
        self.setting=setting
        self.g,self.c=scales(setting.r_target,setting.half_target)
        self.f,self.beta=beta_curve(mode,setting.beta)
        assert np.array_equal(self.f,base.gpus)
        self.ambient=float(ambient)
        self.g_eff=self.g-self.beta[:,None,None]*np.outer(EYE[1],EYE[1])
        assert np.allclose(self.g,self.g.T) and np.all(self.g-np.diag(self.g.diagonal())<=1e-12)
        assert np.allclose(self.g.sum(1)[:5],0.,atol=1e-12) and self.g.sum(1)[5]>0.
        self.loss=self.g.sum(1)
        tuples=[spectral(g,self.c) for g in self.g_eff]
        self.rates=np.array([r[0] for r in tuples])
        self.vectors=np.array([r[1] for r in tuples])
        self.root=tuples[0][2]
        # Check every OPP with its own coefficient and the legal ambient lower bound.
        for (g,d) in base.lookup:
            k=self.index(g)
            q=base.el.base_w(g,d,0.)
            assert q[1]+self.beta[k]*(ambient-REF_T)>0.
        self.initial=np.full(6,self.ambient)

    def index(self,f):
        return int(np.flatnonzero(self.f==f)[0])

    def slices(self, rp,s,left,right):
        a,b,q=rp.slice(s,left,right)
        starts=[-1.]
        freq=[s.initial[0]]
        for t,u,r,f in s.switches:
            if r==1:
                starts.append(round(t,11))
                freq.append(f)
        idx=np.searchsorted(starts,a+5e-12,side="right")-1
        j=np.array([self.index(f) for f in freq],dtype=np.int64)
        return a,b,q,j[idx]

    def calc(self,L,initial=None,mesh=.002,trace=False):
        y=self.initial if initial is None else np.asarray(initial)
        a,b,q,k=join_ledger(L,mesh)
        end,lo,hi,pl,pu,energy,rejected,path=exact(a,b,q,k,y,self.rates,self.vectors,
            self.root,self.beta,self.ambient,self.loss,trace)
        diff=abs(energy-rejected-self.c@(end-y))
        assert diff<4e-6,(self.setting.name,diff)
        result=dict(status=grade(lo,hi,pl,pu),energy_j=energy,hot_lo_c=float(max(lo[:3])),hot_hi_c=float(max(hi[:3])),
            ttp_lo_c=float(lo[4]),ttp_hi_c=float(hi[4]),power_lo_w=pl,power_hi_w=pu,balance_j=float(diff),
            gpu_hi_c=float(hi[1]),dla_hi_c=float(hi[2]))
        return end,result,lo,hi,(np.r_[a[0],b],path) if trace else None

    def qualify(self,L,y=None,trace=False):
        output=self.calc(L,y,trace=trace)
        return self.calc(L,y,.0005,trace) if output[1]["status"]=="unresolved" else output

    def steady(self,power,index):
        q=np.array(power,copy=True)
        q[...,1]+=self.beta[index]*(self.ambient-REF_T)
        return np.linalg.solve(self.g_eff[index],q.T).T+self.ambient

    def independent(self,ledger,initial=None,mesh=.002):
        a,b,p,k=join_ledger(ledger,mesh)
        x=(self.initial if initial is None else initial)-self.ambient
        lo=x+self.ambient
        hi=lo.copy()
        pl=pu=energy=0.
        cache={}
        systems=-self.g_eff/self.c[None,:,None]
        for l,r,w,mode in zip(a,b,p,k):
            dt=r-l
            alpha=self.beta[mode]
            eff=w.copy()
            eff[1]+=alpha*(self.ambient-REF_T)
            A=systems[mode]
            stamp=mode,round(dt,12),tuple(np.round(w,12))
            if stamp not in cache:
                mat=np.zeros((8,8))
                mat[:6,:6]=A
                mat[:6,7]=eff/self.c
                mat[6,1]=alpha
                mat[6,7]=eff.sum()
                cache[stamp]=expm(mat*dt)
            nxt=cache[stamp]@np.r_[x,0.,1.]
            derivative=A@x+eff/self.c
            bound=float(np.linalg.norm(A@derivative,np.inf))*np.exp(max(0,A.sum(1).max())*dt)
            low=np.maximum(x,nxt[:6])+self.ambient
            high=low+np.where(np.abs(derivative)>bound*dt+1e-12,0.,bound*dt*dt/8.)
            lo=np.maximum(lo,low)
            hi=np.maximum(hi,high)
            pl=max(pl,w.sum()+alpha*(low[1]-REF_T))
            pu=max(pu,w.sum()+alpha*(high[1]-REF_T))
            energy+=nxt[6]
            x=nxt[:6]
        return dict(independent=grade(lo,hi,pl,pu),independent_energy_j=float(energy),
                    independent_hot_hi_c=float(max(hi[:3])),independent_ttp_hi_c=float(hi[4]))


def physical():
    settings,base_half=catalog()
    mode_rows=[]
    traces=[]
    index=[]
    table=[]
    for mode in REG["modes"]:
        for b in REG["beta"]:
            f,beta=beta_curve(mode,b)
            for v,k in zip(f,beta):
                table.append(dict(mode=mode,feedback=b,mhz=float(v),beta_w_k=float(k),mean_w_k=float(beta.mean())))
    save(OUT/"feedback_curves.csv",table)
    for case in settings.values():
        for mode,ambient in product(REG["modes"],REG["ambient_C"]):
            p=model_data("frozen","uniform",mode,RPA)[2]["frozen"]
            thermo=Plant(p,case,mode,ambient)
            orig=np.linalg.solve(thermo.g,EYE)
            t0,a0=modes_value(thermo.g,thermo.c,MIGRATE)
            assert abs(a0[1].sum()-case.r_target)<1e-10
            if np.isfinite(case.half_target):
                assert abs(reached(t0,a0,1,.5)-case.half_target)<1e-8
            for i,f in enumerate(thermo.f):
                g=thermo.g_eff[i]
                tau,amp=modes_value(g,thermo.c,MIGRATE)
                public,pub=modes_value(g,thermo.c,BALANCED)
                gap=np.vstack([amp,amp[1]-amp[2]])
                ref=np.linalg.solve(thermo.g,BALANCED)
                solo=np.linalg.solve(thermo.g,EYE[0])
                assert np.max(abs(thermo.g@orig-EYE))<1e-10
                row=dict(id=case.name,source=case.source,mode=mode,ambient_C=ambient,f_mhz=float(f),
                    target_r=case.r_target,target_half_s=case.half_target,actual_beta=float(thermo.beta[i]),
                    gpu_transfer=float(amp[1].sum()),gpu_dla_gap=float(gap[-1].sum()),
                    gpu_t50_s=reached(tau,amp,1,.5),gap_t50_s=reached(tau,gap,6,.5),
                    gap_t90_s=reached(tau,gap,6,.9),ttp_t90_s=reached(public,pub,4,.9),
                    dc_gpu_self=float(orig[1,1]),dc_dla_self=float(orig[2,2]),dc_gpu_to_dla=float(orig[2,1]),
                    balanced_theta=float(max(ref[:3])-ref[4]),balanced_residual=float(max(ref[:3])-ref[4]-.42),
                    cpu_concentrated_theta=float(max(solo[:3])-solo[4]),gpu_concentrated_theta=float(max(orig[:3,1])-orig[4,1]),
                    slowest_s=float(tau[-1]),loop_gain=float(thermo.beta[i]*orig[1,1]),
                    min_gpu_idle_w=float(p.el.idle("gpu",f)+thermo.beta[i]*(ambient-70)))
                index.append(row)
                for j in range(len(tau)):
                    mode_rows.append(dict(id=case.name,mode=mode,ambient_C=ambient,f_mhz=float(f),index=j+1,tau_s=float(tau[j]),
                        self_contribution=float(amp[1,j]),gap_contribution=float(gap[-1,j]),plate_total_contribution=float(pub[4,j])))
                if mode=="maxn" and ambient==50 and i==0:
                    for t in np.unique(np.r_[np.geomspace(.001,20,100),[.25,1,2]]):
                        y=transient(t,tau,gap)
                        traces.append(dict(id=case.name,time_s=float(t),gpu=float(y[1]),gap=float(y[-1]),plate=float(y[4])))
    original=json.loads(subprocess.check_output(["git","--no-lazy-fetch","show",REG["source"]["original"]+
                ":research/cross_scene_taskflow_diagnostic/config/p1_frozen.json"],cwd=HERE))
    d=np.eye(4)[2]-np.eye(4)[3]
    tt,aa=modes_value(np.array(original["G"]),np.array(original["C"]),d)
    write(OUT/"reference_scales.json",dict(orin_half_s=base_half,orin_gpu_kw=.96,original_gpu_kw=float(aa[2].sum()),
        original_gpu_half_s=reached(tt,aa,2,.5),original_time_constants_s=tt.tolist()))
    save(OUT/"physics.csv",index)
    save(OUT/"modal_amplitudes.csv.gz",mode_rows)
    save(OUT/"unit_response.csv.gz",traces)
    write(OUT/"models.json",[{k:v for k,v in case.__dict__.items() if not (isinstance(v,float) and np.isnan(v))}
                             | dict(g_w_k=scales(case.r_target,case.half_target)[0].tolist(),
                                    c_j_k=scales(case.r_target,case.half_target)[1].tolist()) for case in settings.values()])
    print(len(settings),len(index),flush=True)


if __name__=="__main__":
    physical()
