"""Render vector and 300-dpi versions of the paired comparisons."""
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

HERE=Path(__file__).resolve().parent
BLUE,TEAL,GRAY="#345875","#398177","#555555"


def export(fig,name):
    for path,ext in [(HERE/"figures","png"),(HERE.parents[1]/"latex/figures/x1_mapping_diversity","pdf")]:
        path.mkdir(parents=True,exist_ok=True)
        args={"dpi":300} if ext=="png" else {"metadata":{"CreationDate":None}}
        fig.savefig(path/(name+"."+ext),**args)
    plt.close(fig)


def main():
    plt.rcParams.update({"font.family":["Times New Roman","SimSun"],"font.size":10,
                         "pdf.fonttype":42,"axes.unicode_minus":False,"axes.spines.top":False,
                         "axes.spines.right":False,"axes.linewidth":.75})
    f=pd.read_csv(HERE/"flows.csv")
    f=f[(f.classes==4)&f.safe]
    groups=[("发现",["mix_shift","four_mix_3","four_mix_4","peak"]),
            ("留出",["four_mix_8","balanced_idle","loose","reverse","added_hot"])]
    fig,axes=plt.subplots(1,2,figsize=(6.8,3.05),layout="constrained",sharey=True,
                          gridspec_kw={"width_ratios":[4,5]})
    for ax,(title,cases) in zip(axes,groups):
        ax.axhline(0,color=GRAY,lw=.7)
        for offset,name,color,mark,label in [(-.18,"Cap2",BLUE,"o","映射限额"),(0,"Potential",GRAY,"s","潜力提名"),
                                              (.18,"Cap2+Potential",TEAL,"^","组合")]:
            vals=f[f.arm==name].set_index("case").loc[cases]
            ax.scatter(np.arange(len(cases))+offset,vals.saving_pct,s=27,edgecolor=color,
                       facecolor="white",marker=mark,label=label)
        ax.set_xticks(range(len(cases)),cases,rotation=30,ha="right",fontsize=8)
        ax.set_title(title+"工况",fontsize=10)
        ax.margins(x=.09)
    axes[0].set_ylabel("相对冻结算法的整机节能率 (%)")
    axes[0].legend(frameon=False,fontsize=8,loc="upper left")
    export(fig,"paired")

    arms=["Base","Local","Cap2","Unique","Hybrid","Potential","Cap2+Potential"]
    names=["冻结","局部配方","映射限额","映射优先","混合选择","潜力提名","组合"]
    g=f[f["case"]=="four_mix_4"].set_index("arm").loc[arms]
    fig,axes=plt.subplots(1,2,figsize=(6.6,2.95),layout="constrained",sharey=True)
    pos=np.arange(len(names))
    axes[0].barh(pos,g.mappings,color=BLUE,height=.48)
    axes[1].barh(pos,g.hamming_pct,color=TEAL,height=.48)
    axes[0].set_yticks(pos,names);axes[0].invert_yaxis()
    axes[0].set_xlabel("20 个种子的不同映射数")
    axes[0].set_xticks([0,3,6,9,12]);axes[1].set_xlabel("平均请求设备差异率 (%)")
    axes[1].set_xticks([0,2,4,6,8])
    export(fig,"mapping_spread")

    t=pd.read_csv(HERE/"nominations.csv")
    g=t[(t["case"]=="four_mix_4")&(t.arm=="Cap2+Potential")]
    s=t[(t["case"]=="four_mix_4")&(t.seed_set==g.seed_set.iloc[0])]
    s=s.sort_values(["before_J","seed"]).drop_duplicates("mapping")
    fig,axes=plt.subplots(1,2,figsize=(6.5,2.9),layout="constrained",sharey=True)
    for ax,col,title,color in zip(axes,["before_J","predicted_after_J"],["调频前能耗 (J)","预测调频后能耗 (J)"],[BLUE,TEAL]):
        ax.scatter(s[col],s.accepted_after_J,s=34,color=color,edgecolors="white",linewidth=.5)
        ax.set_xlabel(title);ax.ticklabel_format(axis="both",style="plain",useOffset=False)
    axes[0].set_ylabel("实测调频后可接受能耗 (J)")
    export(fig,"potential")

if __name__=="__main__":main()
