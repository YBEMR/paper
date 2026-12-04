"""Piecewise-exact positive thermal system with one additive GPU leakage term."""

from itertools import product

import numpy as np
from numba import njit
from scipy.linalg import expm

from common import CASES, LIMITS, NODES, OUT, REG, model_data, save

NUMERIC=1e-6
GPU=1
DLA=2
UNIT=np.eye(6)
TREF=REG["anchor_c"]


def subdivide(ledger, maximum):
    starts,ends,q=ledger
    if not maximum:
        return ledger
    low,high=starts[0],ends[-1]
    grid=np.round(np.arange(np.floor(low/maximum),np.ceil(high/maximum)+1)*maximum,11)
    edges=np.unique(np.r_[starts,high,grid[(grid>low)&(grid<high)]])
    j=np.searchsorted(starts,edges[:-1],side="right")-1
    assert np.all(edges[1:]<=ends[j]+1e-10)
    return edges[:-1],edges[1:],q[j]


@njit
def advance(left,right,raw,initial,rate,vector,root,ambient,alpha,ambient_flux):
    y=initial.copy()
    lower=(y@vector.T)/root+ambient
    upper=lower.copy()
    pmin=pmax=0.
    energy=rejected=0.
    for i in range(len(left)):
        dt=right[i]-left[i]
        q=raw[i].copy()
        q[1]+=alpha*(ambient-TREF)
        grad=rate*y+(q/root)@vector
        multiplier=np.expm1(rate*dt)/rate
        finish=y+multiplier*grad
        a=(y@vector.T)/root+ambient
        b=(finish@vector.T)/root+ambient
        slope=(grad@vector.T)/root
        # Each mode's second derivative decreases in absolute value for this event.
        curvature=(np.abs(grad*rate)@np.abs(vector).T)/root
        lo=np.maximum(a,b)
        hi=lo+np.where(np.abs(slope)>curvature*dt+1e-12,0.,curvature*dt*dt/8.)
        lower=np.maximum(lo,lower)
        upper=np.maximum(hi,upper)
        qtotal=raw[i].sum()
        pmin=max(pmin,qtotal+alpha*(lo[1]-TREF))
        pmax=max(pmax,qtotal+alpha*(hi[1]-TREF))
        modes_integral=y*dt+(multiplier-dt)/rate*grad
        integrated=(modes_integral@vector.T)/root
        energy+=q.sum()*dt+alpha*integrated[1]
        rejected+=integrated@ambient_flux
        y=finish
    return y,lower,upper,pmin,pmax,energy,rejected


def status(lo,hi,pmin,pmax):
    hot="hot" if (lo>LIMITS+NUMERIC).any() else "safe" if (hi<=LIMITS-NUMERIC).all() else "unresolved"
    power="power" if pmin>40+NUMERIC else "safe" if pmax<=40-NUMERIC else "unresolved"
    combined=hot if power=="safe" else power if hot=="safe" else "hot_and_power" if (hot,power)==("hot","power") else "unresolved"
    return dict(status=combined,thermal_status=hot,power_status=power)


