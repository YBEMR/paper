"""Render the main-run comparison from the audited aggregate and paired rows."""
from pathlib import Path
import csv, math, os, sys
from statistics import mean
import matplotlib
matplotlib.use("Agg")
from matplotlib import pyplot as plt, font_manager as fm
from matplotlib.ticker import NullLocator

names=["Bridge","Zhou","Li","CAuWS","Yao-GE"]
cn=fm.FontProperties(fname=os.getenv("X1_CJK_FONT","/usr/share/fonts/opentype/noto/NotoSerifCJK-Regular.ttc"))
plt.rcParams.update({"font.family":"Liberation Serif","font.size":10,"axes.linewidth":.65,
    "svg.fonttype":"path","svg.hashsalt":"X1-core-250","hatch.linewidth":.45})
def main(path):
    def get(f):
        with (path/"tables"/(f+".csv")).open(encoding="utf8",newline="")as stream:
            return list(csv.DictReader(stream))
    pairs=get("paired")
    common=[x for x in pairs if x["all_five"]=="1"]
    comp={a["arm"]:a for a in get("comparison")if a["group"]=="all"}
    intersection={a["arm"]:a for a in get("intersection")if a["group"]=="all"}
    assert len(comp)==len(intersection)==5 and common
    solved=[float(comp[n]["rate_pct"]) for n in names]
    energy=[float(intersection[n]["other_mean_J"]) for n in names]
    cpu=[float(comp[n]["cpu_mean_s"]) for n in names]
    for i,n in enumerate(names):
        assert math.isclose(energy[i],mean(float(x[n+"_J"])for x in common))
        assert math.isclose(solved[i],100*sum(r[n]=="ok" for r in pairs)/len(pairs))
        assert math.isclose(cpu[i],mean(float(x[n+"_cpu_s"])for x in pairs))
    fig,axes=plt.subplots(1,3,figsize=(7.48,2.65),gridspec_kw=dict(width_ratios=[1,1,1.05]))
    fig.subplots_adjust(left=.116,right=.981,top=.825,bottom=.19,wspace=.22)
    titles=["求解率（%）","平均整机能耗（J）","平均求解 CPU 时间（s）"]
    subtitles=[f"全部 {len(pairs)} 条输入",f"五方共同解 {len(common)} 条","含失败，对数坐标"]
    weights=["#1b516b"]+["#a9b7c3"]*4
    for k,(ax,title,sub,values) in enumerate(zip(axes,titles,subtitles,[solved,energy,cpu])):
        ax.text(.5,1.18,title,ha="center",va="center",transform=ax.transAxes,fontproperties=cn,fontsize=10)
        ax.text(.5,1.041,sub,ha="center",va="bottom",transform=ax.transAxes,fontproperties=cn,fontsize=8.6,color="#404040")
        ax.set_ylim(4.55,-.55)
        ax.set_yticks(range(5),labels=names if k==0 else [""]*5)
        ax.tick_params(axis="y",length=0,pad=5)
        ax.tick_params(axis="x",width=.6,length=3,pad=3,labelsize=9)
        ax.spines[["top","right"]].set_visible(False)
        ax.set_axisbelow(True)
        ax.grid(axis="x",lw=.45,color="#d2d7da")
        if k<2:
            bars=ax.barh(range(5),values,.53,color=weights,edgecolor="#23333d",linewidth=.5)
            bars[0].set_hatch("////")
            if k==0:
                ax.set_xticks([0,25,50,75,100])
                ax.set_xlim(0,101)
            else:
                step=max(1,math.ceil(max(values)/4/5)*5)
                if step*4<max(values)*1.20:step+=5
                ax.set_xticks([0,step,2*step,3*step,4*step])
                ax.set_xlim(0,max(step*4.05,max(values)*1.28))
            for i,x in enumerate(values):
                ax.annotate(f"{x:.2f}",(x,i),xytext=(3,0),textcoords="offset points",va="center",fontsize=9)
        else:
            ax.set_xscale("log")
            ax.set_xlim(.1,320)
            ax.set_xticks([.1,1,10,100],["0.1","1","10","100"])
            ax.xaxis.set_minor_locator(NullLocator())
            for i,x in enumerate(cpu):
                assert .11<x<220
                ax.plot(x,i,marker="D"if not i else "o",ms=5.3,color=weights[i],
                        markeredgecolor="#23333d",markeredgewidth=.6)
                align="left"if x<15 else "right"
                delta=6 if align=="left"else -6
                ax.annotate(f"{x:.3f}",(x,i),xytext=(delta,0),textcoords="offset points",va="center",ha=align,fontsize=9)
    fig.savefig(path/"comparison.svg",metadata={"Date":None})
    svg=path/"comparison.svg"
    svg.write_text("".join(line.rstrip()+"\n" for line in svg.read_text(encoding="utf8").splitlines()),encoding="utf8")
    if "--preview"in sys.argv:fig.savefig(path.parent/"core250_preview.png",dpi=190)
    plt.close(fig)
if __name__=="__main__":main(Path(__file__).resolve().parent)
