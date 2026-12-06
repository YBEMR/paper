"""Print-size sensitivity and proxy figures with editable source data."""
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

HERE=Path(__file__).resolve().parent
PDF=HERE.parents[1]/"latex/figures/x1_ch3_design_basis"
PNG=HERE/"figures"
BLUE="#315c79";GREEN="#287165";BROWN="#965836"
TAGS={"D1_25":"D1 · 25 ms","PHHI@49.6":"PHHI · 49.6 °C","ratio6_new":"两任务六场景","four_mix_8":"四任务八场景",
      "same_flow_22":"四任务 · 22 ms","D1_25@72.5":"D1 · 72.5 °C"}
plt.rcParams.update({"font.family":["Times New Roman","SimSun"],"font.size":10,"pdf.fonttype":42,
    "axes.unicode_minus":False,"axes.spines.top":False,"axes.spines.right":False})


def save(fig,name):
    PDF.mkdir(parents=True,exist_ok=True);PNG.mkdir(exist_ok=True)
    fig.savefig(PDF/(name+".pdf"),metadata={"CreationDate":None,"ModDate":None})
    fig.savefig(PNG/(name+".png"),dpi=300)
    plt.close(fig)


def heatmap(arms,labels,tags,name):
    data=pd.read_csv(HERE/"factors.csv").set_index(["factor","tag"])
    fig,ax=plt.subplots(figsize=(6.45,.27*len(arms)+.95),layout="constrained")
    mat=np.zeros((len(arms),len(tags)));lab={}
    for i,arm in enumerate(arms):
        for j,tag in enumerate(tags):
            if (arm,tag) not in data.index:
                lab[i,j]="—";continue
            q=data.loc[(arm,tag)]
            if q.status!="safe":
                lab[i,j]="未交付";continue
            value=q.increase_pct
            mat[i,j]=max(value,0.)
            lab[i,j]=f"{value:+.3f}" if abs(value)>=.0005 else "0.000"
    scale=max(.15,float(mat.max()))
    ax.imshow(mat,aspect="auto",cmap="Blues",vmin=0,vmax=scale)
    for (i,j),value in lab.items():
        ax.text(j,i,value,ha="center",va="center",fontsize=9,color="white" if mat[i,j]>.6*scale else "#222")
    ax.set_yticks(range(len(arms)),labels)
    ax.set_xticks(range(len(tags)),[TAGS[t] for t in tags])
    ax.set_xlabel("相对正式配置的能耗变化 (%)    — 未设对照")
    ax.tick_params(length=0)
    save(fig,name)


def proxy():
    data=pd.read_csv(HERE/"proxy_candidates.csv")
    tags=list(data.tag.drop_duplicates())
    fig,axes=plt.subplots(1,len(tags),figsize=(6.6,2.65),layout="constrained",squeeze=False)
    for tag,ax in zip(tags,axes.flat):
        d=data[data.tag==tag];origin=d.certified_J.min()
        ax.scatter(d.proxy_J-origin,d.certified_J-origin,s=11,color=BLUE,marker="o",alpha=.65)
        ax.scatter(d.independent_scene_J-origin,d.certified_J-origin,s=11,color=BROWN,marker="x",alpha=.65)
        bounds=[min(*ax.get_xlim(),*ax.get_ylim()),max(*ax.get_xlim(),*ax.get_ylim())]
        ax.plot(bounds,bounds,color=".55",ls="--",lw=.8)
        ax.set_title(TAGS.get(tag,tag),fontsize=10)
        ax.set_xlabel("代理偏移量 (J)")
    axes[0,0].set_ylabel("认证能耗偏移量 (J)")
    axes[0,-1].scatter([],[],label="串接",color=BLUE,s=11,marker="o")
    axes[0,-1].scatter([],[],label="独立",color=BROWN,s=11,marker="x")
    axes[0,-1].legend(frameon=False,fontsize=9,handletextpad=.1)
    save(fig,"proxy_accuracy")


def budget():
    data=pd.read_csv(HERE/"factors.csv")
    tags=["D1_25","PHHI@49.6","four_mix_8"]
    fig,axes=plt.subplots(1,2,figsize=(6.55,2.85),layout="constrained")
    for i,(arm,b) in enumerate([("Seed8",8),("Seed12",12),("Seed32",32)]):
        assert all((data.factor==arm).groupby(data.tag).any().get(t,False) for t in tags)
    for tag,col,mark in zip(tags,[BLUE,GREEN,BROWN],["o","s","^"]):
        g=data[(data.tag==tag)&data.factor.isin(["Seed8","Seed12","Seed32","Published"])].copy()
        g["cap"]=g.factor.map({"Published":20,"Seed8":8,"Seed12":12,"Seed32":32});g=g.sort_values("cap")
        safe=g.status=="safe"
        axes[0].plot(g.cap,g.increase_pct,marker=mark,color=col,ms=4,lw=1.1,label=TAGS[tag])
        if not safe.all():axes[0].scatter(g.cap[~safe],[.06]*sum(~safe),transform=axes[0].get_xaxis_transform(),color=col,marker="x")
        axes[1].plot(g.cap,g.maps,marker=mark,color=col,ms=4,lw=1.1)
    for ax in axes:
        ax.set_xticks([8,12,20,32]);ax.set_xlabel("构造种子名额");ax.grid(axis="y",alpha=.2)
    axes[0].set_ylabel("能耗变化 (%)");axes[1].set_ylabel("已认证种子的不同映射数")
    axes[0].legend(frameon=False,fontsize=9)
    save(fig,"seed_budget")


if __name__=="__main__":
    heatmap(["Drop10000","Drop9800","Drop9500","Drop9000","Drop8500","CapacityEnds","CapacityUniform","CapacityTight",
        "EnergyOnly","LoadOnly","PhaseZero","PhaseAligned","PhaseQuarter"],
        ["去 10000","去 9800","去 9500","去 9000","去 8500","仅两端","等间距五档","偏宽五档",
        "仅低能耗配额","仅低负载配额","零相位","两同相","四同相"],["D1_25","ratio6_new","four_mix_8"],"coarse_parameters")
    heatmap(["SlackZero","SlackHalf","SlackFull","NPUFirst","Alternate2","Repeat2","Grid2","Grid5","Grid10","HotEnergy","HotMixedOne"],
        ["仅当前时长","半额期限余量","全额期限余量","NPU 优先","交替两轮 · 固定轨迹","交替两轮 · 更新轨迹",
        "完成时刻 0.2 ms","完成时刻 0.5 ms","完成时刻 1.0 ms","超温按能耗提名","混合安全与超温提名"],
        ["D1_25","PHHI@49.6","D1_25@72.5","four_mix_8"],"fine_parameters")
    proxy()
    budget()
