"""Draw bilingual figures for the frozen five-source family."""
import csv
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from plot import style, log_ticks
from thermal import HERE

COLORS = ("#1D6D91", "#286C51", "#A34D34")
ORDER = ("gpu_hot", "symmetric", "dla_hot")
DESIGN = "#236D92"
STILL = "#A85435"
SLATE = "#43536A"


def table(filename):
    with (HERE/filename).open(encoding="utf-8",newline="") as src:
        return list(csv.DictReader(src))


def select(rows, **fields):
    return [r for r in rows if all(r[k]==str(v) for k,v in fields.items())]


def dynamics(label):
    unit = table("five_unit.csv")
    shifts = table("five_transfer.csv")
    fig, (a,b) = plt.subplots(1,2,figsize=(7.7,3.3),layout="constrained")
    for key,name,color,ls in (("P1","P1",SLATE,"--"),
                             ("symmetric_A","Xavier A",DESIGN,"-"),
                             ("symmetric_B","Xavier B",STILL,"-")):
        r = select(unit,model=key,source=1)
        a.semilogx([float(x["second"]) for x in r],[float(x["GPU_K"]) for x in r],
                   color=color,linestyle=ls,label=name)
    for i,(key, title) in enumerate(zip(ORDER,[label("GPU 聚热","GPU concentrated"),
                                                label("对称","Symmetric"),
                                                label("DLA 聚热","DLA concentrated")])):
        r = [x for x in select(shifts,model=key+"_B",**{"from":1,"to":2}) if x["second"]]
        b.semilogx([float(x["second"]) for x in r],
                   [-float(x["hot_delta_K"]) for x in r],
                   color=COLORS[i],linestyle=("-","--","-.")[i],label=title)
    b.axhline(0,color="#6D6D6D",linewidth=.7)
    for ax in (a,b):
        log_ticks(ax)
        ax.set(xlim=(.05,600),xlabel=label("时间（s）","Time (s)"))
        ax.grid(axis="y",color="#E5E5E5",linewidth=.6)
    a.legend(loc="upper left",fontsize=8)
    b.legend(loc="center right",bbox_to_anchor=(1,.70),fontsize=8)
    a.set(ylabel=label("GPU 温升（K）","GPU temperature rise (K)"),
          title=label("(a) GPU 增加 1 W","(a) 1 W GPU heat step"))
    b.set(ylabel=label("最热节点温降（K）","Hottest-node cooling (K)"),
          title=label("(b) 1 W 从 GPU 转到 DLA","(b) 1 W transferred from GPU to DLA"))
    return fig


def long_history(label):
    from matplotlib.lines import Line2D
    rows = table("xavier_long_replay.csv")
    fig, axes = plt.subplots(1,2,figsize=(7.7,3.45),sharey=True,layout="constrained")
    names = [label("GPU 聚热","GPU concentrated"),label("对称","Symmetric"),
             label("DLA 聚热","DLA concentrated")]
    for ax,boundary in zip(axes,("A","B")):
        for variant,color in zip(ORDER,COLORS):
            for entry,ls in (("carry","-"),("reset","--")):
                r = select(rows,model=variant+"_"+boundary,entry=entry)
                ax.plot([float(x["second"]) for x in r],[float(x["hot_hi_C"]) for x in r],
                        color=color,linestyle=ls,linewidth=1.05)
        ax.axhline(80,color="#454545",linestyle=":",linewidth=.8)
        ax.set(xlim=(0,600),xlabel=label("持续重载时间（s）","Sustained heavy-load time (s)"),
               title=label("(a) 官方设计边界 A","(a) Design reference A") if boundary=="A"
               else label("(b) CAuWS 相容边界 B","(b) CAuWS-compatible B"))
        ax.grid(axis="y",color="#E5E5E5",linewidth=.6)
    axes[0].set(ylabel=label("结区峰温上界（°C）","Junction peak upper bound (°C)"))
    axes[0].legend(handles=[Line2D([0],[0],color=c,label=n) for c,n in zip(COLORS,names)],
                   loc="center right",fontsize=8)
    axes[1].legend(handles=[Line2D([0],[0],color=SLATE,linestyle=ls,label=n) for ls,n in
                  (("-",label("继承","Inherited")),("--",label("重置","Reset")),
                   (":",label("80°C 应用预算","80°C application budget")))],loc="lower right",fontsize=8)
    return fig


def main():
    out = HERE/"figures"
    out.mkdir(exist_ok=True)
    for lang in ("zh","en"):
        style(lang)
        def label(z,e):
            return z if lang=="zh" else e
        for name,make in (("five_dynamics",dynamics),("five_history_safety",long_history)):
            fig=make(label)
            path=out/f"{name}_{lang}.svg"
            fig.savefig(path,metadata={"Date":None})
            path.write_text("\n".join(line.rstrip() for line in path.read_text(encoding="utf-8").splitlines())
                            +"\n",encoding="utf-8",newline="\n")
            if sys.argv[1:]==["--preview"]:
                fig.savefig(HERE.parents[2]/"Xavier_reference_previews"/f"{name}_{lang}.png",dpi=220)
            plt.close(fig)


if __name__ == "__main__":
    main()
