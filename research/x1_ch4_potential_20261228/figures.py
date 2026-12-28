"""Generate both figures from the archived tables only."""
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
colors=["#426887","#968A70","#B85B46","#387766"]
hatches=["////","xx","","..."]
methods=["QLDP","F-QLDP","C","P"]
names=["QLDP","F-QLDP","方案 C","预估筛选 P"]
key=[Patch(label=l,facecolor=c,hatch=h,edgecolor="#252729",lw=.55) for l,c,h in zip(names,colors,hatches)]
groups=["original","holdout","hot","pooled"]
labs=["原始批","独立批","高温批","合计"]
S={(r["group"],r["method"]):r for r in table("summary")}
def finish(fig,n):
    fig.savefig(OUT/(n+".png"),dpi=230,bbox_inches="tight",pad_inches=.1,facecolor="white")
    plt.close(fig)
def panel(ax,title,metric,fmt):
    yy=np.arange(4)
    v=np.array([[float(S[g,a][metric]) for g in groups] for a in methods])
    top=v.max()
    for i in range(4):
        y=yy+(i-1.5)*.20
        ax.barh(y,v[i],height=.18,color=colors[i],hatch=hatches[i],edgecolor="#292c30",lw=.44)
        for x,b in zip(v[i],y):
            ax.text(x+top*.02,b,format(x,fmt),va="center",size=9)
    ax.set_yticks(yy,labs)
    ax.set_ylim(3.54,-.54)
    ax.set_xlim(0,top*1.205)
    ax.set_title(title)
    ax.set_axisbelow(True)
    ax.tick_params(axis="y",length=0,pad=4)
    ax.grid(axis="x",lw=.35,color="#d5dadd")
fig,ax=plt.subplots(2,2,figsize=(9.05,7.4))
fig.subplots_adjust(left=.09,right=.99,top=.89,bottom=.056,wspace=.26,hspace=.37)
fig.legend(handles=key,loc="upper center",ncol=4,frameon=False)
panel(ax[0,0],"(a)  求解率（%）","rate_pct",".2f")
panel(ax[0,1],"(b)  全部输入平均 CPU 时间（ms）","cpu_ms",".2f")
panel(ax[1,0],"(c)  相对 QLDP 的平均能耗增幅（%）","gap_pct",".3f")
panel(ax[1,1],"(d)  相对 QLDP 能耗增幅超过 1% 的组数","over1",".0f")
finish(fig,"performance")

G={r["group"]:r for r in table("recovery")}
fig,ax=plt.subplots(1,2,figsize=(9.45,3.75))
fig.subplots_adjust(left=.078,right=.99,top=.81,bottom=.19,wspace=.29)
x=np.arange(4)
for j,(k,label,co,h) in enumerate([("net_saved_J","筛选挽回的能耗","#387766","..."),
                     ("remaining_vs_local4_J","未选中最佳映射的代价","#C26C43",""),
                     ("local4_minus_Q_J","四条均调频后仍有的差距","#7289a8","///")]):
    if j==0:base=np.zeros(4)
    y=np.array([float(G[g][k])*1000 for g in groups])
    ax[0].bar(x,y,.6,bottom=base,label=label,color=co,edgecolor="#303338",hatch=h,lw=.5)
    base+=y
for i,v in enumerate(base):
    ax[0].text(i,v+.7,f"{v:.1f}",ha="center",size=10.4)
ax[0].set_ylim(0,max(base)*1.18)
ax[0].set_title("(a)  方案 C 相对 QLDP 的平均能耗差（mJ）")
ax[0].set_xticks(x,labs)
ax[0].legend(loc="lower left",bbox_to_anchor=(-.11,1.17),ncol=3,frameon=False,columnspacing=1.6)
R=[r for r in table('by_deadline') if r['group']=="pooled" and r["deadline_ms"]!='all']
xx=np.arange(len(R))
for i,k in enumerate(["C_over1","P_over1"]):
    xx0=xx+(i-.5)*.355; y=[int(r[k]) for r in R]
    ax[1].bar(xx0,y,width=.345,color=colors[i+2],hatch=hatches[i+2],edgecolor="#292c30",lw=.5)
    for b,v in zip(xx0,y):
        ax[1].text(b,v+.9,str(v),size=9.7,ha='center')
ax[1].set_title("(b)  能耗增幅超过 1% 的组数")
ax[1].set_xticks(xx,[r["deadline_ms"] for r in R])
ax[1].set_xlabel("截止时间（ms）")
ax[1].set_ylim(0,max(1.,max(int(r['C_over1']) for r in R))*1.19)
ax[1].legend(handles=key[2:],loc="lower right",bbox_to_anchor=(1.02,1.17),ncol=2,frameon=False)
for a in ax:
    a.grid(axis="y",lw=.4,color="#d5dadd")
    a.set_axisbelow(True)
finish(fig,"recovery")
