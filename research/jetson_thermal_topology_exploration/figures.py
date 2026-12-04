"""Render the bilingual paper figures from archived CSV/JSON results."""
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager, ticker
from matplotlib.lines import Line2D
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch
import numpy as np
import pandas as pd

OUT=Path(__file__).resolve().parent/"results"
FIG=OUT/"figures"
BLUE="#285981"
TEAL="#367568"
ORANGE="#a75333"
PURPLE="#756293"
GREY="#53606a"
TOPO=["nominal","weak","matched_local_heat","merged","restructured","local","p1_migration","p1_migration_matched","small"]
SHORT={
    "nominal":("名义 Orin","Nominal Orin"),
    "weak":("弱外部散热","Weaker cooling"),
    "matched_local_heat":("局部聚热匹配","Matched local heating"),
    "merged":("导热板降阶","Plate reduction"),
    "restructured":("无导热板重构","Plate-free network"),
    "local":("局部散热主导","Local cooling"),
    "p1_migration":("原平台迁移","P1 transfer"),
    "p1_migration_matched":("原平台迁移匹配","Matched P1 transfer"),
    "small":("小热容 Orin","Small-capacity Orin"),
    "nominal_freq":("名义网频档反馈","Orin with OPP feedback"),
    "joint_R3_T0.55_resnet_mean008":("中等聚热联合","Joint moderate heating"),
    "joint_R9.76_T0.55_resnet_mean008":("强聚热联合","Joint strong heating")
}


def tr(zh,en,i):
    return (zh,en)[i]


def label(name,i):
    return SHORT.get(name,(name,name))[i]


def data(name):
    return pd.read_csv(OUT/name)


def export(fig,name,i):
    for suffix in ("png","svg"):
        path=FIG/f"{name}_{('zh','en')[i]}.{suffix}"
        fig.savefig(path,dpi=300,facecolor="white",bbox_inches="tight",pad_inches=.09,
                    metadata={"Date": None} if suffix=="svg" else None)
        if suffix=="svg":
            content=path.read_text(encoding="utf8")
            path.write_text("\n".join(line.rstrip() for line in content.splitlines())+"\n",
                            encoding="utf8",newline="\n")
    plt.close(fig)


def axis(ax, x=None, y=None):
    if x:
        ax.set_xlabel(x)
    if y:
        ax.set_ylabel(y,rotation=0,ha="left")
        ax.yaxis.set_label_coords(0,1.025)
    ax.spines[["top","right"]].set_visible(False)
    ax.tick_params(length=3,color="#4d5459")
    ax.grid(axis="y",color="#dce1e4",linewidth=.55)
    ax.set_axisbelow(True)


def topology(i):
    models={x["model"]:x for x in pd.read_json(OUT/"models.json").to_dict("records")}
    fig,axes=plt.subplots(2,4,figsize=(11.6,5.0),layout="constrained")
    for ax,name in zip(axes.ravel(),TOPO[:-1]):
        row=models[name]
        g=np.asarray(row["g_W_K"])
        labels=row["nodes"]
        coords=dict(CPU=(.17,.79),GPU=(.5,.79),DLA=(.83,.79),internal=(.5,.56),
                    TTP=(.5,.40),sink=(.5,.24),board=(.5,.46),ambient=(.5,.06))
        if "TTP" not in labels and "sink" in labels:
            coords["sink"]=(.5,.27)
        if "sink" not in labels:
            coords["internal"]=(.5,.44)
        def connect(a,b,weight):
            x,y=np.array([coords[a],coords[b]]).T
            arc=0.
            if {a,b}=={"CPU","DLA"}:
                arc=-.22 if x[0]>x[1] else .22
            if {a,b} in ({"GPU","sink"},{"GPU","ambient"}) and (
                name in ("restructured","local")):
                arc=.33
            ax.add_patch(FancyArrowPatch(coords[a],coords[b],arrowstyle="-",
                         connectionstyle=f"arc3,rad={arc}",color="#405560",
                         lw=1.05 if weight>=.25 else .68,ls="-" if weight>=.25 else "--",zorder=0))
        for a,left in enumerate(labels):
            for b,right in enumerate(labels[:a]):
                if -g[a,b]>1e-10:
                    connect(left,right,-g[a,b])
            ambient=g[a].sum()
            if ambient>1e-10:
                connect(left,"ambient",ambient)
        for item in (*labels,"ambient"):
            x,y=coords[item]
            text={"internal":tr("内部","Board",i),"board":tr("板级","Board",i),"sink":tr("散热器","Sink",i),
                  "TTP":tr("导热板","Plate",i),"ambient":tr("环境","Ambient",i)}.get(item,item)
            fill="#e2edf5" if item in ("CPU","GPU","DLA") else "#e4efec"
            ax.add_patch(FancyBboxPatch((x-.107,y-.048),.214,.096,
                          boxstyle="round,pad=0.01,rounding_size=0.017",
                          facecolor=fill,edgecolor="#405560",linewidth=.75,zorder=1))
            ax.text(x,y,text,ha="center",va="center",fontsize=8.5,zorder=2)
        ax.set(xlim=(0,1),ylim=(-.02,.97),title=label(name,i))
        ax.axis("off")
    fig.legend(handles=[Line2D([0],[0],color=GREY,label=tr("导热支路 ≥ 0.25 W/K","Conductance ≥ 0.25 W/K",i)),
               Line2D([0],[0],color=GREY,ls="--",label=tr("导热支路 < 0.25 W/K","Conductance < 0.25 W/K",i))],
               loc="outside lower center",frameon=False,ncol=2)
    export(fig,"01_networks",i)


