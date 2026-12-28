"""Generate the two study figures from CSV. No solver, no recomputation of feasibility."""
import csv, os, tempfile
from pathlib import Path
import matplotlib as mpl
mpl.use("Agg")
from matplotlib import pyplot as plt, font_manager as fm
from matplotlib.patches import Patch
from fontTools.ttLib import TTFont
import numpy as np

folder=Path(__file__).resolve().parent
tables=Path(os.environ.get("TABLES",folder/"tables"))
images=Path(os.environ.get("IMAGES",folder))
images.mkdir(exist_ok=True,parents=True)
tmp=tempfile.TemporaryDirectory()
src=os.environ.get("CJK_FONT","/usr/share/fonts/opentype/noto/NotoSerifCJK-Regular.ttc")
face=Path(tmp.name)/"song.otf"
TTFont(src,fontNumber=2).save(face)
fm.fontManager.addfont(str(face))
mpl.rcParams.update({"font.family":["Liberation Serif",fm.FontProperties(fname=face).get_name()],
    "font.size":10.8,"axes.unicode_minus":False,"axes.spines.right":False,
    "axes.spines.top":False,"axes.linewidth":.62,"hatch.linewidth":.4,"axes.titlepad":10,
    "axes.titlesize":11.8,"xtick.major.width":.6,"ytick.major.width":.6})

def read(name):
    with (tables/(name+".csv")).open() as f:return list(csv.DictReader(f))
M=["QLDP","F-QLDP","C"]
G=["original","holdout","hot"]
labels=["原始 1850 组","独立 1850 组","高温 750 组"]
colors=["#436D8E","#A44439","#548065"]
edge="#293037"
hatches=["////",None,"..."]
key=[Patch(facecolor=c,hatch=h,edgecolor=edge,lw=.6,label=l) for c,h,l in zip(colors,hatches,M[:2]+["方案 C"])]
s=read("summary")
summary={(x["group"],x["method"]):x for x in s if x["axis"]=="all"}
cost={(x["group"],x["subset"]):x for x in read("costs")}
def groupplot(ax,values,title,fmt,maxv=None):
    y=np.arange(len(G))
    top=max(max(r) for r in values)
    for i in range(3):
        yy=y+(i-1)*.245
        v=values[i]
        ax.barh(yy,v,height=.22,color=colors[i],edgecolor=edge,lw=.44,hatch=hatches[i])
        for a,b in zip(v,yy):
            ax.text(a+top*.018,b,format(a,fmt),va="center",size=10.2)
    ax.set_yticks(y,labels)
    ax.set_ylim(len(G)-.52,-.52)
    ax.set_xlim(0,maxv or top*1.22)
    ax.grid(axis="x",lw=.4,color="#d2d8dc")
    ax.set_axisbelow(True)
    ax.tick_params(axis="y",length=0,pad=5)
    ax.set_title(title)
def nums(f):
    return [[float(summary[g,a][f]) for g in G] for a in M]
def save(fig,name):
    fig.savefig(images/(name+".png"),dpi=230,bbox_inches="tight",pad_inches=.06,facecolor="white")
    plt.close(fig)
fig,axes=plt.subplots(2,2,figsize=(9.4,6.4))
fig.subplots_adjust(left=.119,right=.98,wspace=.37,hspace=.42,top=.86,bottom=.058)
fig.legend(handles=key,loc="upper center",ncol=3,frameon=False,columnspacing=3)
groupplot(axes[0,0],nums("rate_pct"),"(a)  求解率（%）",".2f",110)
groupplot(axes[0,1],nums("common_J"),"(b)  三方共同成功集平均能耗（J）",".3f")
groupplot(axes[1,0],nums("cpu_ms"),"(c)  全部输入平均 CPU 时间（ms）",".1f")
groupplot(axes[1,1],[[float(cost[g,"shared_success"][k]) for g in G] for k in ("Q_ms","F_ms","C_ms")],"(d)  两个快速版本均成功时的平均 CPU 时间（ms）",".1f")
save(fig,"comparison")
fig,axes=plt.subplots(1,2,figsize=(9,3.55))
fig.subplots_adjust(left=.077,right=.983,wspace=.28,bottom=.17,top=.78)
fig.legend(handles=key,loc="upper center",ncol=3,frameon=False,columnspacing=3)
temp=[39,39.5,40,40.5,41]
data={(float(x["level"]),x["method"]):x for x in s if x["group"]=="hot" and x["axis"]=="temperature"}
for i,(ax,metric,title) in enumerate(zip(axes,["solved","cpu_ms"],["(a)  获得可行方案的组数（每档 150 组）","(b)  全部输入平均 CPU 时间（ms）"])):
    for j,a in enumerate(M):
        ax.bar(np.arange(5)+(j-1)*.26,[float(data[t,a][metric]) for t in temp],
               width=.245,color=colors[j],edgecolor=edge,lw=.48,hatch=hatches[j])
    ax.set_xticks(np.arange(5),temp)
    ax.set_title(title)
    ax.set_xlabel("环境温度（℃）")
    ax.set_axisbelow(True)
    ax.grid(axis="y",lw=.42,color="#d2d8dc")
    if i==0:ax.set_ylim(0,155)
save(fig,"hot")
