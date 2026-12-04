"""Seven paired Chinese and English research figures from the archived results."""
import json
from pathlib import Path

import matplotlib as mpl
from matplotlib.font_manager import FontProperties
from matplotlib import pyplot as plt
import numpy as np

from common import B_NAMES,OUT,read_csv

FIG=OUT/"figures"
COLORS=("#345a7a","#9e633c","#3d7869","#6e557e","#494949")
CN=FontProperties(fname=Path("C:/Windows/Fonts/simsun.ttc"))
EN=FontProperties(fname=Path("C:/Windows/Fonts/times.ttf"))
mpl.rcParams.update({"font.family":"Times New Roman","font.size":10,"axes.spines.right":False,
    "axes.spines.top":False,"axes.unicode_minus":False,"axes.linewidth":.75,"svg.fonttype":"none",
    "svg.hashsalt":"jetson-nx8-refinement","legend.frameon":False,"savefig.dpi":300})
NAMES={"symmetric":("对称扩展","Symmetric"),"gpu_local":("GPU 聚热","GPU localization"),
       "dla_local":("DLA 聚热","DLA localization"),"cpu_local":("CPU 聚热","CPU localization"),
       "cross_asym":("耦合非均匀","Unequal coupling"),"sink_asym":("散热非均匀","Unequal cooling"),
       "composite":("非对称综合","Composite"),"near_bound":("上界对照","Near bound"),
       "open_200":("开放 2.00 K/W","Open 2.00 K/W"),"open_gpu":("开放 GPU 聚热","Open GPU"),
       "open_dla":("开放 DLA 聚热","Open DLA")}

def save(fig,name,zh):
    stem=FIG/(name+("_zh" if zh else "_en"))
    fig.savefig(stem.with_suffix(".png"),bbox_inches="tight",pad_inches=.1)
    path=stem.with_suffix(".svg")
    fig.savefig(path,bbox_inches="tight",pad_inches=.1,metadata={"Date":None})
    path.write_text("\n".join(x.rstrip() for x in path.read_text(encoding="utf8").splitlines())+"\n",
                    encoding="utf8",newline="\n")
    plt.close(fig)

def grid(ax,axis="y"):
    ax.grid(axis=axis,color="#dfe4e8",lw=.6)
    ax.set_axisbelow(True)

