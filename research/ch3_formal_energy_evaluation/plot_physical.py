"""Trace and ledger views for the preselected certified schedules; no optimizer is run."""
import csv
import importlib.util
import json
import subprocess
import sys
import tarfile
import zlib
from fractions import Fraction

import matplotlib.pyplot as plt
import numpy as np
from matplotlib.lines import Line2D
from matplotlib.patches import Patch
from matplotlib.ticker import MaxNLocator

from formal_data import ARMS, CASES, HERE, OUT, PARTS, REG, digest, read, read_json

WIDTH = 155/25.4
NODES = ("CPU1", "CPU2", "GPU", "NPU")
NODE_COLORS = ("#264f68","#598b80","#996445","#68557e")
NODE_LINES = ("-","--","-.",":")
PART_COLORS = ("#b2c5cd","#688c86","#bd976e","#9687a6","#dbdcd2")
PART_HATCHES = ("","//","xx","..","--")
PART_LABELS = (("频档驻留基值","OPP residency"),("计算活动增量","Compute increment"),
               ("状态与频档切换","Switching"),("温度相关","Temperature-dependent"),("外部固定","External fixed"))


def import_path(name,path):
    spec=importlib.util.spec_from_file_location(name,path)
    module=importlib.util.module_from_spec(spec)
    sys.modules[name]=module
    spec.loader.exec_module(module)
    return module


class PhysicalEvidence:
    def __init__(self,tmp,typical):
        self.typical=typical
        self.objs={o["id"]:o for o in CASES}
        self.reps={(r["case"],r["arm"]):r for r in read("representatives")}
        self.finals={(r["case"],r["arm"],int(r["rep"])):r for r in read("steps")}
        self.decoded={}
        self.schedule={}
        self.tmp=tmp
        self.restore=import_path("efficiency_restore",HERE.parent/"ch4_unified_efficiency/restore.py").restore
        # Use the frozen construction of the electrical event table as an independent
        # link between the archived plan and its continuous certificate's first 14 columns.
        self.model=load_model(tmp/"p1")
        self.ghz={}
        for kind in ("cpu_npu_profiles","gpu_profiles"):
            with (tmp/"p1/config"/(kind+".csv")).open(newline="",encoding="utf8") as f:
                for row in csv.DictReader(f):
                    dom=row.get("domain","gpu")
                    hz=Fraction(row["MHz"])/1000 if dom=="gpu" else Fraction(row["GHz"])
                    self.ghz[dom,int(row["k"])]=float(hz)
        for c in typical:
            for a in ARMS:
                r=self.reps[c,a]
                if r["plan"]:
                    self.decoded[c,a]=self.decode(c,a,r)
                    if a in ("Proposed","C2"): self.schedule[c,a]=self.ledger(c,self.decoded[c,a])

    def decode(self,c,a,r):
        key=r["plan"]; folder=self.tmp/c/key
        if not folder.exists():
            self.restore(OUT/"physical"/c,key,folder)
        step=self.finals[c,a,int(r["rep"])]
        assert step["plan"]==key
        sha=step["certificate_sha256"]
        # Two independent runs that delivered the same plan may record different
        # certification CPU durations. Retain the chosen run's exact certificate.
        phys=OUT/"physical"/c
        index=read_json(phys/"index.json")
        archive,member=index["certificates"][sha]
        with tarfile.open(phys/archive) as tar:
            cert_raw=zlib.decompress(tar.extractfile(member).read())
        assert digest(cert_raw)==sha
        plan=read_json(folder/"plan.json");cert=json.loads(cert_raw)
        with np.load(folder/"trace.npz",allow_pickle=False) as z:
            trace=z["events"]
        met=cert["metrics"]
        assert plan["case"]==self.objs[c]["case"] and cert["plan_sha256"]==key
        assert met["status"]=="SAFE" and met["E_J"]==float(r["J"])
        assert all(abs(met[k]-float(r[k]))<1e-10 for k in PARTS)
        assert abs(sum(met[k] for k in PARTS)-met["E_J"])<1e-8
        assert trace[-1,1]==self.objs[c]["horizon_ticks"] and np.array_equal(trace[:-1,18:22],trace[1:,14:18])
        assert np.max(met["peak_hi"])<=80 and np.all(trace[:,18:22] <= np.array(met["peak_hi"])+1e-8)
        return plan,cert,trace

    def ledger(self,c,data):
        plan,cert,trace=data
        o=self.objs[c]
        self.model.CFG["instances"][plan["case"]]=[list(o["word"]),1,o["ambient"],1]
        p=self.model.Problem(plan["case"])
        with (REG/"inputs"/o["input"]).open("r",newline="",encoding="utf8") as file:
            req=list(csv.DictReader(file))
        assert len(req)==len(p.req) and all(x["kind"]==y["kind"] and x["stream"]==y["stream"] and
            int(x["release_tick"])==y["release_tick"] and int(x["deadline_tick"])==y["deadline_tick"]
            for x,y in zip(req,p.req))
        rows=plan["rows"]; low={tuple(entry) for entry in plan["low"]}
        units,switches,_=self.model.transitions(p,rows,low)
        event_table,sw,_=self.model.event_arrays(p,rows,low)
        assert switches==sw==[tuple(v) for v in cert["switches"]]
        assert np.array_equal(event_table,trace[:,:14])
        assert sum(map(len,units))==len(p.req)*3
        return units,switches

    def sources(self,c,arms):
        sources=["tables/representatives.csv","tables/steps.csv","physical/"+c+"/index.json"]
        for a in arms:
            row=self.reps[c,a]
            if row["plan"]:
                step=self.finals[c,a,int(row["rep"])]
                sources.extend(["plan:"+row["plan"],"certificate:"+step["certificate_sha256"]])
        return sources


