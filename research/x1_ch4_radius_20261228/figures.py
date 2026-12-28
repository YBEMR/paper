"""Regenerate the comparison figures from the archived tables only."""
import csv,os,tempfile
from pathlib import Path
import matplotlib as mpl
mpl.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager as fm
from matplotlib.patches import Patch
from fontTools.ttLib import TTFont
import numpy as np
D=Path(__file__).resolve().parent
T=Path(os.getenv("TABLES",D/"tables"))
OUT=Path(os.getenv("IMAGES",D))
OUT.mkdir(exist_ok=True,parents=True)
def table(name):
    with (T/(name+".csv")).open() as f:return list(csv.DictReader(f))
tmp=tempfile.TemporaryDirectory()
face=Path(tmp.name)/"song.otf"
TTFont(os.environ.get("CJK_FONT","/usr/share/fonts/opentype/noto/NotoSerifCJK-Regular.ttc"),fontNumber=2).save(face)
fm.fontManager.addfont(str(face))
mpl.rcParams.update({"font.family":["Liberation Serif",fm.FontProperties(fname=face).get_name()],
    "font.size":10.6,"axes.unicode_minus":False,"axes.spines.right":False,
    "axes.spines.top":False,"axes.linewidth":.62,"hatch.linewidth":.45,"axes.titlepad":10,
    "axes.titlesize":11.6,"xtick.major.width":.6,"ytick.major.width":.6})
S={(r["group"],r["method"]):r for r in table("summary")}
A=["QLDP","P1","P2","P3","P4","Full"]
labs=["QLDP","±1 档","±2 档","±3 档","±4 档","全频率"]
colors=["#60778A","#B86A4F","#947C54","#60718F","#49768D","#246B59"]
patterns=["////","\\\\","xx","..","//",""]
def finish(fig,name):
    fig.savefig(OUT/(name+".png"),dpi=235,bbox_inches="tight",pad_inches=.12,facecolor="white")
    plt.close(fig)
def style(ax):
    ax.set_axisbelow(True)
    ax.grid(axis="x",lw=.38,color="#d4d8dc")
    ax.tick_params(axis="y",length=0,pad=5)

def bars(ax,title,values,marks,start=0,cap=1.23):
    top=max(values)
    for i,(v,s) in enumerate(zip(values,marks),start):
        ax.barh(i,v,.63,color=colors[i],edgecolor="#252729",lw=.5,hatch=patterns[i])
        ax.text(v+top*.024,i,s,va="center",fontsize=10)
    ax.set_xlim(0,top*cap)
    ax.set_ylim(5.55,start-.55)
    ax.set_yticks(range(start,6),labs[start:])
    ax.set_title(title)
    style(ax)

def values(key,group="pooled"):
    return [float(S[group,a][key]) for a in A]

fig,ax=plt.subplots(2,2,figsize=(9.3,6.28))
fig.subplots_adjust(wspace=.35,hspace=.43)
v=values("cpu_ms")
bars(ax[0,0],"(a)  平均求解 CPU 时间（ms）",v,[f"{x:.2f}" for x in v])
v=values("saved_vs_Q_pct")[1:]
bars(ax[0,1],"(b)  相对 QLDP 的平均用时降幅（%）",v,[f"{x:.2f}" for x in v],1,1.21)
E=values("mean_J")
v=[1000*(x-E[0]) for x in E[1:]]
bars(ax[1,0],"(c)  相对 QLDP 的平均能耗差（mJ）",v,[f"{x:.2f}" for x in v],1,1.25)
v=values("over1")[1:]
bars(ax[1,1],"(d)  相对 QLDP 能耗增幅超过 1% 的组数",v,[str(int(x)) for x in v],1,1.2)
finish(fig,"performance")

fig,axes=plt.subplots(1,2,figsize=(9.6,3.6))
fig.subplots_adjust(top=.85,wspace=.33,bottom=.16)
ax=axes[0]
labels=["原始批","独立批","高温批","19～25 ms","3～8 个场景"]
groups=["original","holdout","hot","short_19_25","scenes_3_8"]
v=[values("saved_vs_Q_pct",g)[-1] for g in groups]
style(ax)
for i,x in enumerate(v):
    ax.barh(i,x,.55,color=colors[-1],edgecolor="#252729",lw=.5,hatch=("" if i<3 else "///"))
    ax.text(x+max(v)*.025,i,f"{x:.2f}",ha="left",va="center",size=10)
ax.set_yticks(range(5),labels)
ax.set_ylim(4.53,-.54)
ax.set_xlim(0,max(v)*1.2)
ax.axhline(2.5,color="#888888",lw=.6,ls="--")
ax.set_title("(a)  全频率版相对 QLDP 的用时降幅（%）")
ax=axes[1]
ts=[19,21,23,25]
x=np.arange(len(ts))
for j,idx in enumerate([2,3,4,5]):
    v=[values("over1","deadline_ms_"+str(t))[idx] for t in ts]
    xx=x+(j-1.5)*.215
    ax.bar(xx,v,width=.202,color=colors[idx],edgecolor="#222729",lw=.42,hatch=patterns[idx],label=labs[idx])
    for p,u in zip(xx,v):ax.text(p,u+.45,str(int(u)),ha="center",va="bottom",size=9)
ax.set_xticks(x,ts)
ax.set_axisbelow(True)
ax.grid(axis="y",lw=.38,color="#d4d8dc")
ax.set_title("(b)  相对 QLDP 能耗增幅超过 1% 的组数")
ax.set_xlabel("截止时间（ms）")
ax.set_ylim(0,max(max(values("over1","deadline_ms_"+str(t))[2:]) for t in ts)*1.32+1)
ax.legend(loc="upper center",ncol=4,frameon=False,fontsize=9,columnspacing=.8,handlelength=1.25,handletextpad=.35)
from matplotlib.ticker import MaxNLocator
ax.yaxis.set_major_locator(MaxNLocator(integer=True))
finish(fig,"conditions")
