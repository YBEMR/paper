"""Plot reliable delivery and paired DP measurements from the sealed tables."""

import argparse
from pathlib import Path
from collections import defaultdict

import matplotlib
matplotlib.use("Agg")
from matplotlib import font_manager, pyplot as plt
from matplotlib.lines import Line2D
import numpy as np

from replay_pool import HERE, read_csv


GROUPS = (
    ("R025","R050","Base","R125"),
    ("L1","L3","L6","Base"),
    ("C025","C050","Base","C200","C500"),
    ("B000","B050","Base","B200"),
)
BASE_ALIAS = ("R100","L10","C100","B100")
COLORS = {"Full":"#285c89","Load-risk":"#b76533","Ref-DP":"#308175"}


def configure(chinese):
    for name in ("simsun.ttc","times.ttf"):
        path = Path("C:/Windows/Fonts")/name
        if path.exists():
            font_manager.fontManager.addfont(str(path))
    plt.rcParams.update({
        "font.family":["SimSun","Times New Roman","DejaVu Serif"] if chinese else
                      ["Times New Roman","DejaVu Serif"],
        "font.size":9,"axes.unicode_minus":False,"svg.fonttype":"none",
        "svg.hashsalt":"electrothermal-resume"
    })


def save(fig, root, name, lang):
    for ext in ("png","svg"):
        fig.savefig(root/f"{name}_{lang}.{ext}",dpi=320,metadata={"Date":None} if ext=="svg" else None)
    plt.close(fig)


def style(axis):
    axis.spines[["top","right"]].set_visible(False)
    axis.set_axisbelow(True)
    axis.grid(axis="y",alpha=.25,color="#8793a0")


def reliable(summary, output, lang):
    chinese = lang=="zh"
    index = {(r["model"],r["method"]):r for r in summary}
    if any(int(r["observed"])!=int(r["registered"]) for r in summary):
        return
    fig,axes = plt.subplots(2,2,figsize=(6.1,4.6),layout="constrained",sharey=True)
    names = ("整体散热","局部聚热","热容","温度功耗反馈") if chinese else (
        "Cooling strength","Local heat concentration","Heat capacity","Power feedback")
    for ax,models,label,alias,i in zip(axes.flat,GROUPS,names,BASE_ALIAS,range(4)):
        alt = "Ref-DP" if i==3 else "Load-risk"
        for arm,marker,off in (("Full","o",-.12),(alt,"s",.12)):
            for j,m in enumerate(models):
                y = int(index[m,arm]["reliable_flows"])
                ax.scatter(j+off,y,color=COLORS[arm],facecolors="none" if m=="Base" else COLORS[arm],
                           marker=marker,s=29,lw=1,zorder=3)
        ax.set_xticks(np.arange(len(models)),[alias if name=="Base" else name for name in models])
        ax.set_yticks(range(5),[f"{x}/4" for x in range(5)])
        ax.set_ylim(-.28,4.30)
        ax.set_title(label,loc="left",fontsize=10)
        style(ax)
    fig.supylabel("可靠安全任务流" if chinese else "Reliably safe task flows",fontsize=9)
    handles = [Line2D([],[],marker=m,color=c,linestyle="none",label=k)
               for (k,c),m in zip(COLORS.items(),("o","s","s"))]
    handles.append(Line2D([],[],marker="o",color="#6b7280",markerfacecolor="none",
                          linestyle="none",label="原参数历史结果" if chinese else "Historical baseline"))
    fig.legend(handles=handles,loc="outside upper center",ncols=4,frameon=False,fontsize=8)
    save(fig,output,"07_reliable_coverage",lang)


def dp_pairs(pairs,output,lang):
    chinese = lang=="zh"
    models = ["B000","B050","Base","B200"]
    flags = [("SAFE","SAFE"),("SAFE","HOT"),("HOT","SAFE"),("HOT","HOT")]
    colors = ("#287d70","#2d5c89","#bf7b4c","#737a88")
    labels = ("均安全","仅热感知安全","仅参考温度安全","均超温") if chinese else (
        "Both safe","Thermal only","Reference only","Both hot")
    fig,(left,right) = plt.subplots(1,2,figsize=(6.1,3.0),layout="constrained")
    xs = np.arange(4)
    bottom = np.zeros(4)
    for (a,b),color,label in zip(flags,colors,labels):
        ys = np.array([sum(r["model"]==m and (r["thermal_status"],r["reference_status"])==(a,b)
                           for r in pairs) for m in models])
        left.bar(xs,ys,bottom=bottom,color=color,width=.60,label=label)
        bottom += ys
    assert np.array_equal(bottom,np.full(4,4))
    by_case = defaultdict(list)
    for r in pairs:
        by_case[r["case"]].append(r)
    for (case,rows),color,marker in zip(sorted(by_case.items()),colors,"os^D"):
        index = {r["model"]:r for r in rows}
        right.plot(xs,[1000*float(index[m]["thermal_minus_reference_full_J"]) for m in models],
                   marker=marker,color=color,label=case,lw=1.25)
    right.axhline(0,color="#333a43",lw=.8,linestyle="--")
    right.set_ylabel("完整能耗差（mJ）" if chinese else "Full energy difference (mJ)")
    left.set_ylabel("同起点配对数" if chinese else "Matched starts")
    left.set_yticks(range(5),[f"{x}/4" for x in range(5)])
    for axis in (left,right):
        axis.set_xticks(xs,["B000","B050","B100","B200"])
        style(axis)
    left.legend(loc="upper left",bbox_to_anchor=(0,1.34),frameon=False,ncols=2,fontsize=8)
    right.legend(loc="upper left",bbox_to_anchor=(0,1.34),frameon=False,ncols=2,fontsize=8)
    save(fig,output,"08_matched_feedback_dp",lang)


if __name__=="__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--summary",type=Path,required=True)
    cli.add_argument("--output",type=Path,required=True)
    args = cli.parse_args()
    args.output.mkdir(parents=True,exist_ok=True)
    pairs = read_csv(HERE/"results/native_dp_pairs.csv")
    data = read_csv(args.summary)
    for lang in ("zh","en"):
        configure(lang=="zh")
        reliable(data,args.output,lang)
        dp_pairs(pairs,args.output,lang)