def load_model(folder):
    ref=read_json(HERE/"config/source_audit.json")["refs"]["efficiency"]
    name="research/m1_transient_thermal_quota_20261126/frozen/p1/"
    for file in ("model.py","profiles.py","config/p1_frozen.json","config/gpu_profiles.csv","config/cpu_npu_profiles.csv"):
        dest=folder/file;dest.parent.mkdir(parents=True,exist_ok=True)
        content=subprocess.check_output(["git","-C",str(HERE),"show",ref+":"+name+file])
        dest.write_bytes(content)
    # Only this named module is a dependency of the frozen integer-tick ledger.
    import_path("profiles",folder/"profiles.py")
    return import_path("figure_frozen_model",folder/"model.py")


def draw_temperatures(f,e):
    handles=[Line2D([],[],lw=1.2,color=c,ls=ls,label=n) for n,c,ls in zip(NODES,NODE_COLORS,NODE_LINES)]
    handles.append(Line2D([],[],ls=(0,(5,2)),lw=.85,color="#272727",label=f.t("温度上限","Thermal limit")))
    for c in e.typical:
        fig,axes=plt.subplots(4,2,figsize=(WIDTH,6.45),layout="constrained",sharex=True,sharey=True)
        lower=80.
        for a,ax in zip(ARMS,axes.flat):
            r=e.reps[c,a];ax.set_title(a+f"   {r['safe']}/3",loc="left")
            ax.axhline(80,color="#272727",ls=(0,(5,2)),lw=.8)
            data=e.decoded.get((c,a))
            if data is None:
                ax.text(.5,.46,f.t("未获得安全排程","No safe schedule"),ha="center",va="center",
                        transform=ax.transAxes,fontsize=8.5)
                continue
            trace=data[2]
            t=np.r_[trace[:,0],trace[-1,1]]/10000
            temp=np.vstack((trace[:,14:18],trace[-1,18:22]))
            lower=min(lower,temp.min())
            for j,(color,ls) in enumerate(zip(NODE_COLORS,NODE_LINES)):
                ax.plot(t,temp[:,j],lw=.85,color=color,ls=ls)
            ax.yaxis.set_major_locator(MaxNLocator(5))
        axes.flat[-1].set_visible(False)
        axes.flat[5].tick_params(axis="x",labelbottom=True)
        axes.flat[0].set(xlim=(0,e.objs[c]["horizon_ticks"]/10000),ylim=(min(lower-2,76),82))
        fig.supylabel(f.t("节点温度（°C）","Node temperature (°C)"))
        for ax in (axes.flat[6],axes.flat[5]):
            ax.set_xlabel(f.t("排程执行时间（s）","Schedule time (s)"))
        f.legend(fig,handles,5)
        f.save(fig,"07_node_temperatures_"+c,e.sources(c,ARMS))


def draw_components(f,e):
    fig,axes=plt.subplots(3,1,figsize=(WIDTH,6.0),layout="constrained",sharex=True,sharey=True)
    for ax,c in zip(axes,e.typical):
        ax.set_title(c,loc="left")
        for i,a in enumerate(ARMS):
            data=e.decoded.get((c,a))
            if data is None:
                ax.plot(i,.025,marker="x",color="#333",ms=4,transform=ax.get_xaxis_transform())
                continue
            base=0
            for key,color,hatch in zip(PARTS,PART_COLORS,PART_HATCHES):
                value=data[1]["metrics"][key]
                assert value>=-1e-10
                ax.bar(i,value,.70,bottom=base,color=color,hatch=hatch,edgecolor="#333",linewidth=.45)
                base+=value
        ax.set_ylim(bottom=0);ax.axvline(4.5,color=".55",ls=":",lw=.65)
        ax.yaxis.set_major_locator(MaxNLocator(4))
    axes[-1].set_xticks(range(len(ARMS)),ARMS)
    fig.supylabel(f.t("能耗分项（J）","Energy components (J)"))
    handles=[Patch(facecolor=color,hatch=hatch,edgecolor="#444",label=f.t(*label)) for color,hatch,label
             in zip(PART_COLORS,PART_HATCHES,PART_LABELS)]
    handles.append(Line2D([],[],ls="None",marker="x",color="#333",label=f.t("未获得安全排程","No safe schedule")))
    f.legend(fig,handles,3)
    f.save(fig,"08_physical_energy_components",sum((e.sources(c,ARMS) for c in e.typical),[]))


