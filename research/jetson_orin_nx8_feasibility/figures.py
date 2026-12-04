"""Bilingual paper figures generated from archived diagnostic tables."""
import csv
import gzip
from pathlib import Path
import sys

import numpy as np
import matplotlib as mpl
from matplotlib import pyplot as plt
from matplotlib.font_manager import FontProperties
from matplotlib.colors import LogNorm
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch

from models import OUT, TASKS

FIG=OUT/"figures"
PAL=("#355d7e","#a66a38","#4a7971","#765477","#705d50","#333333")
names={"base":("NX 基础","NX basic"),"extended":("NX 扩展","NX extended"),
       "enhanced":("NX 增强","NX enhanced"),"local_sink":("NX 局部散热","NX local cooling"),
       "agx":("AGX Orin","AGX Orin"),"p1_transfer":("原平台","Original")}
font_files=[Path("C:/Windows/Fonts/simsun.ttc"),Path("C:/Windows/Fonts/times.ttf")]
if not all(p.is_file() for p in font_files):
    raise RuntimeError("Configure the SimSun and Times New Roman font files")
FONTS=[FontProperties(fname=p) for p in font_files]
mpl.rcParams.update({"font.family":"Times New Roman","font.size":10,"figure.facecolor":"white",
                     "axes.spines.top":False,"axes.spines.right":False,"axes.linewidth":.75,
                     "axes.unicode_minus":False,"svg.fonttype":"none","svg.hashsalt":"jetson-orin-nx8",
                     "legend.frameon":False,"savefig.dpi":300})

def csv_rows(filename):
    fn=OUT/filename
    opener=gzip.open if fn.suffix==".gz" else open
    with opener(fn,"rt",newline="",encoding="utf8") as handle:
        return list(csv.DictReader(handle))

def finish(fig,stem,lang):
    for fmt in ("svg","png"):
        file=FIG/f"{stem}_{lang}.{fmt}"
        metadata={"Date":None} if fmt=="svg" else None
        fig.savefig(file,bbox_inches="tight",pad_inches=.10,metadata=metadata)
        if fmt=="svg":
            lines=file.read_text(encoding="utf8").splitlines()
            file.write_text("\n".join(line.rstrip() for line in lines)+"\n",encoding="utf8",newline="\n")
    plt.close(fig)