def responses(i,p,w):
    chosen=["nominal","weak","merged","matched_local_heat","restructured","local","p1_migration","small"]
    subset=p[(p.gpu_MHz==408)&p.model.isin(chosen)].set_index("model").loc[chosen]
    colors=[BLUE,GREY,TEAL,ORANGE,PURPLE,"#51868c","#784732","#8195a5"]
    fig,(ax,bx)=plt.subplots(1,2,figsize=(10.4,3.6),width_ratios=(1,1.34),layout="constrained")
    for j,(name,row) in enumerate(subset.iterrows()):
        ax.barh(j,row.transfer_K_W,color=colors[j],height=.62)
        ax.text(row.transfer_K_W+.12,j,f"{row.transfer_K_W:.2f}",va="center",fontsize=9)
    ax.set(yticks=range(len(chosen)),yticklabels=[label(n,i) for n in chosen],xlim=(0,11.3))
    ax.invert_yaxis()
    axis(ax,x=tr("GPU 转移响应（K/W）","GPU transfer response (K/W)",i))
    lines=[("nominal",BLUE,"-"),("matched_local_heat",ORANGE,"--"),("local",TEAL,"-."),
           ("p1_migration",PURPLE,":"),("small",GREY,(0,(4,2,1,2)))]
    for n,color,ls in lines:
        z=w[w.model==n]
        bx.plot(z.t_s,z.gpu_transfer_K,color=color,linestyle=ls,lw=1.4,label=label(n,i))
    bx.set_xscale("log")
    bx.set(xlim=(.006,40),ylim=(0,10.3))
    bx.set_xticks([.01,.1,1,10],labels=["0.01","0.1","1","10"])
    axis(bx,tr("阶跃后时间（s）","Time after step (s)",i),tr("GPU 降温（K）","GPU cooling (K)",i))
    bx.legend(frameon=False,loc="upper left",fontsize=8.5)
    export(fig,"02_transfer_response",i)


def controls(i,p,screen):
    names=["nominal","weak","merged","matched_local_heat","restructured","local","p1_migration_matched"]
    p=p[p.gpu_MHz==408].set_index("model").loc[names]
    source=screen[(screen.pool=="free")&(screen.ambient_C==50)]
    summary=source.groupby("model")[["common_safe","power_legal"]].sum().loc[names]
    cold=summary.common_safe/summary.power_legal
    fig,axes=plt.subplots(1,3,figsize=(11.5,3.6),sharey=True,layout="constrained")
    for ax,values,title,color in zip(axes,(p.balanced_K_W,p.transfer_K_W,cold),
            (tr("加权总体温升（K/W）","Weighted common rise (K/W)",i),
             tr("GPU 转移响应（K/W）","GPU transfer (K/W)",i),
             tr("计算节点安全比例","Compute-node safety",i)),(BLUE,ORANGE,TEAL)):
        ax.barh(np.arange(len(names)),values,color=color,height=.58)
        axis(ax,title)
        if ax is axes[-1]:
            ax.set_xlim(0,1.24)
            ax.set_xticks(np.linspace(0,1,6))
            ax.xaxis.set_major_formatter(ticker.PercentFormatter(1))
            for j,row in enumerate(summary.itertuples()):
                ax.text(cold.iloc[j]+.03,j,f"{row.common_safe}/{row.power_legal}",va="center",fontsize=9)
        else:
            ax.set_xlim(0,max(values)*1.2)
            for j,x in enumerate(values):
                ax.text(x+max(values)*.018,j,f"{x:.2f}",va="center",fontsize=9)
    axes[0].set(yticks=np.arange(len(names)),yticklabels=[label(n,i) for n in names])
    axes[0].invert_yaxis()
    export(fig,"03_cooling_controls",i)