def draw_schedule(f,e):
    for c in e.typical:
        obj=e.objs[c];word=obj["word"]
        boundary=next(j for j in range(1,len(word)) if word[j]!=word[j-1])
        for a in ("Proposed","C2"):
            # C2 is the prespecified baseline wherever it has a selected safe schedule.
            if a=="C2" and (c,a) not in e.schedule:continue
            if (c,a) not in e.schedule:
                fig,ax=plt.subplots(figsize=(WIDTH,1.35),layout="constrained")
                ax.axis("off");ax.text(.5,.5,f.t("未获得安全排程","No safe schedule"),
                                       ha="center",va="center",transform=ax.transAxes)
                f.save(fig,f"09_execution_frequency_{c}_{a}",e.sources(c,(a,)));continue
            for view,xlim in (("full",(0,obj["horizon_ticks"]/10000)),
                              ("detail",(boundary-.05,boundary+.05))):
                fig,axes=plt.subplots(4,1,figsize=(WIDTH,4.2),layout="constrained",sharex=True,
                                      gridspec_kw={"height_ratios":[1.85,1,1,1]})
                units,switches=e.schedule[c,a]
                ax=axes[0];colors=("#406380","#b28a62","#638978");hatches=("","//","..")
                lo,hi=xlim
                for j,segments in enumerate(units):
                    for kind,(col,hatch) in enumerate(zip(colors,hatches)):
                        bars=[(s/10000,(end-s)/10000) for s,end,k,i in segments
                              if i%3==kind and s/10000<hi and end/10000>lo]
                        if bars:
                            ax.broken_barh(bars,(j-.34,.68),facecolor=col,
                                           edgecolors="#303030" if view=="detail" else "none",
                                           linewidth=.45 if view=="detail" else 0,hatch=hatch)
                ax.set_yticks(range(4),NODES);ax.set_ylim(3.55,-.55)
                ax.set_title(c+" · "+a,loc="left",pad=16)
                for j,dom in enumerate(("cpu","gpu","npu")):
                    axis=axes[j+1];clock=[0.];freq=[e.ghz[dom,0]];spans=[]
                    for start,end,domain,old,new in switches:
                        if domain!=j:continue
                        clock.append(end/10000);freq.append(e.ghz[dom,new])
                        if start/10000<hi and end/10000>lo:
                            spans.append((max(start/10000,lo),min(end/10000,hi)))
                    clock.append(obj["horizon_ticks"]/10000);freq.append(freq[-1])
                    # The frozen model keeps the prior OPP until the transition finishes.
                    axis.step(clock,freq,where="post",lw=.85,color="#294e61")
                    if view=="detail":
                        for left,right in spans:axis.axvspan(left,right,color="#a5adb5",alpha=.55,lw=0)
                    allowed=[v for (d,k),v in e.ghz.items() if d==dom]
                    pad=(max(allowed)-min(allowed))*.12
                    axis.set_ylim(min(allowed)-pad,max(allowed)+pad)
                    axis.yaxis.set_major_locator(MaxNLocator(3))
                    axis.set_ylabel(dom.upper()+"\nGHz",rotation=0,labelpad=14,va="center")
                # Place scene boundaries on all tracks. Full view also delimits the energy tail.
                for axis in axes:
                    for s in range(1,len(word)+1):
                        if lo<s<hi:
                            axis.axvline(s,lw=.55,zorder=0,color=".55",ls=":")
                    axis.set_xlim(lo,hi)
                for j,letter in enumerate(word):
                    left,right=max(lo,j),min(hi,j+1)
                    if left<right:
                        ax.text((left+right)/2,1.04,letter,ha="center",va="bottom",fontsize=8,
                                transform=ax.get_xaxis_transform())
                axes[-1].set_xlabel(f.t("排程执行时间（s）","Schedule time (s)"))
                handles=[Patch(facecolor=co,hatch=ha,edgecolor="#444",label=f.t(*names)) for co,ha,names in
                         zip(colors,hatches,(("前处理","Preprocess"),("推理","Inference"),("后处理","Postprocess")))]
                if view=="detail": handles.append(Patch(facecolor="#a5adb5",label=f.t("切换中","Switching")))
                f.legend(fig,handles,4)
                f.save(fig,f"09_execution_frequency_{c}_{a}_{view}",e.sources(c,(a,)))