class Feedback:
    def __init__(self,p,alpha):
        assert alpha>=0 and p.el.alpha==0
        self.p=p
        self.alpha=alpha
        self.c=np.array(p.net.c)
        self.g=np.array(p.net.g)
        self.ambient=p.net.ambient
        self.ambient_flux=self.g.sum(1)
        self.root=np.sqrt(self.c)
        self.g_eff=self.g-alpha*np.outer(UNIT[GPU],UNIT[GPU])
        self.a=-self.g_eff/self.c[:,None]
        self.rate,vector=np.linalg.eigh(-self.g_eff/np.outer(self.root,self.root))
        self.v=np.ascontiguousarray(vector)
        self.loop_gain=float(alpha*np.linalg.solve(self.g,UNIT[GPU])[GPU])
        assert max(self.rate)<0 and self.loop_gain<1
        self.initial_clocks=(min(p.gpus),min(p.dlas))
        for freq in p.lookup:
            raw=p.el.base_w(*freq,p.bypass)
            assert np.array_equal(raw,self.watts(raw,np.full(6,TREF)))
            assert min(self.watts(raw,np.full(6,self.ambient)))>=0
        self.idle=self.equilibrium(p.el.base_w(*self.initial_clocks,p.bypass))

    def watts(self, power, absolute):
        return power+self.alpha*(absolute[GPU]-TREF)*UNIT[GPU]

    def modes(self,absolute):
        return ((absolute-self.ambient)*self.root)@self.v

    def temps(self,y):
        return (y@self.v.T)/self.root+self.ambient

    def equilibrium(self,q):
        actual=self.watts(q,np.full(6,self.ambient))
        state=np.linalg.solve(self.g_eff,actual)+self.ambient
        assert np.allclose(self.g@(state-self.ambient),self.watts(q,state),atol=1e-10)
        return self.modes(state)

    def evaluate(self,ledger,initial=None,mesh=.002):
        y=self.idle if initial is None else initial
        l,r,power=subdivide(ledger,mesh)
        out=advance(l,r,power,y,self.rate,self.v,self.root,self.ambient,self.alpha,self.ambient_flux)
        end,lo,hi,watts_lo,watts_hi,e,loss=out
        residual=abs((self.temps(end)-self.temps(y))@self.c +loss-e)
        assert residual<2e-7
        metrics=status(lo,hi,watts_lo,watts_hi)
        return end,metrics | dict(energy_j=e,peak_power_lo_w=watts_lo,peak_power_hi_w=watts_hi,
            peak_hot_lo_c=float(max(lo[:3])),peak_hot_hi_c=float(max(hi[:3])),
            peak_ttp_lo_c=float(lo[4]),peak_ttp_hi_c=float(hi[4]),energy_balance_j=float(residual),mesh_s=mesh,
            **{f"peak_{n}_c":float(t) for n,t in zip(NODES,hi)})

    def certify(self, ledger, initial=None):
        end,m=self.evaluate(ledger,initial,.002)
        if m["status"]=="unresolved":
            end,m=self.evaluate(ledger,initial,.0005)
        return end,m

    def independent(self, ledger, initial=None, mesh=.002):
        """Separate state-space exponential, integrating module joules as an augmented state."""
        t0,t1,q=subdivide(ledger,mesh)
        y=self.idle if initial is None else initial
        x=self.temps(y)-self.ambient
        lo=x+self.ambient
        hi=lo.copy()
        watts_hi=watts_lo=energy=0.
        operators={}
        mus=max(0.,float(self.a.sum(1).max()))
        for a,b,w in zip(t0,t1,q):
            dt=b-a
            effective=self.watts(w,np.full(6,self.ambient))
            k=round(dt,12),tuple(np.round(w,12))
            if k not in operators:
                mat=np.zeros((8,8))
                mat[:6,:6]=self.a
                mat[:6,7]=effective/self.c
                mat[6,1]=self.alpha
                mat[6,7]=effective.sum()
                operators[k]=expm(dt*mat)
            next_state=operators[k]@np.r_[x,0.,1.]
            grad=self.a@x+effective/self.c
            bound=np.linalg.norm(self.a@grad,np.inf)*np.exp(mus*dt)
            low=np.maximum(x,next_state[:6])+self.ambient
            high=low+np.where(np.abs(grad)>bound*dt+1e-12,0.,bound*dt*dt/8.)
            lo=np.maximum(lo,low)
            hi=np.maximum(hi,high)
            watts_lo=max(watts_lo,w.sum()+self.alpha*(low[GPU]-TREF))
            watts_hi=max(watts_hi,w.sum()+self.alpha*(high[GPU]-TREF))
            energy+=next_state[6]
            x=next_state[:6]
        return dict(energy_j=float(energy),peak_hot_hi_c=float(max(hi[:3])),peak_ttp_hi_c=float(hi[4]),
            peak_power_hi_w=float(watts_hi),final=self.modes(x+self.ambient)) | status(lo,hi,watts_lo,watts_hi)


