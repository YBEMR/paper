"""Generate a concrete NVIDIA estimator acquisition plan and retain empty fields."""
from itertools import product
from common import R,dump_csv,dump_json
from models import Electric

GPU=Electric("MAXN",R["pairs"][0]).clocks[0]
DLA=Electric("MAXN",R["pairs"][0]).clocks[1]
UTIL=(0,25,50,75,100)

def design():
    cases={}
    def add(mode,group,clocks,util,enable=(1,1,1),cores=None):
        key=(mode,cores,*clocks,*util,*enable)
        cases.setdefault(key,dict(mode=mode,group=group,cpu_cores=cores,
            cpu_MHz=clocks[0],gpu_MHz=clocks[1],dla_MHz=clocks[2],
            cpu_pct=util[0],gpu_pct=util[1],dla_pct=util[2],
            cpu_enabled=enable[0],gpu_enabled=enable[1],dla_enabled=enable[2]))
    base=(1113.6,GPU[-1],DLA[-1])
    for g,d in product((0,1),repeat=2):
        add("MAXN","all_idle_off_on",base,(0,0,0),(1,g,d),6)
    for n in (2,6):
        for u in UTIL:
            add("MAXN","cpu_only",base,(u,0,0),cores=n)
    for f,u in product(GPU,UTIL):
        add("MAXN","gpu_only",(base[0],f,base[2]),(0,u,0),cores=6)
    for f,u in product(DLA,UTIL):
        add("MAXN","dla_only",(base[0],base[1],f),(0,0,u),cores=6)
    for top in (base,(base[0],GPU[0],DLA[0])):
        axis=str(top[1])+"/"+str(top[2])
        for c,g,d in product((0,50,100),repeat=3):
            add("MAXN","concurrent_"+axis,top,(c,g,d),cores=6)
    for mode in ("15W","20W"):
        el=Electric(mode,R["pairs"][0])
        clocks=(1113.6,el.clocks[0][-1],el.clocks[1][-1])
        for row in product((0,50,100),repeat=3):
            add(mode,"mode_check",clocks,row,cores=el.spec["cores"])
    fields=dict(readback_board="",readback_mode="",readback_cpu_MHz="",readback_gpu_MHz="",
                readback_dla_MHz="",readback_falcon_MHz="",readback_emc_MHz="",emc_pct="",
                readback_model_version="",peripherals="",ambient_or_soc_entry_C="",thermal_setting="",
                som_total_W="",output_field_label="",output_unit="",evidence_file="",status="pending",
                notes="")
    return [dict(id=f"JPE-{i:03d}")|r|fields for i,r in enumerate(cases.values(),1)]

def main():
    plan=design()
    dump_csv("estimator_capture_template.csv",plan)
    card=[]
    for mode,pair in product(R["modes"],R["pairs"]):
        if pair[1]=="MobileNetV2":
            continue
        for profile in ("nominal","high_idle"):
            e=Electric(mode,pair,profile)
            for k,task in enumerate(pair):
                for d,dev in enumerate(("gpu","dla")):
                    for opp in e.clocks[d]:
                        t,w=e.shape(task,dev,opp)
                        f=list(s[-1] for s in e.clocks)
                        f[d]=opp
                        idle=e.base(tuple(f))
                        card.append(dict(mode=mode,profile=profile,pair=pair[1],task=task,device=dev,MHz=opp,
                            background_W=idle[3],enabled_idle_W=idle[d+1],active_delta_W=w,
                            exec_ms=t*1000,activity_mJ=t*w*1000,source="frozen model, no new estimator values"))
    dump_csv("electrical_profile_comparison.csv",card)
    dump_json("estimator_status.json",dict(available=False,source="NVIDIA Jetson Power Estimator",
                    board="Jetson Orin NX 8GB ordinary",collection_cases=len(plan),
                    verified_by_public_document=["average SOM estimate","nvpmodel configuration"],
                    ui_readback="browser page timed out",collected_numeric_rows=0,
                    fallback="two inherited conditional electric profiles; no fitting from blank fields"))
    print("Estimator capture plan",len(plan),"fallback rows",len(card),flush=True)
if __name__=="__main__":
    main()
