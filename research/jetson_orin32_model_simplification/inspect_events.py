"""Check the selected nominal schedules at every event without using sampled peaks."""

import json

import numpy as np

from model import Action, EPS, OUT, REG, VariableReplay, configure, csv_rows, save, scheduler_methods
from dp import refine
from engine import SERVICE


def decode(text):
    a,b=text.split(":")
    return Action(*map(float,a.split("/")),*map(int,b.split("/")))


def actual_stages(p,s):
    error=0.
    clocks=[]
    for r in (1,2):
        intervals=[(b,f) for a,b,l,f in s.switches if l==r]
        at=np.array([b for b,f in intervals])
        new=np.array([s.initial[r-1],*(f for b,f in intervals)])
        assert np.isin(new,(p.gpus,p.dlas)[r-1]).all()
        clocks.append((at,new))
        for a,b,l,f in s.switches:
            if l==r:
                assert abs(b-a-SERVICE["switch_ms"]*.001)<1e-10
    for j in (0,1,3):
        for k,m in np.ndindex(2,2):
            rows=(s.stream.kind==k)&(s.mapped==m)
            if not np.any(rows):
                continue
            t=s.start[rows,j]
            if j==1:
                actual=[new[np.searchsorted(at,t+EPS,side="right")] for at,new in clocks]
                idx=[np.searchsorted((p.gpus,p.dlas)[q],actual[q]) for q in (0,1)]
            else:
                idx=[0,0]
            modeled=p.dt[idx[0],idx[1],k,m,j]
            measured=s.end[rows,j]-t
            assert np.allclose(measured,modeled,rtol=0,atol=1e-10)
            assert np.allclose(s.watts[rows,j],p.w[idx[0],idx[1],k,m,j],rtol=0,atol=1e-10)
            error=max(error,float(np.max(np.abs(measured-modeled))))
    return error


def energy_balance(p,L,result,trace):
    y=p.thermal.to_modes(trace[:-1])
    g=p.net.g
    eigen=p.thermal.rate
    vector=p.thermal.vector
    root=p.thermal.root
    dt=(L[1]-L[0])[:,None]
    dy=y*eigen+(L[2]/root)@vector
    integral_modes=dt*y+((np.expm1(dt*eigen)-dt*eigen)/(eigen**2))*dy
    integral_rise=(integral_modes@vector.T/root).sum(axis=0)
    loss_j=float(np.sum(g@integral_rise))
    storage_j=float(p.net.c@(trace[-1]-trace[0]))
    residual_j=result["energy_j"]-storage_j-loss_j
    assert abs(residual_j)<1e-7
    return dict(thermal_storage_j=storage_j,cooling_rejected_j=loss_j,energy_balance_residual_j=residual_j)


def run():
    variants={v["label"]:v for v in configure() if v["stage"]=="nominal"}
    data=[r for r in csv_rows(OUT/"finite_results.csv") if r["variant"] in variants and r["recipe"]]
    hist=json.loads((OUT/"history_state.json").read_text(encoding="utf8"))
    for h in hist.values():
        h["action"]=Action(**h["action"])
    audits=[]
    seams=[]
    for r in data:
        v=variants[r["variant"]]
        scheduler_methods(v,refine)
        p=VariableReplay(v,tuple(tuple(x) for x in REG["flows"][r["flow"]]),
                         hist[r["variant"]] if r["entry"]=="warm" else None)
        choice=[decode(a) for a in r["recipe"].split("|")]
        s,result,trace,L,_=p.incumbent(choice,True)
        release=s.stream.release
        deadline=s.stream.deadline
        end=s.end[:,3]
        active=release>=p.offset-EPS
        assert sum(active)==int(r["expected_release_count"])
        assert np.allclose(deadline[active]-release[active],.3,rtol=0,atol=1e-12)
        assert all(np.sum(s.lane==l)>0 for l in (0,3))
        assert not np.any(s.lane[:,2]>=0)
        assert abs(result["energy_j"]-float(r["energy_j"]))<1e-7
        assert result["status"]==r["status"]
        meta={k:r[k] for k in ("variant","entry","flow","method")}
        for j in range(len(choice)+1):
            bound=p.offset+j
            carry=(release<bound-EPS)&(end>bound+EPS)
            seams.append(meta|dict(boundary_s=j,carried=int(sum(carry)),
                waiting=int(np.sum(carry&~np.any((s.start<bound-EPS)&(s.end>bound+EPS),axis=1))),
                earliest_deadline_margin_s=float(np.min(deadline[carry]-bound)) if np.any(carry) else "",
                quota_a_dla=choice[j].a if j<len(choice) else "",
                quota_b_dla=choice[j].b if j<len(choice) else ""))
        audits.append(meta|dict(events=len(L[0]),verified_requests=int(sum(active)),
            maximum_stage_duration_residual_s=actual_stages(p,s),minimum_deadline_s=float(min((deadline-end)[active])),
            hotspot_margin_c=97-result["hot_hi"],ttp_margin_c=80-result["ttp_hi"],
            power_margin_w=40-result["power_w"],**energy_balance(p,L,result,trace)))
    save(OUT,"event_audits",audits)
    save(OUT,"crossing_boundaries",seams)


if __name__=="__main__":
    run()
