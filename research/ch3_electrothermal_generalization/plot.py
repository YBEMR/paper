"""Recreate bilingual views of the available fixed-pool and historical evidence."""

from pathlib import Path
from statistics import mean
import warnings

import matplotlib
matplotlib.use("Agg")
from matplotlib import font_manager, pyplot as plt
from matplotlib.ticker import PercentFormatter
import numpy as np

from replay_pool import HERE, read_csv, read_json


OUT = HERE/"results"
FIG = OUT/"figures"
MODELS = ("C025","C050","Base","C200","C500")
CASES = ("N02","N09","N12","N06")
COLORS = ("#275a88","#c47843","#278071","#755c90")
MARKERS = ("o","s","^","D")


def write(fig, number, language):
    for suffix in ("png","svg"):
        fig.savefig(FIG/f"{number}_{language}.{suffix}", dpi=320,
                    metadata={"Date":None} if suffix=="svg" else None)
    plt.close(fig)


def axis_setup(ax):
    ax.spines[["top","right"]].set_visible(False)
    ax.grid(axis="y",alpha=.26,color="#929aa5",linewidth=.6)
    ax.set_axisbelow(True)


def safety_lines(ax, group, field, summaries):
    for case,color,marker in zip(CASES,COLORS,MARKERS):
        ax.plot([x[1] for x in group],[float(summaries[x[0],case][field]) for x in group],
                marker=marker,color=color,linewidth=1.3,markersize=4,label=case)
    ax.yaxis.set_major_formatter(PercentFormatter(1))
    ax.set_ylim(-.05,1.05)
    axis_setup(ax)