def plot(lang):
    zh=lang=="zh"
    ft=FONTS[0 if zh else 1]
    def label(c,e):
        return c if zh else e
    def model(key):
        return names[key][0 if zh else 1]
    def do_legend(ax,**kwargs):
        ax.legend(prop=ft,**kwargs)
    def grid(ax,axis="y"):
        ax.grid(axis=axis,color="#dfe3e6",lw=.55)
        ax.set_axisbelow(True)
    def panel(ax,title):
        ax.set_title(title,fontproperties=ft,pad=8)

    fig, axes=plt.subplots(1,2,figsize=(7,2.8),layout="constrained")
    for ax, nx in zip(axes,(False,True)):
        ax.set(xlim=(0,6),ylim=(0,4.7))
        ax.axis("off")
        top=("CPU","GPU","DLA")
        y={**{part:(j*2+1,4.0) for j,part in enumerate(top)},
           "die":(3,2.98),"ttp":(3,1.95),"sink":(3,.97),"ambient":(3,.15),"pcb":(5,1.95)}
        edges=[(k,"die") for k in top]
        edges += [("die","sink"),("die","pcb")] if nx else [("die","ttp"),("ttp","sink")]
        edges.append(("sink","ambient"))
        if nx:
            edges.extend((("CPU","GPU"),("GPU","DLA")))
            ax.add_patch(FancyArrowPatch(y["CPU"],y["DLA"],arrowstyle="-",
                         connectionstyle="arc3,rad=-.2",color="#465866",lw=.85,zorder=1))
            ax.plot([5,5,3],[1.95,.15,.15],color="#465866",lw=.85,zorder=1)
        for a,b in edges:
            xx,yy=zip(y[a],y[b])
            ax.plot(xx,yy,color="#465866",lw=.85,zorder=1)
        node_text=dict(die=label("芯片内部","Common die"),ttp=label("导热板 TTP","TTP"),
                       sink=label("共享散热器","Shared sink"),ambient=label("环境","Ambient"),pcb="PCB")
        shown=[*top,"die","sink","ambient","pcb" if nx else "ttp"]
        for k in shown:
            x,v=y[k]
            if k=="ambient":
                ax.text(x,v,node_text[k],ha="center",va="center",fontproperties=ft,
                        bbox=dict(facecolor="white",edgecolor="none",pad=2.0),zorder=3)
                continue
            wid=1.74 if k=="sink" else 1.40
            ax.add_patch(FancyBboxPatch((x-wid/2,v-.17),wid,.34,boxstyle="round,pad=.05",
                                       edgecolor="#354550",facecolor="#dce8f3" if k in top else "#edf0f2",lw=.85,zorder=2))
            ax.text(x,v,node_text.get(k,k),ha="center",va="center",fontproperties=ft,zorder=3)
        panel(ax,model("extended") if nx else model("agx"))
    finish(fig,"01_network",lang)

    a=csv_rows("anchor_comparison.csv")
    e=csv_rows("electric.csv")
    amax=[next(r for r in a if r["source"]=="nx_maxn" and r["task"]==t) for t in TASKS]
    fig,axes=plt.subplots(1,2,figsize=(7.2,3),layout="constrained")
    for ax,metric,xlabel in zip(axes,("ms","proxy_mJ"),(label("单次主推理时延（ms）","Main inference latency (ms)"),
                                                       label("单次参考能耗（mJ）","Reference energy per inference (mJ)"))):
        for j,dev in enumerate(("gpu","dla")):
            values=[float(r[dev+"_"+metric]) for r in amax]
            yy=np.arange(len(values))+(j-.5)*.31
            ax.barh(yy,values,.28,color=PAL[j],label=dev.upper())
        ax.set_yticks(range(5),TASKS if ax is axes[0] else [""]*5)
        ax.invert_yaxis()
        ax.set_xscale("log")
        ax.set_xlabel(xlabel,fontproperties=ft)
        grid(ax,"x")
    do_legend(axes[1],loc="lower right")
    finish(fig,"02_task_anchors",lang)

    fig,ax=plt.subplots(figsize=(7,3.4),layout="constrained")
    modes=("MAXN","10W","15W","20W")
    for i,task in enumerate(TASKS):
        factors=[]
        for mode in modes:
            vals=[next(float(r["isolated_module_proxy_mJ"]) for r in e if r["mode"]==mode and
                   r["task"]==task and r["device"]==dev and r["family"]=="nominal" and r["opp_role"]=="mode_max")
                  for dev in ("gpu","dla")]
            factors.append(vals[1]/vals[0])
        ax.plot(range(4),factors,marker=("o","s","^","D","x")[i],lw=1.05,ms=4,color=PAL[i],label=task)
    ax.axhline(1,color="#646464",ls="--",lw=.8)
    ax.set_xticks(range(4),["MAXN","10 W","15 W*","20 W*"])
    ax.set_ylabel(label("单次参考能耗比（DLA / GPU）","Reference energy ratio (DLA / GPU)"),fontproperties=ft)
    ax.set_xlabel(label("* 由模型外推","* Model extrapolation"),fontproperties=ft)
    grid(ax)
    do_legend(ax,ncol=3,loc="upper right")
    finish(fig,"03_mode_efficiency",lang)

    unit=csv_rows("unit_step.csv.gz")
    phys=csv_rows("physical.csv.gz")
    keys=("base","extended","enhanced","local_sink","agx","p1_transfer")
    fig,axes=plt.subplots(1,2,figsize=(7.5,3),layout="constrained")
    for i,key in enumerate(keys):
        ff=[r for r in unit if r["id"]=="MAXN:"+key and float(r["t_s"])>0]
        tt,yy=zip(*[(float(r["t_s"]),float(r["gpu_K"])) for r in ff])
        axes[0].plot(tt,yy,color=PAL[i],ls=("-","--","-.",":","--","-")[i],lw=1.05,label=model(key))
        part=next(r for r in phys if r["id"]=="MAXN:"+key and r["feedback"]=="zero")
        axes[1].scatter(float(part["half_s"]),float(part["transfer_K_W"]),c=PAL[i],marker=("o","s","^","D","P","x")[i],
                        s=32,label=model(key))
    axes[0].set_xscale("log")
    axes[0].set_xlabel(label("时间（s）","Time (s)"),fontproperties=ft)
    axes[0].set_ylabel(label("GPU 温升（°C / W）","GPU rise (K/W)"),fontproperties=ft)
    axes[1].set_xlabel(label("半响应时间（s）","Half response (s)"),fontproperties=ft)
    axes[1].set_ylabel(label("GPU 热源转移响应（K/W）","GPU source transfer (K/W)"),fontproperties=ft)
    axes[1].set_xlim(.43,1.13)
    grid(axes[0])
    grid(axes[1])
    do_legend(axes[1],loc="upper right",bbox_to_anchor=(1,.93),ncol=2)
    finish(fig,"04_transfer_time",lang)

    if (OUT/"steady_candidates_unet.csv.gz").is_file():
        s=csv_rows("steady_candidates_unet.csv.gz")
        fig,axes=plt.subplots(1,3,figsize=(8,2.8),layout="constrained",sharey=True)
        for ax,key in zip(axes,("extended","enhanced","agx")):
            rows=[r for r in s if r["thermal"]==key]
            x=np.array([float(r["power_W"]) for r in rows])
            y=np.array([float(r["hot_C"]) for r in rows])
            density=ax.hexbin(x,y,gridsize=32,mincnt=1,cmap="Blues",norm=LogNorm(vmin=1,vmax=750),
                              linewidths=0,rasterized=False)
            ax.scatter(x[x.argmin()],y[x.argmin()],marker="*",s=68,edgecolor="black",linewidth=.55,
                       color="#e7be73",zorder=4,label=label("最低能耗","Lowest energy"))
            ax.axhline(97,color="#777777",ls="--",lw=.7)
            panel(ax,model(key))
            ax.set_xlabel(label("整机能耗率（J/s）","System energy rate (J/s)"),fontproperties=ft)
            grid(ax)
        axes[0].set_ylabel(label("稳态热点（°C）","Steady hotspot (°C)"),fontproperties=ft)
        do_legend(axes[2],loc="lower right")
        legend=fig.colorbar(density,ax=axes,shrink=.82,pad=.025)
        legend.set_label(label("每格候选数","Candidates per bin"),fontproperties=ft)
        finish(fig,"05_free_clock_candidates",lang)

    if (OUT/"temperature_trace.csv.gz").is_file():
        d=csv_rows("temperature_trace.csv.gz")
        fig,axes=plt.subplots(1,2,figsize=(7.5,3),layout="constrained",sharey=True)
        for ax,dur in zip(axes,("16","120")):
            for i,key in enumerate(("extended","enhanced")):
                for reset in ("True","False"):
                    r=[r for r in d if r["duration_s"]==dur and r["thermal"]==key and r["reset"]==reset]
                    if r:
                        ax.plot([float(x["t_s"]) for x in r],[float(x["gpu_C"]) for x in r],
                                color=PAL[i],ls="--" if reset=="True" else "-",lw=1.0,
                                label=model(key)+label(" 重置"," reset") if reset=="True" else model(key))
            ax.axvline(float(dur)/2,color="#646464",ls=":",lw=.75)
            ax.set_xlabel(label("时间（s）","Time (s)"),fontproperties=ft)
            grid(ax)
        axes[0].set_ylabel(label("GPU 温度（°C）","GPU temperature (°C)"),fontproperties=ft)
        do_legend(axes[1],loc="best")
        finish(fig,"06_scene_transition",lang)

    fig,axes=plt.subplots(1,3,figsize=(8,3),layout="constrained")
    report_keys=("extended","enhanced","agx","p1_transfer")
    rr=[next(r for r in phys if r["id"]=="MAXN:"+k and r["feedback"]=="zero") for k in report_keys]
    for j,(ax,(field,u)) in enumerate(zip(axes,[("gpu_self_K_W",label("GPU 自热（K/W）","GPU self-heating (K/W)")),
            ("gpu_from_dla_K_W",label("DLA 对 GPU（K/W）","DLA to GPU (K/W)")),
            ("slowest_s",label("最慢热模态（s）","Slowest mode (s)"))])):
        vals=[float(r[field]) for r in rr]
        ax.barh(range(4),vals,color=[PAL[0],PAL[1],PAL[4],PAL[5]],height=.56)
        ax.set_yticks(range(4),[model(k) if j==0 else "" for k in report_keys],fontproperties=ft)
        ax.invert_yaxis()
        ax.set_xlabel(u,fontproperties=ft)
        grid(ax,"x")
    finish(fig,"07_platform_physics",lang)

if __name__ == "__main__":
    FIG.mkdir(exist_ok=True)
    for language in ("zh","en"):
        plot(language)
