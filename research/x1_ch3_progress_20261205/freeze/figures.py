"""Render the frozen baseline, workload and paired-budget timing figures."""
from pathlib import Path
import csv
import sys

HERE=Path(__file__).resolve().parent
PROJECT=HERE.parent
sys.path.insert(0,str(PROJECT))
from release import figures as plots
import matplotlib.pyplot as plt


def timing():
    source=PROJECT/"confirmation/timing_summary.csv"
    with source.open(encoding="utf8",newline="") as f:
        rows={(r["tag"],r["arm"]):r for r in csv.DictReader(f)}
    fig,axes=plt.subplots(1,2,figsize=(6.65,2.15),layout="constrained",sharey=True)
    for side,ax in enumerate(axes):
        tag=("PLLI","heavy_8")[side]
        for i,arm in enumerate(("Default","Check384")):
            r=rows[tag,arm]
            lo,hi=map(float,(r["wall_min_s"],r["wall_max_s"]))
            ax.hlines(i,lo,hi,color=plots.BLUE,lw=1.7)
            ax.plot(float(r["wall_median_s"]),i,"o",color=plots.BLUE,ms=5)
            ax.plot(float(r["first_safe_median_s"]),i,"x",color=plots.BROWN,ms=5)
        ax.set_xlim(left=0)
        ax.set_xlabel("求解时间 (s)")
        ax.set_title(("PLLI","两任务持续重载 · 八场景")[side],fontsize=10)
        ax.grid(axis="x",alpha=.18)
    axes[0].set_yticks((0,1),("1,536 次","384 次"))
    axes[0].invert_yaxis()
    axes[0].plot([],[],"o",color=plots.BLUE,label="完整求解中位数和范围")
    axes[0].plot([],[],"x",color=plots.BROWN,label="首次安全解中位数")
    fig.legend(*axes[0].get_legend_handles_labels(),loc="outside lower center",ncol=2,fontsize=9,frameon=False)
    plots.save(fig,"timing")


if __name__=="__main__":
    plots.HERE=HERE
    plots.OUT=HERE/"figures"
    plots.PDF=PROJECT.parent/"latex/figures/x1_ch3_freeze"
    for path in (plots.OUT,plots.PDF):
        path.mkdir(parents=True,exist_ok=True)
    plots.baselines()
    plots.conditions()
    timing()