def main(language):
    zh = language=="zh"
    fonts = [Path("C:/Windows/Fonts/simsun.ttc"),Path("C:/Windows/Fonts/times.ttf")]
    for font in fonts:
        if font.exists():
            font_manager.fontManager.addfont(str(font))
    plt.rcParams.update({"font.family":["SimSun","Times New Roman","DejaVu Serif"] if zh
                         else ["Times New Roman","DejaVu Serif"],
                         "font.size":9,"axes.unicode_minus":False,"svg.fonttype":"none",
                         "svg.hashsalt":"ch3_electrothermal_generalization"})
    title = lambda chinese,english: chinese if zh else english
    summary = {(r["model"],r["case"]):r for r in read_csv(OUT/"pool_summary.csv")}
    phys = read_json(OUT/"physical.json")
    risk = read_csv(OUT/"risk_summary.csv")
    historical = read_csv(OUT/"historical_base_summary.csv")
    trajectory = read_csv(OUT/"witness_temperatures.csv")
    fig,ax = plt.subplots(figsize=(6.10,3.05),layout="constrained")
    group = [("R025",.25),("R050",.5),("Base",1.),("R125",1.25)]
    safety_lines(ax,group,"safe_fraction",summary)
    ax.set_xticks([x[1] for x in group])
    ax.set_xlabel(title("整体热阻倍率","Overall thermal resistance multiplier"))
    ax.set_ylabel(title("共同池安全比例","Safe share of fixed pool"))
    ax.legend(ncols=2,frameon=False)
    write(fig,"01_resistance",language)

    fig,(left,right) = plt.subplots(1,2,figsize=(6.10,2.9),layout="constrained")
    group = [(m,phys[m]["gpu_to_npu_gpu_drop_K_W"]) for m in ("L1","L3","L6","Base")]
    safety_lines(left,group,"safe_fraction",summary)
    left.set_ylabel(title("共同池安全比例","Safe share of fixed pool"))
    for case,color,marker in zip(CASES,COLORS,MARKERS):
        costs = [summary[m,case]["thermal_premium_percent"] for m,_ in group]
        right.plot([x[1] for x in group], [float(y) if y else np.nan for y in costs],
                   marker=marker,color=color,linewidth=1.3,markersize=4,label=case)
    right.set_ylabel(title("安全排程额外能耗（%）","Energy premium for safety (%)"))
    for ax in (left,right):
        axis_setup(ax)
        ax.set_xticks([1,3,6,9.76])
        ax.set_xlabel(title("GPU→NPU 转移响应（K/W）","GPU→NPU transfer response (K/W)"))
    right.legend(ncols=2,frameon=False)
    write(fig,"02_local_transfer",language)

    fig,(left,right) = plt.subplots(1,2,figsize=(6.10,2.9),layout="constrained")
    times = [phys[m]["no_feedback_tau_s"][0] for m in MODELS]
    for case,color,marker in zip(CASES,COLORS,MARKERS):
        left.plot(times,[float(summary[m,case]["mean_prediction_mae_C"]) for m in MODELS],
                  marker=marker,color=color,linewidth=1.3,markersize=4,label=case)
    for metric,color,marker,label in (
        ("prefix_spearman",COLORS[0],"o",title("累计峰温","Cumulative peak")),
        ("extended_spearman",COLORS[1],"s",title("1 秒延拓风险","One-second risk extension"))):
        right.plot(times,[mean(float(r[metric]) for r in risk if r["model"]==m and r[metric])
                         for m in MODELS],color=color,marker=marker,label=label,linewidth=1.3,markersize=4)
    left.set_ylabel(title("250 ms 端点平均绝对误差（°C）","250 ms endpoint MAE (°C)"))
    right.set_ylabel(title("与连续复放峰温的秩相关","Rank correlation with replayed peak"))
    for ax in (left,right):
        axis_setup(ax)
        ax.set_xscale("log")
        ax.set_xticks(times, [f"{t:.2f}" for t in times])
        ax.set_xlabel(title("最慢无反馈时间常数（s）","Slowest no-feedback time constant (s)"))
    left.legend(ncols=2,frameon=False,fontsize=8)
    right.legend(frameon=False,fontsize=8)
    write(fig,"03_timescale_prediction",language)

    fig,axes = plt.subplots(2,2,figsize=(6.10,4.8),layout="constrained",sharex=True,sharey=True)
    for model,ax in zip(("C025","Base","C200","C500"),axes.flat):
        for node,color in (("GPU",COLORS[0]),("NPU",COLORS[1])):
            rows = [r for r in trajectory if r["model"]==model and r["case"]=="N09" and r["node"]==node]
            time = [float(r["time_s"]) for r in rows]
            ax.plot(time,[float(r["continuous_C"]) for r in rows],color=color,linewidth=1.25,label=node)
            ax.plot(time,[float(r["reset_C"]) for r in rows],color=color,linewidth=.8,linestyle="--")
        ax.axhline(80,color="#454c56",linewidth=.7,linestyle=":")
        ax.set_title(f"{'C100' if model=='Base' else model}  ·  {phys[model]['no_feedback_tau_s'][0]:.2f} s",loc="left")
        axis_setup(ax)
    axes[0,0].legend(frameon=False,ncols=2)
    fig.supxlabel(title("仿真时间（s）","Simulation time (s)"),fontsize=9)
    fig.supylabel(title("温度（°C）","Temperature (°C)"),fontsize=9)
    write(fig,"04_inheritance_trajectory",language)

    fig,(ax,dp_ax) = plt.subplots(1,2,figsize=(6.10,2.8),layout="constrained")
    group = [("B000",0),("B050",.5),("Base",1.),("B200",2)]
    pairs = read_csv(OUT/"historical_dp_pairs.csv")
    for j,(case,color,marker) in enumerate(zip(CASES,COLORS,MARKERS)):
        delta = [float(summary[m,case]["min_energy_diagnostic_J"]) for m,_ in group]
        ax.plot([x[1] for x in group],np.array(delta)-delta[0],color=color,marker=marker,
                linewidth=1.3,markersize=4,label=case)
        matched = [r for r in pairs if r["case"]==case and r["both_certified"]=="1"]
        for row in matched:
            unfilled = row["reference_status"]!="SAFE" or row["thermal_status"]!="SAFE"
            dp_ax.scatter(j,1000*float(row["thermal_minus_reference_full_J"]),marker=marker,
                          facecolors="none" if unfilled else color,edgecolors=color,s=23,zorder=3)
    ax.set_xticks([x[1] for x in group])
    ax.set_xlabel(title("温度功耗系数倍率","Temperature power coefficient multiplier"))
    ax.set_ylabel(title("共同池最低能耗变化（J）","Change in fixed-pool minimum energy (J)"))
    ax.legend(ncols=2,frameon=False,fontsize=8)
    dp_ax.axhline(0,color="#545b65",linestyle="--",linewidth=.8)
    dp_ax.set_xticks(np.arange(len(CASES)),CASES)
    dp_ax.set_xlabel(title("B100 原始参数同起点配对","B100 matched-start pairs"))
    dp_ax.set_ylabel(title("热感知减参考调频（mJ）","Thermal minus reference DP (mJ)"))
    for panel in (ax,dp_ax):
        axis_setup(panel)
    write(fig,"05_feedback_fixed_pool",language)

    fig,ax = plt.subplots(figsize=(6.10,3.0),layout="constrained")
    for (method,color,marker),offset in zip(zip(("Full","Load-risk","Ref-DP"),COLORS,MARKERS),(-.19,0,.19)):
        counts = [next(int(r["safe"]) for r in historical if r["method"]==method and r["case"]==case)
                  for case in CASES]
        ax.scatter(np.arange(len(CASES))+offset,counts,color=color,marker=marker,s=42,label=method,zorder=3)
    ax.axhline(2,color="#777777",linewidth=.8,linestyle="--")
    ax.set_xticks(np.arange(len(CASES)),CASES)
    ax.set_yticks([0,1,2,3],["0/3","1/3","2/3","3/3"])
    ax.set_ylim(-.28,3.33)
    ax.set_ylabel(title("原始参数历史安全交付","Historical baseline safe deliveries"))
    ax.legend(frameon=False,ncols=3,loc="center",bbox_to_anchor=(.5,.53))
    axis_setup(ax)
    write(fig,"06_historical_control",language)


if __name__=="__main__":
    FIG.mkdir(exist_ok=True)
    with warnings.catch_warnings():
        warnings.filterwarnings("error",message="Glyph .* missing from font.*")
        for language in ("zh","en"):
            main(language)
