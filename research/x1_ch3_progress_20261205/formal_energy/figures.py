"""Paper-size vector PDFs and 300 dpi previews from the published CSVs."""
import csv
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager
import numpy as np
ROOT=Path(__file__).resolve().parent
PDF=ROOT.parents[1]/"latex"/"figures"/"x1_ch3_formal_energy"
PDF.mkdir(parents=True,exist_ok=True)
cn=next((p for p in ["SimSun","Noto Serif CJK SC","Microsoft YaHei"]
         if p in {f.name for f in font_manager.fontManager.ttflist}),None)
if not cn:raise RuntimeError("Install SimSun or Noto Serif CJK SC for Chinese figures")
plt.rcParams.update({"font.family":["Times New Roman",cn],"font.size":9.5,
                     "pdf.fonttype":42,"axes.unicode_minus":False,"axes.spines.top":False,"axes.spines.right":False})
def read(name):
    with (ROOT/name).open(encoding="utf8",newline="") as f:return list(csv.DictReader(f))
def save(fig,name):
    fig.savefig(PDF/(name+".pdf"),bbox_inches="tight",pad_inches=.045)
    fig.savefig(ROOT/(name+".png"),dpi=300,bbox_inches="tight",pad_inches=.045)
    plt.close(fig)
def main():
    data=read("flows.csv");pairs=read("paired.csv")
    prop={r["case"]:r for r in data if r["arm"]=="Proposed"}
    fig,axes=plt.subplots(1,2,figsize=(6.5,2.75),layout="constrained",sharey=True)
    imgs=[np.array([[float(prop["P"+i+j+h]["energy_J"]) for j in "LMH"] for i in "LMH"]) for h in "IW"]
    low,high=np.min(imgs),np.max(imgs)
    for ax,img,title in zip(axes,imgs,["空闲稳态入口","周期热历史入口"]):
        im=ax.imshow(img,vmin=low,vmax=high,cmap="Blues",aspect="auto")
        for (a,b),v in np.ndenumerate(img):
            ax.text(b,a,f"{v:.2f}",ha="center",va="center",color="white" if (v-low)/(high-low)>.62 else "#0f2536")
        ax.set(xticks=[0,1,2],xticklabels=[80,120,160],yticks=[0,1,2],yticklabels=[80,120,160],
               xlabel="第二场景负载（请求/s）",title=title)
    axes[0].set_ylabel("第一场景负载（请求/s）")
    fig.colorbar(im,ax=axes,label="完整系统能耗（J）",shrink=.91)
    save(fig,"load_energy")
    fig,axes=plt.subplots(3,1,figsize=(6.65,7.15),layout="constrained")
    families=[("D",["25","30","35","40"],["25","30","35","40"],"相对期限（ms）"),
              ("T",list("01234"),["空闲","350","280","260","235*"],"入口历史（空闲或周期 ms）"),
              ("S",list("01234"),["P0-S-E0","P1-S-E0","P1-D2-E0","P1-D2-EA","P1-D2-EB"],"电热参数组合")]
    for ax,(s,values,labels,xlabel) in zip(axes,families):
        for i,title in [(1,"90→140 请求/s"),(2,"150→100 请求/s")]:
            ys=[float(prop[s+str(i)+"_"+z]["energy_J"] or "nan") for z in values]
            ax.plot(range(len(ys)),ys,ls=["-","--"][i-1],marker=["o","s"][i-1],color=["#28536d","#8a5138"][i-1],
                    markerfacecolor="white",ms=4.5,lw=1.2,label=title)
        ax.set(xticks=range(len(labels)),xticklabels=labels,ylabel="完整系统能耗（J）",xlabel=xlabel)
        ax.set_xlim(-.17,len(labels)-.83)
        if s=="T":ax.text(4,.45,"入口超温",ha="center",va="center",rotation=90,transform=ax.get_xaxis_transform(),color=".35")
        ax.grid(axis="y",alpha=.22)
        ax.legend(frameon=False,ncol=2,loc="lower left",bbox_to_anchor=(0,.98))
    save(fig,"condition_energy")
    fig,axes=plt.subplots(2,1,figsize=(6.65,4.9),layout="constrained")
    for ax,groups,labels in zip(axes,[["Zhou-based","Li-based"],["CAuWS-based","Niknafs-based","CAuWS+joint","Niknafs+joint","Proposed-no-joint","Reference-rank","Reference-objective"]],
            [["Zhou","Li"],["CAuWS","Niknafs","CAuWS\n+联合","Niknafs\n+联合","去联合\n优化","参考\n排序","参考\n调频目标"]]):
        for i,g in enumerate(groups):
            rows=sorted([z for z in pairs if z["suite"]=="primary" and z["baseline"]==g and z["saving_pct"]],key=lambda r:r["case"])
            for suffix,marker,color in [("I","o","#28536d"),("W","x","#97583e")]:
                vals=[float(z["saving_pct"]) for z in rows if z["case"].endswith(suffix)]
                jitter=np.linspace(-.19,-.025,len(vals)) if suffix=="I" else np.linspace(.025,.19,len(vals))
                ax.scatter(i+jitter,vals,marker=marker,s=18,color=color,linewidths=.8,alpha=.8,
                           label=("空闲入口" if suffix=="I" else "周期热历史") if i==0 else None)
        ax.set(xticks=range(len(groups)),xticklabels=labels,ylabel="相对节能率（%）")
        ax.set_xlim(-.55,len(groups)-.45);ax.axhline(0,lw=.7,color=".45")
        ax.grid(axis="y",alpha=.22)
    axes[0].legend(ncol=2,frameon=False,loc="lower left",bbox_to_anchor=(0,.98))
    save(fig,"paired_contributions")
if __name__=="__main__":main()
