"""Bilingual vector figures for source diagnostics and formal checkpoints."""

import csv
import json
from pathlib import Path
from statistics import median

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager
import numpy as np

HERE=Path(__file__).resolve().parent
METHODS=("Ref-Search","Energy-Search","Energy-Repair","Thermal-Search")
COLORS=("#5d6872","#374f73","#55837f","#9b573c")
MARKERS=("x","s","^","o")
SLICES=(1,5,10,30,60)


def data(name):
    return json.loads((HERE/name).read_text(encoding="utf-8"))


def table(name):
    with (HERE/name).open(encoding="utf-8",newline="") as handle:
        return list(csv.DictReader(handle))


def style():
    for f in ("times.ttf","simsun.ttc"):
        path=Path("C:/Windows/Fonts")/f
        if path.exists():
            font_manager.fontManager.addfont(path)
    matplotlib.rcParams.update({
        "font.family": ["Times New Roman","SimSun","DejaVu Serif"],
        "font.size":10,"axes.spines.right":False,"axes.spines.top":False,
        "axes.linewidth":.8,"axes.labelpad":6,"axes.titlepad":8,"axes.unicode_minus":False,
        "grid.color":"#d7dde2","grid.linewidth":.55,
        "pdf.fonttype":42,"svg.fonttype":"none",
    })


def save(fig,name):
    for ext in ("pdf","svg"):
        file=HERE/f"{name}.{ext}"
        fig.savefig(file,bbox_inches="tight",pad_inches=.08,
                    metadata={"Creator":"Matplotlib"})
        if ext=="svg":
            file.write_bytes(file.read_bytes().replace(b"\r\n",b"\n"))
    plt.close(fig)


def source_fig(zh):
    fig,(a,b)=plt.subplots(1,2,figsize=(7.4,2.85),layout="constrained")
    items=table("tx2_rankings.csv")
    for rail,color,marker,label in (("p_all",COLORS[1],"o","板级" if zh else "Board input"),
                                   ("p_gpu",COLORS[2],"^","GPU 电源轨" if zh else "GPU rail")):
        selected=[r for r in items if r["rail"]==rail and r["changed"]=="1"]
        a.scatter([100*float(r["cold_regret_fraction"]) for r in selected],
                  [100*float(r["hot_regret_fraction"]) for r in selected],
                  marker=marker,s=17,facecolors="none",edgecolors=color,label=label,linewidths=.8,alpha=.8)
    for axis in (a.axvline,a.axhline):
        axis(1,color="#565f66",linestyle="--",linewidth=.75,zorder=0)
    a.set(xlabel="低温端点误选代价（%）" if zh else "Cool-end selection penalty (%)",
          ylabel="高温端点误选代价（%）" if zh else "Warm-end selection penalty (%)",xlim=(0,None),ylim=(0,None))
    a.legend(frameon=False,loc="upper right",fontsize=8.5)
    a.text(.01,1.01,"(a)",transform=a.transAxes,va="bottom")
    summary=data("tx2_summary.json")
    values=[summary["holdout_supported_by_ambient"][str(x)] for x in (25,70)]
    positions=np.arange(2)
    b.bar(positions,values,color=COLORS[1],width=.52,label="共同温区内" if zh else "Within joint support")
    b.bar(positions,162-np.asarray(values),bottom=values,color="#e6eaed",edgecolor="#9aa5ae",
          width=.52,linewidth=.65,label="超出共同温区" if zh else "Outside joint support")
    b.set_xticks(positions,["25 °C","70 °C"])
    b.set(xlabel="环境设定温度" if zh else "Ambient setpoint",
          ylabel="留出配置数" if zh else "Held-out configurations",ylim=(0,172))
    b.legend(frameon=False,loc="upper center",fontsize=8.2,bbox_to_anchor=(.52,.97))
    for x,y in zip(positions,values):
        b.text(x,y+5,str(y),ha="center",fontsize=9)
    b.text(.01,1.01,"(b)",transform=b.transAxes,va="bottom")
    save(fig,"tx2_evidence_"+("zh" if zh else "en"))


def formal_fig(zh):
    rows=table("formal_runs.csv")
    case_ids=list(dict.fromkeys(r["case"] for r in rows))
    fig,(a,b)=plt.subplots(1,2,figsize=(7.4,3.03),layout="constrained",width_ratios=(1,1.24))
    for i,(label,dye,mark) in enumerate(zip(METHODS,COLORS,MARKERS)):
        z=[r for r in rows if r["method"]==label]
        offset=(i-1.5)*.14
        a.plot([],[],color=dye,marker=mark,linestyle="none",label=label,markersize=5)
        for j,c in enumerate(case_ids):
            records=[r for r in z if r["case"]==c]
            gain=[1000*(float(r["initial_safe_J"])-float(r["best_safe_J"]))
                  for r in records if r["initial_safe_J"] and r["best_safe_J"]]
            times=[float(r["time_to_quality_s"]) for r in records if r["time_to_quality_s"]]
            for ax,vals in ((a,gain),(b,times)):
                if vals:
                    ax.plot(j+offset,median(vals),color=dye,marker=mark,linestyle="none",markersize=5)
                    ax.vlines(j+offset,min(vals),max(vals),color=dye,linewidth=.8)
    a.set_ylabel("相对共同初解的节省（mJ）" if zh else "Savings from shared seed (mJ)")
    b.set_ylabel("达到共同质量的时间（s）" if zh else "Time to common quality (s)")
    a.legend(frameon=False,fontsize=8.3,loc="upper left",bbox_to_anchor=(.07,1))
    for ax in (a,b):
        ax.set_xticks(range(len(case_ids)),[f"C{i+1}" for i in range(len(case_ids))])
        ax.set_xlabel("冻结工况" if zh else "Frozen case")
        ax.grid(True,axis="y")
    for i,ax in enumerate((a,b)):
        ax.text(.01,1.01,f"({chr(97+i)})",transform=ax.transAxes,va="bottom")
    save(fig,"safe_search_"+("zh" if zh else "en"))


if __name__=="__main__":
    style()
    for language in (False,True):
        source_fig(language)
        if (HERE/"formal_runs.csv").is_file():
            formal_fig(language)

