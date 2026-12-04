"""Archive input closure, rounding, CPU timing, and per-request comparisons."""
from itertools import product
import numpy as np

from archive import BASE,PRE,R,digest,rows,save,write
from electrical import (CLOCKS,DEVICES,OBSERVED,READS,AlignedElectric,Conditions,activity_parameters)
from models import TASKS,anchor
from study import capacity_for_ratio

def comparison():
    closure=[]
    per_condition=[]
    for name in R["profiles"]:
        if name=="old_aligned":
            continue
        m=Conditions(name)
        for r in READS:
            id_=r["reading_id"]
            model=m.predict_reading(r)
            assert abs(model-m.latent[id_])<1e-12
            assert abs(model-OBSERVED[id_])<.05+1e-9
            closure.append(r|dict(profile=name,latent_unrounded_W=m.latent[id_],reconstructed_W=model,
                                  residual_vs_latent_W=model-m.latent[id_],
                                  residual_vs_display_W=model-OBSERVED[id_]))
        assert 0<=m.cpu_util["LOW"]<=m.cpu_util["MEDIUM"]<=m.cpu_util["HIGH"]<1
        assert all(0<=q.idle and all(0<=u<=1+1e-9 for u in q.u.values()) for q in m.curves.values())
        per_condition.append(dict(profile=name,cpu_reference_W=m.baseline,unresolved_platform_background_W=m.background,
                                  cpu_local_at_low_W=m.cpu_low_W,cpu_one_active_lane_increment_W=m.core_busy,
                                  latent_cpu_low=m.cpu_util["LOW"],latent_cpu_medium=m.cpu_util["MEDIUM"],
                                  latent_cpu_high=m.cpu_util["HIGH"],interaction_LOW_MEDIUM_W=m.parallel[0],
                                  interaction_HIGH_HIGH_W=m.parallel[1]))
    delta=[]
    for key,condition in (("D01","DLA 153.6 MEDIUM"),("D02","DLA 153.6 HIGH"),
                          ("D03","DLA 614.4 MEDIUM"),("D04","DLA 614.4 HIGH")):
        value=OBSERVED[key]-OBSERVED["C01"]
        delta.append(dict(quantity=condition+" minus CPU LOW with accelerators off",central_W=value,
                          rounding_min_W=value-.1,rounding_max_W=value+.1))
    for h,m,f in (("D02","D01",153.6),("D04","D03",614.4)):
        diff=OBSERVED[h]-OBSERVED[m]
        delta.append(dict(quantity=f"DLA {f} HIGH minus MEDIUM",central_W=diff,
                          rounding_min_W=diff-.1,rounding_max_W=diff+.1,
                          monotone_min_W=max(0,diff-.1)))
    for p,g,d,name in (("P01","G07","D03","GPU LOW + DLA MEDIUM"),
                       ("P02","G09","D04","GPU HIGH + DLA HIGH")):
        prediction=OBSERVED[g]+OBSERVED[d]-OBSERVED["C01"]
        v=OBSERVED[p]-prediction
        delta.append(dict(quantity=name,display_W=OBSERVED[p],additive_W=prediction,central_W=v,
                          rounding_min_W=v-.2,rounding_max_W=v+.2))
    save("reading_closure.csv",closure)
    save("conditional_decomposition.csv",activity_parameters())
    save("system_and_parallel.csv",per_condition)
    save("display_precision.csv",delta)

