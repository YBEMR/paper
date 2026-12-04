"""Execute the inherited native predecessor DP and independently audit its costs."""
import itertools

import numpy as np

from network import OUT, Plant, catalog
from replay_study import electrical
import dp_native
from dp_native import ClockPlan as FrozenClockPlan, TICK, enumerate_clock, fixture, native
from cross_validation import save
from thermal import verify_schedule


class ClockPlan(FrozenClockPlan):
    def certify(self, plant, schedule, independent=False, trace=False):
        if schedule is None:
            return dict(status="dp_infeasible"), None
        slack=float(verify_schedule(schedule,deadline_relevant=False))
        if slack < -1e-9 or max(schedule.end[:,3]) > self.stop + 1e-9:
            return dict(status="deadline",slack_s=slack), None
        ledger=plant.slices(self,schedule,0,self.stop)
        _,out,_,_,wave=plant.qualify(ledger,trace=trace)
        out.update(slack_s=slack,switches=len(schedule.switches))
        if independent:
            result=plant.independent(ledger)
            error=abs(out["energy_j"]-result["energy_j"])
            assert error<2e-6
            out.update(independent=result["status"],independent_energy_abs_J=error,
                       native_independent=result["native_status"])
            if out["status"]=="safe" and result["status"]!="safe":
                out["status"]="unresolved"
        return out,wave


def accounting(clock, plant, schedule, reference, thermal):
    a,b,q,k=plant.slices(clock,schedule,0,clock.stop)
    left,right=np.rint(a/TICK).astype(int),np.rint(b/TICK).astype(int)
    idle=sum(clock.p.el.idle(dev, f[0]) for dev,f in zip(("gpu","dla"),clock.f))
    raw=clock.slice(schedule,0,clock.stop)[2]
    baseline=float((b-a)@(raw[:,1]+raw[:,2]-idle))
    return baseline+(float(plant.beta[k]@(reference[right]-reference[left])) if thermal else 0.)


def run():
    dp_native.OUT=OUT
    oracle=dp_native.frozen_gate()
    nets,_=catalog()
    base,_,_=electrical()
    names=["nominal","weak","merged","restructured","local","p1_migration","small",
           "nominal_u0051","nominal_u008","nominal_u020","nominal_resnet",
           "nominal_mobile","nominal_freq","nominal_resnet_strong","local_resnet_mean008",
           "joint_R3_T0.55_resnet_mean008","joint_R9.76_T0.55_resnet_mean008"]
    trials=[]
    paths=[]
    exact=[]
    for tag in ("six","tight","medium"):
        kit=fixture(base,tag)
        clock=ClockPlan(base,kit,1.3,edge=tag!="medium")
        zeros=np.zeros(clock.h+1)
        for model in names:
            for ambient in (35,50):
                plant=Plant(base,nets[model],ambient)
                ordinary,op,os,oc=clock.solve(plant,zeros,False)
                assert ordinary is not None,(model,tag,ambient)
                initial,_=clock.certify(plant,ordinary,True)
                guide=clock.guide(plant,ordinary)
                guided,tp,ts,tc=clock.solve(plant,guide,True)
                final,_=clock.certify(plant,guided,True)
                low=clock.schedule([np.zeros(len(r[0]),dtype=np.int32) for r in clock.parts])
                low_result,_=clock.certify(plant,low)
                errors=[abs(accounting(clock,plant,ordinary,zeros,False)-os),
                        abs(accounting(clock,plant,guided,guide,True)-ts)]
                assert max(errors)<1e-7,(model,tag,errors)
                ctx=dict(fixture=tag, model=model, ambient_C=ambient,tasks=len(kit.mapped),
                         beta=plant.setting.feedback)
                row=ctx|dict(all_low_status=low_result["status"],ordinary_score_J=os,guided_score_J=ts,
                    ordinary_transitions=oc,guided_transitions=tc,
                    changed_tasks=sum(int(np.sum(a!=b)) for a,b in zip(op,tp)),
                    score_accounting_abs_J=max(errors),
                    releases_before_first_main_finish=int(sum(kit.stream.release<min(ordinary.end[:,1]))))
                for name,reading in (("ordinary",initial),("guided",final)):
                    row.update({name+"_"+k:v for k,v in reading.items()})
                trials.append(row)
                for d in (0,1):
                    args=clock.data(d,plant,guide,True)
                    path=dict(device=("GPU","DLA")[d],ordinary_route="/".join(map(str,op[d])),
                              guided_route="/".join(map(str,tp[d])))
                    if tag!="medium":
                        winner,n,vals=enumerate_clock(args)
                        val=enumerate_clock(args,tp[d])
                        ordinary_values=enumerate_clock(clock.data(d,plant,zeros,False))[2]
                        assert abs(winner-val)<1e-9
                        mask=np.flatnonzero(np.isfinite(vals))
                        diff=vals[mask]-ordinary_values[mask]
                        flips=sum((vals[i]-vals[j])*(ordinary_values[i]-ordinary_values[j])<0 and
                                  min(abs(vals[i]-vals[j]),abs(ordinary_values[i]-ordinary_values[j]))>1e-9
                                  for i,j in itertools.combinations(mask,2))
                        path.update(feasible_paths=n,enums=len(vals),shift_spread_J=float(np.ptp(diff)),
                                    inversions=flips,path_optimal_abs_J=abs(winner-val))
                        if tag=="six":
                            want,tab=oracle(args)
                            have,_,candidate_table,_=native(*args,True,True)
                            np.testing.assert_allclose(candidate_table,tab,atol=1e-10,rtol=0)
                            assert abs(want-have)<1e-9
                    paths.append(ctx|path)
                if tag=="six" and ambient==50 and model in ("nominal","nominal_freq","local_resnet_mean008"):
                    candidate_paths=[list(itertools.product(*[range(len(f))]*len(a[0])))
                                     for f,a in zip(clock.f,clock.parts)]
                    records=[]
                    for routes in itertools.product(*candidate_paths):
                        trial=clock.schedule([np.asarray(path,np.int32) for path in routes])
                        rec,_=clock.certify(plant,trial)
                        records.append(rec|dict(gpu="/".join(map(str,routes[0])),dla="/".join(map(str,routes[1]))))
                    safe=[r for r in records if r["status"]=="safe"]
                    best=min(safe,key=lambda r:r["energy_j"]) if safe else {}
                    exact.append(ctx|dict(joint_legal=len(safe),enumerated=len(records),
                         realized_best_J=best.get("energy_j"),best_gpu=best.get("gpu"),best_dla=best.get("dla"),
                         ordinary_J=initial.get("energy_j"),guided_J=final.get("energy_j")))
        print("native DP",tag,flush=True)
    save(OUT/"dp_fixtures.csv",trials)
    save(OUT/"dp_paths.csv",paths)
    save(OUT/"dp_joint_enumeration.csv",exact)


if __name__=="__main__":
    run()
