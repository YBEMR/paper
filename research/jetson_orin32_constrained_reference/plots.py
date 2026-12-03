"""Render the registered RC topology, steady cases, and event witnesses."""

import argparse
from pathlib import Path
import sys

import matplotlib as mpl
mpl.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.colors import ListedColormap
import numpy as np

from audit import csv_rows
from platform32 import Electrical, REG, RESULTS, heat_net
from steady import electrothermal, choices, scope_mask

sys.path.insert(0,str(Path(__file__).resolve().parent.with_name("jetson_orin_reference_mvp")))
from plot import style

style()
mpl.rcParams.update({"svg.hashsalt":"orin32-r20261203","font.size":9,"savefig.facecolor":"white"})
COLORS={"energy":"#20668C","independent":"#877923","joint":"#AD493D"}


def dump(fig,path,name):
    fig.savefig(path/f"{name}.png",dpi=300)
    svg=path/f"{name}.svg"
    fig.savefig(svg,metadata={"Date":None})
    svg.write_bytes(b"\n".join(line.rstrip() for line in svg.read_bytes().splitlines())+b"\n")
    fig.savefig(path/f"{name}.pdf",metadata={"CreationDate":None,"ModDate":None})
    plt.close(fig)


def grid_figure(path,results):
    labels=["A","B","C","D"]
    colors=ListedColormap(["#CEE7E2","#EFC480","#CE8574","#E1E5EE"])
    fig,axes=plt.subplots(2,3,figsize=(9,5.15),layout="constrained")
    for row,mode in enumerate(REG["modes"]):
        data=csv_rows(results/f"steady_{mode}_nominal.csv.gz")
        data={(int(x["b_per_s"]),float(x["ambient_c"]),float(x["rpa"])):x
              for x in data if x["scope"]=="full" and x["timing"]=="nominal" and
              x["thermal"]=="symmetric" and x["bypass"]=="0" and x["fallback"]=="0"}
        for col,load in enumerate(REG["loads_b"]):
            ax=axes[row,col]
            codes=np.zeros((3,3))
            for i,amb in enumerate(REG["ambient_c"]):
                for j,r in enumerate(REG["external_resistance"]):
                    entry=data[load,amb,r]
                    code=entry["category"]
                    codes[i,j]=labels.index(code)
                    margin=entry["energy_margin_to_limit_k"]
                    text=code if margin=="" else f"{code}\n{float(margin):+.1f} K"
                    ax.text(j,i,text,ha="center",va="center")
            ax.imshow(codes,cmap=colors,vmin=-0.5,vmax=3.5,aspect="auto",interpolation="none")
            ax.set(xticks=range(3),xticklabels=["0.40","0.75","1.00"],yticks=range(3),
                   yticklabels=REG["ambient_c"],title=("MAXN" if mode=="maxn" else "原生 40 W")+"  ·  B "+str(load)+" 次/s")
            ax.tick_params(length=0)
            if col==0:
                ax.set_ylabel("环境温度（°C）")
            if row==1:
                ax.set_xlabel("外部热阻（K/W）")
    dump(fig,path,"steady_grid")


def fronts_figure(path):
    configs=[("maxn","nominal","nominal","symmetric",False,0.75,None),
             ("maxn","nominal","clock_dominant","symmetric",False,1,None),
             ("maxn","nominal","nominal","symmetric",False,1,(930.75,1408))]
    titles=["(a) 设计边界，全部频档","(b) 弱散热，B 类条件画像","(c) 弱散热，固定最高频对"]
    fig,axes=plt.subplots(1,3,figsize=(9.8,3.52),layout="constrained",sharey=True)
    for ax,cfg,title in zip(axes,configs,titles):
        mode,power,timing,family,fallback,rpa,scope=cfg
        el=Electrical(mode,power,timing,fallback)
        grid=el.capacity(60)
        idx=np.flatnonzero(grid["cap"] & grid["budget"] & scope_mask(grid,scope))
        en,t,_=electrothermal(el,grid,idx,heat_net(family,rpa,50),0)
        hot,margin,_,cool,safe,_,best,_=choices(en,t)
        safe_mask=margin<=1e-9
        ax.scatter(en[~safe_mask],hot[~safe_mask],s=7,c="#BB8D82",alpha=0.50,linewidths=0,label="超温")
        ax.scatter(en[safe_mask],hot[safe_mask],s=7,c="#82B2AF",alpha=0.50,linewidths=0,label="双温限安全")
        rank=np.lexsort((t[:,4],hot,en))
        leading=np.r_[np.inf,np.minimum.accumulate(hot[rank])[:-1]]
        front=rank[hot[rank]<leading-1e-9]
        ax.plot(en[front],hot[front],color="#233858",lw=1.25,label="Pareto 前沿")
        ax.scatter(en[best],hot[best],marker="o",s=55,facecolor="white",edgecolor="#223C60",zorder=4,label="最低能耗")
        if len(safe):
            ax.scatter(en[safe[0]],hot[safe[0]],marker="D",s=24,c="#233858",zorder=5,label="安全最低能耗")
        ax.axhline(97,ls="--",color="#8C5147",lw=0.9)
        ax.set(xlabel="1 s 窗口能耗（J）",title=title)
        ax.grid(axis="y",alpha=.22)
    axes[0].set_ylabel("最大局部热点（°C）")
    handles,labels=axes[0].get_legend_handles_labels()
    fig.legend(handles,labels,loc="outside upper center",ncol=5,frameon=False)
    dump(fig,path,"pareto")