def candidates(i,rows):
    names=["nominal","weak","matched_local_heat","local","p1_migration_matched"]
    colors=[BLUE,GREY,ORANGE,TEAL,PURPLE]
    markers=["o","v","s","^","D"]
    fig,axes=plt.subplots(1,2,figsize=(10.5,3.6),layout="constrained")
    d=rows[(rows.flow=="raw_b60")&(rows.ambient_C==50)]
    for ax,pool in zip(axes,("fixed","free")):
        for name,color,marker in zip(names,colors,markers):
            x=d[(d.model==name)&(d.pool==pool)]
            ax.scatter(x.energy_j,x.hot_hi_c,s=32,marker=marker,edgecolor=color,
                       color=color,linewidth=.7,label=label(name,i),alpha=.85)
        ax.axhline(97,color="#252525",ls="--",lw=1.0,label=tr("97°C 温限","97°C limit",i))
        ax.set_title(tr("固定频档 612 / 1228.8 MHz","Fixed OPPs at 612 / 1228.8 MHz",i) if pool=="fixed"
                     else tr("开放合法频档","Free choice of legal OPPs",i))
        axis(ax,tr("完整系统能耗（J）","Complete system energy (J)",i),
             tr("计算节点峰温（°C）","Compute-node peak (°C)",i))
    h,l=axes[-1].get_legend_handles_labels()
    fig.legend(h,l,loc="outside lower center",ncol=3,frameon=False,fontsize=8.5)
    export(fig,"04_energy_temperature",i)


def long_run(i):
    d=data("long_traces.csv.gz")
    fig,axes=plt.subplots(1,2,figsize=(10.5,3.7),layout="constrained",sharey=True)
    names=["nominal","weak","local"]
    for ax,entry in zip(axes,("cold","frozen_high_pressure")):
        for name,color,style in zip(names,[BLUE,ORANGE,TEAL],["-","--","-."]):
            z=d[(d.model==name)&(d.entry==entry)]
            ax.plot(z.t_s,z.GPU_C,color=color,ls=style,lw=1.25,label=label(name,i))
        for t in (60,120,300):
            ax.axvline(t,color="#a5adb2",ls=":",lw=.7)
        ax.axhline(97,color="#24282a",ls=":",lw=1)
        ax.set(xlim=(0,303),xticks=(0,60,120,180,240,300),
               title=tr("冷启动","Cold start",i) if entry=="cold" else tr("高负载历史后","After high-load history",i))
        axis(ax,tr("持续运行时间（s）","Elapsed run time (s)",i),
             tr("GPU 温度（°C）","GPU temperature (°C)",i))
    handles,labels=axes[-1].get_legend_handles_labels()
    fig.legend(handles,labels,loc="outside lower center",ncol=3,frameon=False,fontsize=9)
    export(fig,"05_continuous_temperatures",i)