def modes():
    stim={"total_balanced":np.array([13/48,13/48,13/48,3/16,0,0]),"gpu_one_w":UNIT[GPU],
          "dla_to_gpu":UNIT[GPU]-UNIT[DLA]}
    levels=[.01,.1,.5,1.,2.,8.,16.,np.inf]
    mixtures=[]
    response=[]
    audit=[]
    for mode,rpa in CASES:
        _,_,design=model_data("frozen","uniform",mode,rpa)
        for label in REG["thermal"]:
            for alpha in REG["alphas_w_per_k"]:
                th=Feedback(design[label],alpha)
                local=np.linalg.solve(th.g[:4,:4],np.eye(4))
                b=stim["total_balanced"]
                bound0=.42*(1/b[GPU]+1/b[DLA])
                common=-1/th.g[3,4]
                bound1=(.42-common)*(1/b[GPU]+1/b[DLA])
                assert max((local@b[:4])[:3])<=.42+1e-10
                sol=np.linalg.solve(th.g,np.eye(6))
                d=UNIT[GPU]-UNIT[DLA]
                physical_steady=float(d@sol@d)
                assert physical_steady<=bound1+1e-10
                audit.append(dict(mode=mode,rpa=rpa,thermal=label,feedback=alpha,loop_gain=th.loop_gain,
                    critical_k_w_inverse=float(1/sol[GPU,GPU]),slow_tau_s=-1/float(th.rate[-1]),
                    minimum_gpu_idle_floor_w=float(min(th.watts(design[label].el.base_w(*f,0.),np.full(6,50))[GPU]
                                                       for f in design[label].lookup)),
                    fixed_theta_balanced_k_w=float(max((local@b[:4])[:3])),
                    conditional_general_transfer_bound=bound0,conditional_shared_transfer_bound=bound1,
                    dc_no_feedback_transfer=physical_steady))
                for name,input_w in stim.items():
                    hold=(input_w/th.root)@th.v
                    contributions=((-hold/th.rate)[None,:]*th.v)/th.root[:,None]
                    gap=contributions[GPU]-contributions[DLA]
                    assert np.allclose(contributions.sum(1),np.linalg.solve(th.g_eff,input_w),atol=1e-11)
                    if name=="dla_to_gpu":
                        assert min(gap)>=-1e-12
                        if alpha==0:
                            assert gap.sum()<=bound1+1e-12
                    for i,tau in enumerate(-1/th.rate):
                        mixtures.append(dict(mode=mode,rpa=rpa,thermal=label,feedback=alpha,stimulus=name,
                            mode_index=i+1,tau_s=float(tau),gpu_delta_k=float(contributions[GPU,i]),
                            dla_delta_k=float(contributions[DLA,i]),gpu_minus_dla_delta_k=float(gap[i]),
                            ttp_delta_k=float(contributions[4,i])))
                    for t in levels:
                        weight=1. if np.isinf(t) else -np.expm1(t*th.rate)
                        out=(contributions*weight).sum(1)
                        if t<np.inf:
                            a=np.zeros((7,7))
                            a[:6,:6]=th.a
                            a[:6,6]=input_w/th.c
                            exact=expm(a*t)[:6,6]
                            assert np.max(np.abs(exact-out))<1e-10
                        response.append(dict(mode=mode,rpa=rpa,thermal=label,feedback=alpha,stimulus=name,
                            t_s="steady" if t==np.inf else t,**{n+"_delta_k":float(v) for n,v in zip(NODES,out)},
                            gpu_minus_dla_delta_k=float(out[GPU]-out[DLA]),
                            actual_delta_module_w=float(input_w.sum()+alpha*out[GPU])))
    save(OUT/"mode_contributions.csv",mixtures)
    save(OUT/"step_and_transfer.csv",response)
    save(OUT/"physical_checks.csv",audit)
    print(len(mixtures),"mode contributions",flush=True)


if __name__=="__main__":
    modes()
