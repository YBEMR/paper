"""Vector figures from the exported measurements."""
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

HERE=Path(__file__).resolve().parent
BLUE,TEAL,GRAY="#355a7a","#39786c","#535353"


def save(fig,name):
    for dest,ext in ((HERE/"figures","png"),(HERE.parents[1]/"latex/figures/x1_mapspace","pdf")):
        dest.mkdir(parents=True,exist_ok=True)
        fig.savefig(dest/(name+"."+ext),**({"dpi":300} if ext=="png" else {"metadata":{"CreationDate":None}}))
    plt.close(fig)


def main():
    plt.rcParams.update({"font.family":["Times New Roman","SimSun"],"font.size":10,"pdf.fonttype":42,
                         "axes.unicode_minus":False,"axes.spines.top":False,"axes.spines.right":False})
    f=pd.read_csv(HERE/"flows.csv")
    g=f[f["case"]=="four_mix_8"].set_index("arm").loc[["Base","MapEnergy","MapPotential","MapSpread","MapShared"]]
    labels=["当前算法","映射能耗","映射潜力","距离择优","重复场景联选"]
    fig,axes=plt.subplots(1,2,figsize=(6.6,2.65),layout="constrained",sharey=True)
    y=np.arange(len(g))
    axes[0].barh(y,g.maps,color=BLUE,height=.47)
    axes[0].set_yticks(y,labels);axes[0].invert_yaxis();axes[0].set_xlabel("种子中的不同设备映射数")
    axes[1].scatter(g.J,y,marker="o",color=TEAL)
    for E,i in zip(g.J,y):axes[1].annotate(f"{E:.3f}",(E,i),xytext=(0,-11),textcoords="offset points",ha="center",fontsize=8)
    axes[1].margins(x=.21,y=.16);axes[1].set_xlabel("调频后整机能耗 (J)")
    save(fig,"focus")

    q=pd.read_csv(HERE/"mapping_panel.csv")
    g=q[q["case"]=="four_mix_8"]
    fig,axes=plt.subplots(1,2,figsize=(6.7,2.95),sharey=True,layout="constrained")
    for ax,xcol,xlabel in zip(axes,["initial_J","forecast_J"],["种子整机能耗 (J)","预测调频后能耗 (J)"]):
        h=ax.scatter(g[xcol],g.accepted_J,c=g.distance_pct,cmap="viridis",s=35,edgecolors="white",linewidth=.4)
        ax.set_xlabel(xlabel)
        ax.ticklabel_format(style="plain",useOffset=False)
    axes[0].set_ylabel("认证调频后可接受能耗 (J)")
    fig.colorbar(h,ax=axes,label="距最低能耗种子的映射差异 (%)",shrink=.84)
    save(fig,"mapping_quality")

    g=f[(f.stage=="holdout")&(f.arm!="Base") & f.saving_pct.notna()]
    fig,ax=plt.subplots(figsize=(6.65,2.8),layout="constrained")
    for d,color,marker in [(2,BLUE,"o"),(4,TEAL,"s")]:
        sub=g[g.dim==d]
        ax.scatter([list(g["case"]).index(n) for n in sub["case"]],sub.saving_pct,s=32,edgecolors=color,facecolors="white",marker=marker,label=f"{d} 类")
    ax.axhline(0,color=GRAY,lw=.7,zorder=0)
    ax.set_xticks(range(len(g)),g["case"],rotation=28,ha="right",fontsize=9)
    ax.set_ylabel("相对当前算法的节能率 (%)");ax.legend(frameon=False,ncol=2)
    save(fig,"holdout")


if __name__=="__main__":main()