def factorial(i,s):
    r=s[(s.group=="joint")&(s.pool=="free")&(s.ambient_C==50)].copy()
    axes_def=[("zero",tr("零反馈","Zero feedback",i)),("u008","0.008 W/K"),
              ("u020","0.020 W/K"),("resnet_mean008",tr("频档相关","OPP-dependent",i))]
    times=[.033,.55,1.01]
    gain=[.96,3,9.76]
    fig,axes=plt.subplots(1,4,figsize=(11.6,3.6),layout="constrained",sharey=True)
    for ax,(feedback,title) in zip(axes,axes_def):
        values=np.zeros((3,3))
        for a,R in enumerate(gain):
            for b,t in enumerate(times):
                name=f"joint_R{R:g}_T{t:g}_{feedback}"
                row=r[r.model==name]
                values[a,b]=row.common_safe.sum()/row.power_legal.sum() if row.power_legal.sum() else np.nan
        pic=ax.imshow(values,vmin=0,vmax=1,cmap="Blues",aspect="equal")
        for a,b in np.ndindex(3,3):
            f=values[a,b]
            ax.text(b,a,"–" if np.isnan(f) else f"{100*f:.0f}%",ha="center",va="center",
                    color="white" if f>.57 else "#20262a",fontsize=9.5)
        ax.set_xticks(range(3),labels=[f"{t:g}" for t in times])
        ax.set_yticks(range(3),labels=[f"{g:g}" for g in gain])
        ax.set_title(title)
        ax.set_xlabel(tr("GPU 半响应时间（s）","GPU half-response (s)",i))
    axes[0].set_ylabel(tr("转移响应（K/W）","Transfer (K/W)",i),rotation=0,ha="left")
    axes[0].yaxis.set_label_coords(-.03,1.16)
    fig.colorbar(pic,ax=axes,shrink=.65,pad=.025,format=ticker.PercentFormatter(1))
    export(fig,"06_joint_safety",i)


def algorithms(i):
    raw=data("algorithm.csv.gz")
    names=list(raw.model.unique())
    arms=["full","no_heat_guidance","ordinary_dp"]
    cols=[BLUE,ORANGE,TEAL]
    legends=[tr("完整第三章适配","Full Chapter 3 adapter",i),tr("取消热引导","No thermal search guidance",i),
             tr("普通 DP","Ordinary DP",i)]
    fig,(ax,bx)=plt.subplots(1,2,figsize=(11.8,4.7),sharey=True,layout="constrained")
    for j,(arm,color,legend) in enumerate(zip(arms,cols,legends)):
        r=raw[raw.arm==arm].groupby("model")
        counts=r.safe.agg(["sum","size"]).loc[names]
        timing=r.first_s.median().loc[names]
        y=np.arange(len(names))+(j-1)*.236
        ax.barh(y,counts["sum"]/counts["size"],height=.19,color=color,label=legend)
        for p,item in enumerate(counts.itertuples()):
            ax.text(item.sum/item.size+.017,y[p],f"{item.sum}/{item.size}",va="center",fontsize=8)
        bx.scatter(timing,y,color=color,marker=("o","s","^")[j],s=24,label=legend,zorder=3)
    ax.set(yticks=np.arange(len(names)),yticklabels=[label(n,i) for n in names],xlim=(0,1.19))
    ax.set_xticks(np.linspace(0,1,6))
    ax.xaxis.set_major_formatter(ticker.PercentFormatter(1))
    ax.invert_yaxis()
    axis(ax,tr("60 s 内认证安全覆盖","Certified safe coverage within 60 s",i))
    axis(bx,tr("成功运行首解时间中位数（s）","Median first safe solution (s)",i))
    fig.legend(*ax.get_legend_handles_labels(),loc="outside lower center",frameon=False,ncol=3,fontsize=9)
    export(fig,"07_algorithm_ablation",i)


def run():
    FIG.mkdir(exist_ok=True)
    p=data("physical.csv.gz")
    w=data("step.csv.gz")
    screen=pd.concat([data(x) for x in ("screening_topology.csv.gz","screening_parameters.csv.gz") if (OUT/x).exists()])
    for i in (0,1):
        family="SimSun" if i==0 else "Times New Roman"
        font_manager.findfont(family,fallback_to_default=False)
        plt.rcParams.update({"font.family":family,"font.size":10.5,"axes.labelsize":10.5,
                             "axes.titlesize":11,"axes.unicode_minus":False,"svg.fonttype":"none",
                             "svg.hashsalt":"jetson-thermal-topology",
                             "axes.spines.top":False,"axes.spines.right":False})
        topology(i)
        responses(i,p,w)
        controls(i,p,screen)
        candidates(i,data("fixed_topology.csv.gz"))
        if (OUT/"long_traces.csv.gz").exists():
            long_run(i)
        if (screen.group=="joint").any():
            factorial(i,screen)
        if (OUT/"algorithm.csv.gz").exists():
            algorithms(i)


if __name__=="__main__":
    run()
