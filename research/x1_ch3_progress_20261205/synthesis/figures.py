"""Generate manuscript PDF figures and matching PNG previews from the published CSVs."""
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

HERE=Path(__file__).resolve().parent
BLUE="#325D79"
GREEN="#287166"
BROWN="#965A39"
plt.rcParams.update({"font.family":["Times New Roman","SimSun"],"font.size":10,"pdf.fonttype":42,
                     "axes.unicode_minus":False,"axes.spines.right":False,"axes.spines.top":False})


def save(fig,name):
    for folder,ext in [(HERE/"figures","png"),(HERE.parents[1]/"latex/figures/x1_ch3_synthesis","pdf")]:
        folder.mkdir(parents=True,exist_ok=True)
        fig.savefig(folder/(name+"."+ext),**({"dpi":300} if ext=="png" else {"metadata":{"CreationDate":None}}))
    plt.close(fig)


def regression():
    frame=pd.read_csv(HERE/"regression.csv").set_index("case")
    families=["alternate","heavy","ratio","hot","four_mix"]
    values=np.array([[frame.loc[f"{fam}_{n}","savings_pct"] for n in [3,4,8]] for fam in families])
    fig,ax=plt.subplots(figsize=(4.45,2.55),layout="constrained")
    im=ax.imshow(values,vmin=0,vmax=max(1,values.max()),cmap="Blues",aspect="auto")
    for (y,x),z in np.ndenumerate(values):
        ax.text(x,y,f"{z:.3f}",ha="center",va="center",color="white" if z>.65 else "#202020")
    ax.set_xticks(range(3),["3","4","8"]);ax.set_xlabel("连续场景数")
    ax.set_yticks(range(5),["两类 · 交替负载","两类 · 持续重载","两类 · 换比","两类 · 热入口","四类 · 换比"])
    fig.colorbar(im,ax=ax,label="相对恢复版本节能率 (%)")
    save(fig,"regression")


def mechanisms():
    df=pd.read_csv(HERE/"ablation.csv")
    q=df[df["case"]=="four_mix_8"].set_index("arm")
    arms=["RecipePool","NoLink","NoSpread","NoPotential","Adaptive"]
    labels=["配方池后去重","关闭联选","关闭距离择优","关闭潜力提名","完整算法"]
    delta=q.loc[arms,"J"]-q.loc["Adaptive","J"]
    fig,ax=plt.subplots(figsize=(5.45,2.65),layout="constrained")
    y=np.arange(len(arms))
    ax.hlines(y,0,delta,color=".77",lw=1)
    ax.scatter(delta,y,color=[BLUE,BLUE,BLUE,BLUE,GREEN],s=30,zorder=3)
    for i,v in enumerate(delta):ax.annotate(f"{v:.3f}",(v,i),xytext=(5,0),textcoords="offset points",va="center",fontsize=9)
    ax.set_yticks(y,labels);ax.set_ylim(4.5,-.5);ax.set_xlim(-.12,max(delta)*1.18)
    ax.set_xlabel("相对完整算法的额外整机能耗 (J)")
    save(fig,"mechanisms")


def timing():
    data=pd.read_csv(HERE/"timing_medians.csv")
    arms=["Adaptive","Parent","Zhou-based","Li-based","CAuWS-based","Niknafs-based","CAuWS+joint","Niknafs+joint","Reference-rank","Random"]
    labels=["完整算法","恢复版本",*arms[2:]]
    fig,axes=plt.subplots(1,2,figsize=(7.05,3.85),sharex=True,sharey=True,layout="constrained")
    for ax,c,title in zip(axes,["PHHI","four_mix_4"],["两类 · 两场景","四类 · 四场景"]):
        q=data[(data["case"]==c)&(data.limit_C==80)].set_index("arm").reindex(arms)
        y=np.arange(len(arms))
        ax.hlines(y,q.first_safe_s,q.wall_s,color=".72",lw=1)
        ax.scatter(q.first_safe_s,y,marker="o",facecolor="white",edgecolor=BLUE,s=28,label="首次安全解")
        ax.scatter(q.wall_s,y,marker="s",color=GREEN,s=22,label="完整求解")
        for i,r in enumerate(q.itertuples()):
            if pd.isna(r.wall_s):ax.text(.4,i,"未设此基线",color=".35",va="center",fontsize=8)
            elif pd.isna(r.first_safe_s):ax.text(.4,i,"未交付",color=BROWN,va="center",fontsize=8)
        ax.set_title(title,fontsize=10);ax.set_xlabel("求解墙钟中位数 (s)");ax.set_xlim(left=0)
        ax.set_yticks(y,labels);ax.grid(axis="x",color=".9",lw=.6);ax.set_axisbelow(True)
    axes[0].invert_yaxis();axes[1].legend(frameon=False,loc="lower right",fontsize=8)
    save(fig,"timing")


if __name__=="__main__":
    regression();mechanisms()
    if (HERE/"timing_medians.csv").exists():timing()