def energy():
    task_rows,cross,cpu=[] ,[],[]
    for task,name in product(TASKS,R["profiles"]):
        e=AlignedElectric((task,task),name)
        device_rows={}
        for target,(device,clocks) in enumerate(zip(DEVICES,CLOCKS)):
            for f in clocks:
                freq=tuple(f if i==target else qs[-1] for i,qs in enumerate(CLOCKS))
                pre,run,post=e.stages(0,target,freq)
                base=e.base(freq)
                _,d,w=run
                isolated=base[0]+base[3]+base[target+1]
                anchor_t,anchor_w,anchor_mj=anchor(task,device,"nx_maxn")
                row=dict(profile=name,task=task,device=device,f_MHz=f,main_ms=1000*d,
                         local_enabled_idle_W=base[target+1],main_active_delta_W=w,
                         local_active_W=base[target+1]+w,activation_mJ=1000*d*w,
                         enabled_main_mJ=1000*d*(base[target+1]+w),
                         isolated_SOM_main_mJ=1000*d*(isolated+w),
                         isolated_SOM_end_to_end_mJ=1000*(d*(isolated+w)+(pre[1]+post[1])*(isolated+pre[2])),
                         cpu_pre_ms=1000*pre[1],cpu_post_ms=1000*post[1],
                         Archet_MAXN_reference_mJ=anchor_mj)
                device_rows[device,f]=row
                task_rows.append(row)
        for fg,fd in product(*CLOCKS):
            g=device_rows["gpu",fg]
            d=device_rows["dla",fd]
            parts={}
            for f in ("activation_mJ","enabled_main_mJ","isolated_SOM_main_mJ","isolated_SOM_end_to_end_mJ"):
                parts[f+"_DLA_minus_GPU"]=d[f]-g[f]
                parts[f+"_preferred"]="DLA" if d[f]<g[f]-1e-10 else "GPU" if g[f]<d[f]-1e-10 else "tie"
            cross.append(dict(profile=name,task=task,gpu_MHz=fg,dla_MHz=fd,**parts))
    old_capacity={(r["pair"],int(r["ratio_a"]),int(r["ratio_b"])):int(r["capacity_scale"])
                  for r in rows(PRE/"results/capacity.csv") if r["mode"]=="MAXN"}
    capacity=[]
    for task,exp in product(TASKS,(0.,.5,1.)):
        timing=AlignedElectric((task,task),"jpe_central",exp)
        for target,name in enumerate(DEVICES):
            p,_,q=timing.stages(0,target,(CLOCKS[0][-1],CLOCKS[1][-1]))
            cpu.append(dict(task=task,main_target=name,clock_MHz=R["measurement"]["cpu_cap_MHz"],
                            inverse_frequency_exponent=exp,compute_scale=timing.cpu_scale,
                            pre_ms=p[1]*1000,post_ms=q[1]*1000,lane_busy_increment_W=p[2]))
        if task=="ResNet50":
            continue
        el=AlignedElectric(("ResNet50",task),"old_aligned",exp)
        for ratio in ((2,3),(3,2),(2,5),(5,2)):
            cap=capacity_for_ratio(el,ratio)
            old=old_capacity[task,*ratio]
            capacity.append(dict(pair=task,ratio_A=ratio[0],ratio_B=ratio[1],cpu_exponent=exp,
                          original_scale=old,aligned_scale=cap,old_A=ratio[0]*old,old_B=ratio[1]*old,
                          new_A=ratio[0]*cap,new_B=ratio[1]*cap))
    save("task_energy.csv",task_rows)
    save("frequency_crossovers.csv",cross)
    save("cpu_timing.csv",cpu)
    save("capacity_sensitivity.csv",capacity)

def main():
    assert len(READS)==18
    comparison()
    energy()
    req=(BASE/"inputs/archet_anchors.csv",BASE/"inputs/frozen_models.json",BASE/"REGISTRATION.json",
         BASE/"models.py",BASE/"study.py",PRE/"results/capacity.csv",
         PRE/"results/flows.json",PRE/"results/timing.csv.gz",PRE/"results/continuous.csv.gz",
         PRE/"results/continuous_ranking.csv.gz",PRE/"results/models.json")
    write("frozen_inputs.json",{str(x.relative_to(BASE.parent)).replace("\\","/"):digest(x) for x in req})
    print("Calibrated",len(R["profiles"])-1,"conditional profiles and five task anchors",flush=True)

if __name__=="__main__":
    main()
