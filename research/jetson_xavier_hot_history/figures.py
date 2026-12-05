"""Bilingual vector and print-resolution figures from the archived certificates."""
import csv

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D

from common import HERE, read

ORDER=("gpu_hot","symmetric","dla_hot")
COLORS=("#23658B","#337459","#A65335")


def configure(lang):
    plt.rcParams.update({"font.family":["SimSun","Microsoft YaHei","DejaVu Sans"] if lang=="zh"
                         else ["Times New Roman","DejaVu Serif"],"font.size":10,
                         "svg.fonttype":"none","svg.hashsalt":"xavier-hot-history",
                         "axes.spines.top":False,"axes.spines.right":False,
                         "axes.linewidth":.8,"legend.frameon":False,"axes.unicode_minus":False})


def styles(l):
    names=[l("GPU 聚热","GPU concentrated"),l("对称","Symmetric"),l("DLA 聚热","DLA concentrated")]
    return dict(zip(ORDER,names))


def frontier(l):
    with (HERE/"periodic_menu.csv").open(encoding="utf-8") as f:
        rows=list(csv.DictReader(f))
    fig,axs=plt.subplots(2,3,figsize=(9.1,5.05),layout="constrained",sharex=True,sharey="row")
    names=styles(l)
    for i,boundary in enumerate(("A","B")):
        for j,(name,ax) in enumerate(zip(ORDER,axs[i])):
            z=[r for r in rows if r["model"]==name+"_"+boundary and r["energy_J"]]
            for status,marker in (("safe","o"),("hot","x"),("unresolved","^")):
                data=[r for r in z if r["status"]==status]
                ax.scatter([float(r["energy_J"]) for r in data],[float(r["hot_hi_C"]) for r in data],
                           s=24,c=COLORS[j],marker=marker,linewidths=.9)
            data=sorted([(float(r["energy_J"]),float(r["hot_hi_C"])) for r in z if r["frontier"]=="True"])
            if data:
                ax.plot(*zip(*data),color="#262D32",linestyle="--",linewidth=.9,marker="D",
                        markerfacecolor="none",markeredgewidth=1.,markersize=7.5,zorder=5)
            if boundary=="B":
                ax.axhline(80,color="#5C5753",linestyle=":",linewidth=.75)
            ax.set_title(f"{boundary} · {names[name]}",fontsize=10)
            ax.grid(axis="y",color="#E5E5E5",linewidth=.6)
    axs[0,0].legend(handles=[
         Line2D([0],[0],color="#49545C",marker="o",linestyle="none",label=l("安全","Safe")),
         Line2D([0],[0],color="#49545C",marker="x",linestyle="none",label=l("超温","Hot")),
         Line2D([0],[0],color="#262D32",linestyle="none",marker="D",markerfacecolor="none",
                label=l("非支配点","Nondominated"))],
         loc="upper left",fontsize=8,ncol=1)
    fig.supxlabel(l("完整系统周期能耗（J/周期）","Complete-system energy (J/cycle)"))
    fig.supylabel(l("周期结区峰温上界（°C）","Periodic junction peak upper bound (°C)"))
    return fig


def heavy(l):
    rows=read("physical_curves.json.gz")
    fig,axs=plt.subplots(1,3,figsize=(9.1,2.95),layout="constrained",sharey=True)
    names=styles(l)
    for name,color,ax in zip(ORDER,COLORS,axs):
        for route,style in (("balanced_high","-"),("minimum_reference","--")):
            z=[r for r in rows if r["model"]==name+"_B" and r["action"]==route]
            ax.plot([r["period"] for r in z],[max(r["high_C"][:5]) for r in z],
                    linestyle=style,color=color,linewidth=1.15)
        ax.set(xlim=(0,600),title=names[name])
        ax.grid(axis="y",color="#E5E5E5",linewidth=.6)
        ax.axhline(80,color="#515151",linestyle=":",linewidth=.8)
    axs[0].legend(handles=[
        Line2D([0],[0],c="#49545C",label=l("高频均衡配额","Balanced high-clock")),
        Line2D([0],[0],c="#49545C",linestyle="--",label=l("最低参考能耗配额","Min. reference energy")),
        Line2D([0],[0],c="#49545C",linestyle=":",label=l("80°C 应用预算","80°C application budget"))],
        loc="lower right",fontsize=8)
    fig.supxlabel(l("持续重载时间（s）","Sustained heavy-load time (s)"))
    fig.supylabel(l("结区峰温上界（°C）","Junction peak upper bound (°C)"))
    return fig


def main():
    folder=HERE/"figures"
    folder.mkdir(exist_ok=True)
    for lang in ("zh","en"):
        configure(lang)
        l=lambda z,e:z if lang=="zh" else e
        for name,func in (("periodic_frontier",frontier),("ordinary_energy_replay",heavy)):
            fig=func(l)
            fig.savefig(folder/f"{name}_{lang}.png",dpi=300)
            path=folder/f"{name}_{lang}.svg"
            fig.savefig(path,metadata={"Date":None})
            path.write_text("\n".join(x.rstrip() for x in path.read_text(encoding="utf8").splitlines())+
                            "\n",encoding="utf8",newline="\n")
            plt.close(fig)


if __name__=="__main__":
    main()
