"""Check task scaling against categorical power support and physical floors."""
from itertools import product
from electrics import electric
from io_heat import OUT,R,save
from physics_scan import backgrounds,catalog,gammas,with_source

def run():
    powers=[]
    cross=[]
    envelopes=[]
    initial=[]
    nets,_=catalog()
    for pair,variant in product((*R["pairs"],"MobileNetV2"),gammas()):
        el=electric(pair,"jpe_central","joint",variant)
        measure={}
        for task in el.tasks:
            for target,dev in enumerate(("gpu","dla")):
                for f in el.clocks[target]:
                    clock=tuple(f if i==target else choices[-1] for i,choices in enumerate(el.clocks))
                    pre,work,post=el.stages(el.tasks.index(task),target,clock)
                    dt,w=work[1:]
                    model=el.model.curves[dev,f]
                    idle=el.base(clock)
                    g=el.multiplier(task,dev,f)
                    own=idle[0]+idle[3]+idle[target+1]
                    end=(own+w)*dt+(pre[1]+post[1])*(own+pre[2])
                    lower=min(model.u.values())
                    upper=max(model.u.values())
                    support="inside" if lower-1e-10<=g<=upper+1e-10 else "below" if g<lower else "above"
                    item=dict(pair=pair,task=task,gamma=variant,device=dev,mhz=f,multiplier=g,
                         category_min=lower,category_max=upper,reading_support=support,activity_W=w,
                         activity_mJ=1000*w*dt,main_ms=1000*dt,enabled_W=idle[target+1],isolated_request_mJ=1000*end)
                    powers.append(item)
                    measure[task,dev,f]=item
        for task,(f,d) in product(el.tasks,product(*el.clocks)):
            g=measure[task,"gpu",f]
            a=measure[task,"dla",d]
            cross.append(dict(pair=pair,task=task,gamma=variant,gpu_MHz=f,dla_MHz=d,
                 DLA_GPU_active=a["activity_mJ"]/g["activity_mJ"],
                 DLA_GPU_som=a["isolated_request_mJ"]/g["isolated_request_mJ"],
                 GPU_support=g["reading_support"],DLA_support=a["reading_support"],
                 DLA_advantage_reversal_gamma_ratio=(a["multiplier"]/g["multiplier"])*
                               g["activity_mJ"]/a["activity_mJ"]))
            if variant=="equal":
                ratio=a["activity_mJ"]/g["activity_mJ"]
                envelopes.append(dict(pair=pair,task=task,gpu_MHz=f,dla_MHz=d,
                    base_DLA_GPU=ratio,measured_envelope_min=ratio*a["category_min"]/g["category_max"],
                    measured_envelope_max=ratio*a["category_max"]/g["category_min"],
                    open_independent_min=ratio/3,open_independent_max=ratio*3,
                    reversal_gamma_ratio=1/ratio))
    for name,v,ambient,permission in product(("symmetric","dla_local","open_dla","dla8_t0.55"),
                                              backgrounds(),R["ambient_C"],("joint","fixed")):
        n=with_source(nets[name][0],v)
        e=electric("UNet","jpe_central",permission)
        freq=tuple(f[0] for f in e.clocks)
        tau=n.steady(e.base(freq),ambient,0.)
        initial.append(dict(model=name,background=v,ambient_C=ambient,permission=permission,
                  module_W=float(e.base(freq).sum()),CPU_C=tau[0],GPU_C=tau[1],DLA_C=tau[2],
                  GPU_DLA_C=tau[1]-tau[2],PCB_C=tau[5]))
    save("task_activity_support.csv.gz",powers)
    save("task_activity_crossovers.csv.gz",cross)
    save("task_activity_envelopes.csv",envelopes)
    save("background_idle.csv",initial)
    print("Audited",len(powers),"task/clock rows and",len(initial),"background equilibria",flush=True)

if __name__=="__main__":
    run()
