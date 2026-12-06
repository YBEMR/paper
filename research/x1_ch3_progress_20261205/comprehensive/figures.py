"""Rebuild the vector figures and the editable performance table."""
from pathlib import Path
import os
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager as fm
import numpy as np
import pandas as pd

HERE=Path(__file__).resolve().parent
PROJECT=Path(os.environ.get("X1_PROJECT",HERE.parent))
OUT=HERE.parent.parent/"latex"/"figures"/"x1_ch3_comprehensive"
OUT.mkdir(parents=True,exist_ok=True)
for name in ("SimSun","Noto Serif CJK SC","Source Han Serif SC"):
    if any(f.name==name for f in fm.fontManager.ttflist):
        break
plt.rcParams.update({"font.family":["Times New Roman",name],"font.size":10,"axes.unicode_minus":False,
                     "axes.spines.top":False,"axes.spines.right":False,"pdf.fonttype":42,"axes.linewidth":.7})
blue,teal,grey="#315978","#34766b","#666666"
def save(fig,name):
    fig.savefig(OUT/(name+".pdf"),bbox_inches="tight",pad_inches=.04)
    plt.close(fig)

def thermal(d):
    t=d[(d.case=="PHHI")&(d.arm=="Proposed")&(d.limit_C==80)&(d.rep==1)]
    fig,axes=plt.subplots(1,2,figsize=(6.55,2.4),layout="constrained")
    for hot,ls,mark,color,label in [(False,"-","o",blue,"空闲入口"),(True,"--","s",teal,"热历史入口")]:
        q=t[t.history_period.notna()==hot].sort_values("ambient_C")
        for ax,col,y in zip(axes,["J","peak_C"],["整机能耗（J）","峰值温度（°C）"]):
            ax.plot(q.ambient_C,q[col],ls,marker=mark,color=color,label=label,lw=1.3,ms=4)
            ax.set(xlabel="环境温度（°C）",ylabel=y,xticks=[25,35,40])
    axes[0].legend(frameon=False)
    save(fig,"thermal")

def timing(d):
    curves=pd.read_csv(HERE/"events.csv")
    stages=pd.read_csv(HERE/"stages.csv")
    fig,axes=plt.subplots(1,2,figsize=(6.55,2.62),layout="constrained",width_ratios=(1.15,1))
    styles=[("Proposed","X1",blue,"-"),("Random","随机搜索",teal,"--"),("CAuWS-based","CAuWS",grey,"-.")]
    q=d[(d.case=="PHHI")&d.history_period.isna()&(d.ambient_C==35)&(d.limit_C==80)&(d.rep==1)]
    for arm,label,color,ls in styles:
        row=q[q.arm==arm].iloc[0]
        pts=curves[curves.run==row.run]
        xs=np.r_[pts.time_s,row.elapsed_s]
        ys=np.r_[pts.incumbent_J,pts.incumbent_J.iloc[-1]]
        axes[0].step(xs,ys,where="post",color=color,ls=ls,lw=1.4,label=label)
        axes[0].scatter(xs[0],ys[0],s=12,color=color)
    axes[0].set(xlabel="求解时间（s）",ylabel="当前最低安全能耗（J）")
    axes[0].legend(frameon=False,fontsize=8)
    keys=["setup","lower_bound","menu","ranking","certificate","refine","other"]
    row=stages[stages.run==q[q.arm=="Proposed"].iloc[0].run].iloc[0]
    axes[1].barh(["入口","松弛下界","构造菜单","组合排序","电热评价","联合调频","其余求解"],[row[k] for k in keys],color=blue,height=.59)
    axes[1].invert_yaxis()
    axes[1].set_xlabel("阶段耗时（s）")
    save(fig,"time_energy")

def physical():
    p=pd.read_csv(HERE/"traces.csv")
    s=pd.read_csv(HERE/"schedules.csv")
    pars=pd.read_csv(PROJECT/"four_task_tight/parameters.csv")
    freq=pars[(pars.profile=="central")&(pars.task=="VGG19")].clock_MHz.to_numpy()
    fig,axes=plt.subplots(2,1,figsize=(6.55,3.75),layout="constrained")
    for arm,ls,color,label in [("Proposed","-",blue,"X1"),("Proposed-no-joint","--",teal,"调频前")]:
        q=p[(p.case=="D1_25")&(p.arm==arm)]
        axes[0].plot(q.time_s,q.gpu_C,ls,color=color,label=label+" GPU")
        axes[0].plot(q.time_s,q.dla_C,ls,color=color,lw=.85,marker="o" if arm=="Proposed" else "s",markevery=52,ms=2.4,label=label+" DLA")
        q=s[(s.case=="D1_25")&(s.arm==arm)&(s.device=="GPU")].sort_values("start_tick")
        # Include the last held clock preceding the displayed interval.
        a=q[q.start_tick<48000].tail(1)
        b=q[(q.start_tick>=48000)&(q.start_tick<=53000)]
        m=pd.concat([a,b])
        axes[1].step(np.r_[m.start_tick/10000,5.3],np.r_[freq[m["mode"]],freq[m["mode"].iloc[-1]]],where="post",ls=ls,color=color,label=label)
    axes[0].axvline(5,color=grey,lw=.7,ls=":")
    axes[0].set(xlabel="服务时间（s）",ylabel="节点温度（°C）")
    axes[0].legend(frameon=False,ncol=2,fontsize=8)
    axes[1].axvline(5,color=grey,lw=.7,ls=":")
    axes[1].set(xlim=(4.8,5.3),xlabel="服务时间（s）",ylabel="GPU 频率（MHz）")
    axes[1].legend(frameon=False,ncol=2,fontsize=8)
    save(fig,"physics")

def sensitivity(d):
    p=d[d.panel=="multi_parameter"].pivot(index="case",columns="arm",values="J").loc[["ratio_3","ratio_4","ratio_8","hot_8"]]
    fig,ax=plt.subplots(figsize=(4.92,2.35),layout="constrained")
    xx=np.arange(len(p))
    for arm,offset,color,hatch,label in [("Path1",-.15,blue,"","每档对 1 个配方"),("Map1",.15,teal,"//","提名 1 个映射")]:
        ax.bar(xx+offset,100*(p[arm]/p.Default-1),width=.29,color=color,hatch=hatch,label=label)
    ax.set_xticks(xx,["换比 3 段","换比 4 段","换比 8 段","热入口 8 段"])
    ax.set_ylabel("相对默认能耗增幅（%）")
    ax.legend(frameon=False,fontsize=8)
    save(fig,"sensitivity")

if __name__=="__main__":
    d=pd.read_csv(HERE/"runs.csv")
    thermal(d)
    timing(d)
    physical()
    sensitivity(d)
    perf=pd.read_csv(HERE/"performance.csv")
    tab=perf[perf.arm.isin(["Proposed","Zhou-based","Li-based","CAuWS-based","Niknafs-based","CAuWS+joint","Niknafs+joint"])].copy()
    tab["交付"]=tab.safe.astype(str)+"/"+tab.registered.astype(str)
    tab["类数"]=tab.panel.map({"primary":2,"central":4})
    tab=tab.rename(columns={"arm":"方法","mean_J":"能耗/J","mean_peak_C":"峰温/°C","mean_saving_pct":"节能/%"})
    cols=["类数","方法","交付","能耗/J","峰温/°C","节能/%"]
    latex=tab[cols].to_latex(index=False,escape=True,float_format="%.3f")
    (HERE/"performance.tex").write_text(r"\begingroup\small\setlength{\tabcolsep}{3pt}"+"\n"+latex+r"\endgroup"+"\n", encoding="utf8",newline="\n")
