"""Regenerate independent panel and hot sweep figures from the archived tables only."""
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
S={r["group"]:r for r in table("summary")}
def finish(fig,name):
    fig.savefig(OUT/(name+".png"),dpi=230,bbox_inches="tight",pad_inches=.10,facecolor="white")
    plt.close(fig)
def style(ax,labels):
    ax.set_yticks(np.arange(len(labels)),labels)
    ax.set_ylim(len(labels)-.55,-.45)
    ax.tick_params(axis="y",length=0,pad=5)
    ax.set_axisbelow(True)
    ax.grid(axis="x",lw=.4,c="#d2d6db")
def val(key,field):return float(S[key][field])
blue="#436882";green="#307460"
groups=["fresh","hot","pooled","tight_19_25","scenes_3_8"]
labels=["常规 1,850 组","高温 750 组","合计 2,600 组","19～25 ms","3～8 个场景"]
fig,ax=plt.subplots(1,2,figsize=(9.6,4.2),gridspec_kw=dict(width_ratios=[1.35,1]))
fig.subplots_adjust(top=.79,bottom=.10,wspace=.39)
for a in ax:
    style(a,labels)
    a.axhline(2.5,color="#888e92",ls="--",lw=.65)
for j,(method,name,color,hatch) in enumerate([("Q_ms","QLDP",blue,"////"),("Full_ms","P-Full",green,"")]):
    yy=np.arange(5)+(j-.5)*.322
    v=[val(g,method) for g in groups]
    ax[0].barh(yy,v,.298,color=color,edgecolor="#253233",hatch=hatch,lw=.48,label=name)
    for y,s in zip(yy,v):ax[0].text(s+9,y,f"{s:.2f}",va="center",size=9.3)
ax[0].set_xlim(0,max(val(g,"Q_ms") for g in groups)*1.2)
fig.legend(loc="upper center",ncol=2,frameon=False)
ax[0].set_title("(a)  平均求解 CPU 时间（ms）")
unit=[val(g,"delta_mJ") for g in groups]
ax[1].barh(range(5),unit,.47,color="#96724a",edgecolor="#36332c",hatch="..",lw=.43)
for i,u in enumerate(unit):ax[1].text(u+max(unit)*.025,i,f"{u:.3f}",va="center",size=10)
ax[1].set_xlim(0,max(unit)*1.26)
ax[1].set_title("(b)  P-Full 相对 QLDP 的平均能耗差（mJ）")
finish(fig,"performance")
fig,axes=plt.subplots(1,2,figsize=(8.6,3.82))
fig.subplots_adjust(wspace=.33,top=.86,bottom=.18)
temps=[39,39.5,40,40.5,41];rates=[144,152,160]
from matplotlib.colors import LinearSegmentedColormap
for n,(ax,key,title,base) in enumerate(zip(axes,["Full_pct","saved_pct"],
    ["(a)  P-Full 求解率（%）","(b)  相对 QLDP 的 CPU 用时降幅（%）"],[blue,green])):
    tab=np.array([[val(f"hot_C{t}_rate{r}",key) for t in temps] for r in rates])
    scale=100 if n==0 else np.ceil(tab.max()/10)*10
    cm=LinearSegmentedColormap.from_list("thermal",["#f5f7f9",base])
    ax.imshow(tab,cmap=cm,vmin=0,vmax=scale,aspect="auto")
    for i in range(3):
        for j in range(5):
            v=tab[i,j]
            ax.text(j,i,format(v,".0f" if n==0 else ".1f"),va="center",ha="center",color="white" if v>.65*scale else "#15212c",size=11)
    ax.set_title(title)
    ax.set_xticks(range(5),[str(t) for t in temps])
    ax.set_yticks(range(3),rates)
    ax.set_xticks(np.arange(-.5,5,1),minor=True);ax.set_yticks(np.arange(-.5,3,1),minor=True)
    ax.grid(which="minor",color="white",lw=1.3)
    ax.tick_params(which="both",length=0)
    ax.set_xlabel("环境温度（℃）")
    ax.set_ylabel("负载（请求/s）")
    for s in ax.spines.values():s.set_visible(False)
finish(fig,"hot")