def event_figure(path,results):
    tr=[r for path in sorted(results.glob("event_trace_*.csv.gz")) for r in csv_rows(path)]
    rows=csv_rows(results/"event_selected.csv")
    lookup={(r["case"],r["flow"],r["policy"]):r for r in rows}
    alt=[k for k in lookup if k[2]=="energy" and k[0].startswith("B") and
         lookup[k]["verdict"]=="violates_temperature" and lookup[k[:2]+("joint",)]["verdict"]=="safe"]
    special=alt[0][:2] if alt else ("E3_fixed","light_heavy")
    examples=[("E1","light_heavy"),special]
    fig,axes=plt.subplots(2,2,figsize=(9,6.1),layout="constrained",sharex="row")
    for col,key in enumerate(examples):
        subset=[x for x in tr if (x["case"],x["flow"])==key]
        for policy,c in COLORS.items():
            panel=[x for x in subset if x["policy"]==policy]
            if not panel:
                continue
            ts=[float(x["time_s"]) for x in panel]
            hot=[max(float(x[n+"_c"]) for n in ("cpu","gpu","dla")) for x in panel]
            ttp=[float(x["ttp_c"]) for x in panel]
            internal=[float(x["internal_c"]) for x in panel]
            dash={"energy":"-","independent":"--","joint":"-."}[policy]
            axes[0,col].plot(ts,hot,color=c,ls=dash,label={"energy":"能耗","independent":"逐窗","joint":"联合"}[policy],lw=1.55)
            axes[1,col].plot(ts,ttp,color=c,ls=dash,lw=1.55)
            if policy=="energy":
                axes[1,col].plot(ts,internal,color=c,lw=1.1,ls=":",label="能耗方案内部节点")
        phases=REG["event"]["flows"][key[1]]
        for r,limit in enumerate((97,80)):
            ax=axes[r,col]
            ax.axhline(limit,color="#555555",ls="--",lw=.8)
            for time in np.cumsum([duration for _,duration in phases])[:-1]:
                ax.axvline(time,color="#757575",ls=":",lw=.95)
            ax.grid(axis="y",alpha=.18)
        names={"light_heavy":"轻载→重载","heavy_light":"重载→轻载","heavy":"持续重载",
               "middle":"持续中载","short_heavy":"单窗口重载"}
        axes[0,col].set_title(f"({chr(97+col)}) {key[0]}  {names[key[1]]}")
        axes[1,col].set_xlabel("经过时间（s）")
    axes[0,0].set_ylabel("局部峰温轨迹（°C）")
    axes[1,0].set_ylabel("导热板与内部节点（°C）")
    axes[0,0].legend(frameon=False,ncol=3,loc="best")
    axes[1,0].legend(frameon=False,loc="best")
    dump(fig,path,"continuous_temperature")
    return special


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--results",type=Path,default=RESULTS)
    p.add_argument("--figures",type=Path,default=RESULTS.parent/"figures")
    a=p.parse_args()
    a.figures.mkdir(parents=True,exist_ok=True)
    grid_figure(a.figures,a.results)
    fronts_figure(a.figures)
    print("event panel",event_figure(a.figures,a.results))
