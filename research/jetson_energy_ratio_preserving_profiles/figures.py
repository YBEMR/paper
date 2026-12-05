"""Vector figures for the source-ratio and admission decisions."""

import csv
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager
import numpy as np

HERE=Path(__file__).resolve().parent
PALETTE=("#334c67","#617d88","#a0523e","#828189")


def rows(name):
    with (HERE/name).open(newline="",encoding="utf-8") as f:
        return list(csv.DictReader(f))


def data(name):
    return json.loads((HERE/name).read_text(encoding="utf-8"))


def setup():
    for filename in ("times.ttf","simsun.ttc"):
        f=Path("C:/Windows/Fonts")/filename
        if f.exists():
            font_manager.fontManager.addfont(f)
    matplotlib.rcParams.update({"font.family":["Times New Roman","SimSun","DejaVu Serif"],"font.size":9.5,
         "axes.spines.top":False,"axes.spines.right":False,"axes.linewidth":.8,"grid.color":"#d4dce3",
         "grid.linewidth":.6,"axes.unicode_minus":False,"pdf.fonttype":42,"svg.fonttype":"none"})


def save(fig,name):
    for ext in ("svg","pdf"):
        f=HERE/f"{name}.{ext}"
        fig.savefig(f,bbox_inches="tight",pad_inches=.075,metadata={"Creator":"Matplotlib"})
        if ext=="svg":
            f.write_bytes(f.read_bytes().replace(b"\r\n",b"\n"))
    plt.close(fig)


def ratios(zh):
    reference=rows("profile_parameters.csv")
    fig,axs=plt.subplots(1,2,figsize=(7.45,2.75),sharey=True,layout="constrained")
    for index,(ax,mode) in enumerate(zip(axs,("MAXN","15W"))):
        profiles={name:[r for r in reference if r["mode"]==mode and r["profile"]==name and r["route"]=="gpu_anchor"]
                  for name in ("R0","E1")}
        base=profiles["R0"]
        x=np.arange(len(base))
        values=[float(r["source_gpu_to_dla"]) for r in base]
        corrected=[float(r["model_anchor_activity_gpu_to_dla"]) for r in base]
        ax.axhline(1,linestyle="--",color="#65707a",linewidth=.8,zorder=0)
        ax.scatter(x-.13,values,marker="o",facecolors="none",edgecolors=PALETTE[0],s=34,
                   label="源等效能量" if zh else "Source-equivalent energy",zorder=3)
        ax.scatter(x+.13,corrected,marker="^",color=PALETTE[1],s=33,label="R0",zorder=3)
        if profiles["E1"]:
            ax.scatter(x,[float(r["model_anchor_activity_gpu_to_dla"]) for r in profiles["E1"]],
                       marker="x",color=PALETTE[2],s=29,label="E1",zorder=3)
        ax.set_xticks(x,["ResNet50","MNetV2","R34-SSD","MNet-SSD","UNet"],rotation=24,ha="right")
        ax.set_title(f"({chr(97+index)}) {mode}",loc="left",fontsize=10)
        ax.grid(True,axis="y")
    axs[0].set_ylabel("GPU / DLA 参考能量比" if zh else "GPU / DLA reference-energy ratio")
    axs[0].set_ylim(.32,2.50)
    axs[0].legend(frameon=False,loc="upper right",fontsize=8.1)
    save(fig,"device_ratio_"+("zh" if zh else "en"))


def evidence(zh):
    d=data("DECISION.json")
    a=[x for x in data("robustness_summary.json")["cases"] if x["mechanism"]=="A"]
    fig,(one,two)=plt.subplots(1,2,figsize=(7.45,2.95),layout="constrained",width_ratios=[1.03,1.25])
    q=d["bound_envelopes"]
    x=np.arange(len(q))
    vals=np.array([100*r["headroom_max_fraction"] for r in q])
    med=np.array([100*r["headroom_median_fraction"] for r in q])
    one.bar(x,vals,width=.60,color=[PALETTE[0]]*4+[PALETTE[1]]*3)
    one.plot(x,med,"o",color="#252e36",markerfacecolor="white",markersize=4,
             label="工况中位数" if zh else "Case median")
    one.set_xticks(x,[r["profile"] for r in q])
    one.axvline(3.5,color="#c1c9cf",linewidth=.75)
    top=max(vals)*1.22
    one.text(1.5,top*.96,"MAXN",ha="center",va="top")
    one.text(5.,top*.96,"15 W",ha="center",va="top")
    one.set_ylim(0,top)
    one.set_ylabel("最大剩余节能空间上界（%）" if zh else "Upper bound on remaining savings (%)")
    one.legend(frameon=False,fontsize=8.3,loc="upper left",bbox_to_anchor=(0,.83))
    x=np.arange(len(a))
    y=[r["nominal_gain_J"] for r in a]
    t=[r["dla_stress_gain_J"] for r in a]
    two.bar(x-.17,y,.34,color=PALETTE[0],label="DLA 零反馈" if zh else "Zero DLA feedback")
    two.bar(x+.17,t,.34,color=PALETTE[2],label="DLA 温敏扰动" if zh else "DLA feedback probe")
    two.axhline(0,color="#64717a",linewidth=.75)
    two.set_xticks(x,["G-L","G-M","G-H","S-L","S-M","S-H"])
    two.set_ylabel("完整安全能耗的节省（J）" if zh else "Certified safe-energy saving (J)")
    two.legend(frameon=False,fontsize=8,loc="upper right")
    two.set_ylim(min(t)-.13,max(y)+.28)
    for ax,idx in ((one,"a"),(two,"b")):
        ax.set_title(f"({idx})",loc="left")
        ax.grid(True,axis="y",zorder=0)
        ax.set_axisbelow(True)
    save(fig,"thermal_decision_"+("zh" if zh else "en"))


if __name__=="__main__":
    setup()
    for chinese in (False,True):
        ratios(chinese)
        evidence(chinese)