def figures(zh):
    T=lambda c,e:c if zh else e
    F=CN if zh else EN
    model=lambda m:NAMES.get(m,(m,m))[0 if zh else 1]
    cap=read_csv(OUT/"capacity.csv")
    load=read_csv(OUT/"loads.csv")
    fig,ax=plt.subplots(figsize=(7.4,3.35),layout="constrained")
    chars=np.arange(len(B_NAMES))
    values=[next(int(r["a_upper"])+int(r["b_upper"]) for r in cap if
        (r["pair"],r["mode"],r["ratio_a"],r["ratio_b"])==(b,"MAXN","2","3")) for b in B_NAMES]
    ax.barh(chars,values,height=.5,color="#dce8f3",edgecolor=COLORS[0],lw=.8,label=T("模型容量上界","Capacity bound"))
    for j,m in enumerate((40,60,78,90)):
        x=[next(int(r["a"])+int(r["b"]) for r in load if (r["pair"],r["ratio_a"],r["ratio_b"],r["load_pct"])==
                (b,"2","3",str(m))) for b in B_NAMES]
        ax.scatter(x,chars,marker=("o","s","^","D")[j],s=25,color=COLORS[j],zorder=3,label=f"{m}%")
    ax.set_yticks(chars,B_NAMES)
    ax.invert_yaxis()
    ax.set_xlim(0,max(values)*1.08)
    ax.set_xlabel(T("总请求率（次/s），A:B = 2:3","Total arrivals (requests/s), A:B = 2:3"),fontproperties=F)
    grid(ax,"x")
    fig.legend(prop=F,ncol=5,loc="outside upper center")
    save(fig,"01_capacity_load",zh)

    electrical=read_csv(OUT/"electrical_profile_comparison.csv")
    fig,axes=plt.subplots(1,2,figsize=(7.8,3.1),layout="constrained")
    for ax,field,caption in zip(axes,("active_delta_W","activity_mJ"),
            (T("活动增量功率（W）","Activity power increment (W)"),T("活动能耗（mJ/次）","Activity energy (mJ/inference)"))):
        for i,dev in enumerate(("gpu","dla")):
            for j,name in enumerate(("ResNet50","UNet")):
                for profile,alpha,style in (("nominal",1,"-"),("high_idle",.65,"--")):
                    rows=[r for r in electrical if (r["mode"],r["pair"],r["task"],r["device"],r["profile"])
                          ==("MAXN","UNet",name,dev,profile)]
                    ax.plot([float(r["MHz"]) for r in rows],[float(r[field]) for r in rows],ls=style,
                            color=COLORS[j],marker=("o","s")[i],ms=4,lw=1.0,alpha=alpha,
                            label=f"{name} {dev.upper()}" if profile=="nominal" else None)
        ax.set_xlabel(T("频率（MHz）","Frequency (MHz)"),fontproperties=F)
        ax.set_ylabel(caption,fontproperties=F)
        grid(ax)
    axes[1].legend(prop=F,loc="best")
    save(fig,"02_electrical_profiles",zh)

    physical=read_csv(OUT/"physical.csv")
    structures=json.loads((OUT/"models.json").read_text(encoding="utf8"))
    fig,axes=plt.subplots(1,4,figsize=(8.6,2.9),layout="constrained")
    for ax,m in zip(axes,("symmetric","composite","open_gpu","open_dla")):
        d=next(x for x in structures if x["name"]==m)
        a=np.linalg.inv(np.array(d["G"]))[:3,:3]
        im=ax.imshow(a,vmin=.5,vmax=3.3,cmap="Blues")
        for i in range(3):
            for j in range(3):
                ax.text(j,i,f"{a[i,j]:.2f}",ha="center",va="center",color="white" if a[i,j]>2.15 else "#172937")
        ax.set_xticks(range(3),("CPU","GPU","DLA"))
        ax.set_yticks(range(3),("CPU","GPU","DLA") if ax is axes[0] else ("","",""))
        ax.set_title(model(m),fontproperties=F)
    legend=fig.colorbar(im,ax=axes,shrink=.66,pad=.025)
    legend.set_label(T("热响应（K/W）","Thermal response (K/W)"),fontproperties=F)
    save(fig,"03_response_matrices",zh)

    fig,ax=plt.subplots(figsize=(7.3,3.5),layout="constrained")
    xp=np.linspace(0,.165,100)
    ax.plot(xp,3*(.165-xp),color=COLORS[0],lw=1.25,label=T("最高节点约束","Hottest-node bound"))
    ax.plot(xp,9*(.165-xp),ls="--",color=COLORS[1],lw=1.25,label=T("等权平均约束","Equal-mean bound"))
    for ref in (1.55,2.):
        ax.axhline(ref,color="#777777",ls=":",lw=.8)
        ax.text(.012,ref+.035,f"{ref:.2f}",ha="left")
    ax.scatter([0],[.495],s=34,marker="o",color=COLORS[0],zorder=3)
    ax.annotate("0.495",xy=(0,.495),xytext=(.007,.59),arrowprops=dict(arrowstyle="-",lw=.7))
    ax.set_xlabel(T("公共路径热阻（K/W）","Common-path resistance (K/W)"),fontproperties=F)
    ax.set_ylabel(T("单向局部转移上界（K/W）","One-way transfer bound (K/W)"),fontproperties=F)
    grid(ax)
    ax.legend(prop=F,loc="upper right",bbox_to_anchor=(.985,.92))
    save(fig,"04_package_bound",zh)

    steady=read_csv(OUT/"steady_screen.csv.gz")
    fig,axes=plt.subplots(1,2,figsize=(7.8,3.35),layout="constrained",sharey=True)
    for ax,b in zip(axes,("UNet","ResNet34-SSD")):
        for i,m in enumerate(("symmetric","composite","open_200","open_gpu")):
            selected=[r for r in steady if (r["pair"],r["model"],r["scope"],r["ambient_C"],r["feedback"],r["limit_C"])
                      ==(b,m,"joint","50","zero","97") and "constant_" in r["flow_members"] and r["minimum_W"]]
            def sort_key(r): return float(r["minimum_W"])
            selected.sort(key=sort_key)
            ax.plot([float(r["minimum_W"]) for r in selected],[float(r["minimum_hot_C"]) for r in selected],
                    marker=("o","s","^","D")[i],color=COLORS[i],lw=1.1,ms=4,label=model(m))
        for value in (80,97,99):
            ax.axhline(value,ls=":" if value!=97 else "--",lw=.7,color="#777")
        ax.set_title(b,fontproperties=F)
        ax.set_xlabel(T("最低整机能耗率（J/s）","Minimum system energy rate (J/s)"),fontproperties=F)
        grid(ax)
    axes[0].set_ylabel(T("最低能耗方案热点（°C）","Hotspot of lowest-energy option (°C)"),fontproperties=F)
    handles,labels=axes[1].get_legend_handles_labels()
    fig.legend(handles,labels,prop=F,ncol=4,loc="outside upper center")
    save(fig,"05_load_energy_temperature",zh)

    raw=read_csv(OUT/"trace.csv.gz")
    ranked=read_csv(OUT/"continuous_ranking.csv.gz")
    fig,axes=plt.subplots(1,2,figsize=(7.8,3.35),layout="constrained")
    for ax,horizon,case,limit in zip(axes,("16","120"),("open_gpu","open_200"),("80","97")):
        closed=[r for r in ranked if (r["pair"],r["flow"],r["duration_s"],r["model"],
                                      r["ambient_C"],r["entry"],r["feedback"],r["limit_C"])
                 ==("ResNet34-SSD","load_40_78",horizon,case,"50","idle","zero",limit)]
        traces={r["actions"] for r in raw if r["model"]==case and r["duration_s"]==horizon}
        if closed:
            low=closed[0]["min_action"]
            feasible=[r for r in read_csv(OUT/"continuous.csv.gz") if r["actions"] in traces and
                     r["model"]==case and r["duration_s"]==horizon and r["entry"]=="idle" and
                     r["ambient_C"]=="50" and r["flow"]=="load_40_78" and r["feedback"]=="zero" and
                     r["pair"]=="ResNet34-SSD" and r["status_"+limit]=="safe"]
            safe=min(feasible,key=lambda r:float(r["energy_J"]))["actions"] if feasible else None
            for i,(act,caption) in enumerate(((low,T("最低能耗","Lowest energy")),
                                               (safe,T("安全替代","Safe alternative")))):
                chunk=[x for x in raw if x["actions"]==act and x["model"]==case and x["duration_s"]==horizon]
                if chunk:
                    y=[max(float(x["gpu_C"]),float(x["dla_C"])) for x in chunk]
                    ax.plot([float(x["t_s"]) for x in chunk],y,ls="-" if i==0 else "--",
                            color=COLORS[i],lw=1.15,label=caption)
        ax.axvline(float(horizon)/2,color="#777",ls=":",lw=.75)
        ax.axhline(float(limit),color="#777",ls="--",lw=.75)
        ax.set_xlabel(T("时间（s）","Time (s)"),fontproperties=F)
        ax.set_title(model(case)+f" · {horizon} s · {limit} °C",fontproperties=F)
        if ax.get_legend_handles_labels()[0]:
            ax.legend(prop=F,loc="lower right")
        grid(ax)
    axes[0].set_ylabel(T("加速器热点（°C）","Accelerator hotspot (°C)"),fontproperties=F)
    save(fig,"06_safe_alternatives",zh)

    path=OUT/"algorithm.csv"
    if path.is_file():
        results=read_csv(path)
        cases=list(dict.fromkeys(r["case"] for r in results))
        fig,axes=plt.subplots(1,3,figsize=(9,3.3),layout="constrained")
        arms=("full","no_heat_guidance","ordinary_dp")
        captions=(T("完整适配","Full adapter"),T("无热搜索引导","No thermal search"),T("普通 DP","Ordinary DP"))
        for j,arm in enumerate(arms):
            for i,case in enumerate(cases):
                x=i+(j-1)*.23
                rows=[r for r in results if (r["case"],r["arm"])==(case,arm)]
                successes=[r for r in rows if r["safe"]=="True"]
                axes[0].bar(x,len(successes),width=.19,color=COLORS[j],label=captions[j] if i==0 else None)
                for r in successes:
                    axes[1].scatter(x,float(r["first_s"]),s=25,marker=("o","s","^")[j],color=COLORS[j],alpha=.83)
        axes[0].set_ylabel(T("安全交付（3 次中）","Safe deliveries (of 3)"),fontproperties=F)
        axes[0].set_yticks(range(4))
        axes[1].set_ylabel(T("首个安全解时间（s）","Time to first safe result (s)"),fontproperties=F)
        contrast=read_csv(OUT/"algorithm_pairs.csv")
        for i,case in enumerate(cases):
            for j,arm in enumerate(arms[1:]):
                delta=[float(r["savings_pct"]) for r in contrast if r["case"]==case and
                       r["contrast"]==arm and r["both_safe"]=="True"]
                if delta:
                    axes[2].bar(i+(j-.5)*.25,float(np.median(delta)),width=.21,color=COLORS[j+1])
        axes[2].axhline(0,lw=.7,color="#777")
        axes[2].set_ylabel(T("完整适配的配对节能（%）","Paired energy savings of full adapter (%)"),fontproperties=F)
        for ax in axes:
            ax.set_xticks(range(len(cases)),cases)
            grid(ax)
        handles,labels=axes[0].get_legend_handles_labels()
        fig.legend(handles,labels,prop=F,ncol=3,loc="outside upper center")
        save(fig,"07_adapter_ablation",zh)

if __name__=="__main__":
    FIG.mkdir(exist_ok=True)
    for zh in (True,False):
        figures(zh)
