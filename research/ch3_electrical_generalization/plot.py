"""Render the registered bilingual electrical generalization figures."""

import argparse
from collections import Counter
from pathlib import Path
from statistics import mean, median

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager
import numpy as np

from electrical import THERMAL
from replay_pool import read_csv
from trial_metrics import CUTS


COLORS = {"Full":"#355F83","Load-risk":"#68727A","Ref-DP":"#507D72"}
MARKERS = {"Full":"o","Load-risk":"s","Ref-DP":"^"}


def save(fig,axes,directory,name,language):
    for ax in np.ravel(axes):
        ax.spines[["top","right"]].set_visible(False)
        ax.grid(axis="y",alpha=.2,linewidth=.7)
        ax.set_axisbelow(True)
    for suffix in ("png","svg"):
        fig.savefig(directory/f"{name}_{language}.{suffix}",dpi=300,facecolor="white")
    plt.close(fig)


def choose_fonts(language):
    names = {entry.name for entry in font_manager.fontManager.ttflist}
    wanted = (("SimSun","Microsoft YaHei","Noto Sans CJK SC","Arial Unicode MS") if language=="zh"
              else ("Times New Roman","Liberation Serif","DejaVu Serif"))
    family = [name for name in wanted if name in names]
    if language=="zh" and not family:
        raise ValueError("Install SimSun or Noto Sans CJK SC for the Chinese figures.")
    plt.rcParams.update({"font.family":family,"font.size":10,"axes.edgecolor":"#333333",
                        "figure.constrained_layout.use":True,"svg.fonttype":"path","axes.unicode_minus":False})


def numeric(row,key):
    return float(row[key]) if row.get(key) else np.nan


def run(args):
    path = args.results
    args.output.mkdir(parents=True,exist_ok=True)
    coverage = read_csv(path/"formal_coverage.csv")
    flow_summary = read_csv(path/"formal_flow_summary.csv")
    cells = read_csv(path/"formal_cells.csv")
    pairs = read_csv(path/"formal_trial_pairs.csv")
    pool = read_csv(path/"pool_summary.csv")
    dp = read_csv(path/"same_mapping_dp.csv")
    historical = read_csv(THERMAL/"results/historical_base_summary.csv")
    fixed = {(r["model"],r["method"]):r for r in coverage if r["group"]=="fixed"}
    baseline = Counter(r["method"] for r in historical if r["reliable"]=="True")
    for language in ("zh","en"):
        choose_fonts(language)
        def label(zh,en):
            return zh if language=="zh" else en

        speed = ["S050","S100","S150","Base","S250","S300"]
        axis_speed = [.5,1,1.5,2,2.5,3]
        fig,ax = plt.subplots(figsize=(5.5,3.2))
        for method in ("Full","Load-risk"):
            ys = [numeric(fixed.get((m,method),{}),"reliable_safe_flows") if m!="Base" else
                  baseline[method] for m in speed]
            ax.plot(axis_speed,ys,marker=MARKERS[method],color=COLORS[method],label=method,lw=1.25)
        ax.set(xticks=axis_speed,yticks=range(5),xlabel=label("NPU / GPU 最高档主计算时长比","NPU/GPU top-OPP compute time ratio"),
               ylabel=label("可靠安全流数（共 4 条）","Reliably safe flows (of 4)"))
        ax.legend(frameon=False)
        save(fig,ax,args.output,"01_speed_coverage",language)

        energy_models = ["E025","E050","E080","E120","E150"]
        fig,axes = plt.subplots(1,2,figsize=(7.2,3.3))
        flow_energies = {(r["model"],r["case"]):numeric(r,"median_safe_energy_J")
                         for r in flow_summary if r["group"]=="fixed" and r["method"]=="Full"
                         and r["reliable"]=="1"}
        for i,c in enumerate(("N02","N06","N09","N12")):
            vals = [flow_energies.get((m,c),np.nan) for m in energy_models]
            axes[0].plot(range(5),vals,marker=("o","s","^","D")[i],lw=1,label=c)
        axes[0].set_ylabel(label("Full 安全排程能耗中位数（J）","Full median safe energy (J)"))
        axes[0].legend(frameon=False,fontsize=8)
        ax = axes[1]
        for j,m in enumerate(energy_models):
            eligible = [r for r in pairs if r["model"]==m and r["other"]=="Load-risk" and r["full_saving_pct"]]
            vals = [float(r["full_saving_pct"]) for r in eligible]
            if vals:
                ax.scatter([j]*len(vals),vals,color=COLORS["Full"],alpha=.55,s=14)
                ax.plot([j-.16,j+.16],[median(vals)]*2,color="#333333",lw=1.25)
        ax.axhline(0,color="#666666",lw=.8)
        ax.set_ylabel(label("Full 配对节能率（%）","Full paired energy saving (%)"))
        for ax in axes:
            ax.set(xticks=range(5),xticklabels=["0.25","0.50","0.80","1.20","1.50"])
        fig.supxlabel(label("NPU / GPU 最高档活动能耗比","NPU/GPU top-OPP activity energy ratio"))
        save(fig,axes,args.output,"02_efficiency_energy",language)

        mapped = ["E025","E150","J1","J2","J3","J4"]
        fig,ax = plt.subplots(figsize=(5.8,3.3))
        for j,t in enumerate(("A","B")):
            field = f"min_safe_npu_{t}"
            for i,m in enumerate(mapped):
                vals = [100*float(r[field]) for r in pool if r["model"]==m and r[field]]
                if vals:
                    ax.scatter([i+(j-.5)*.25]*len(vals),vals,marker=["o","s"][j],alpha=.6,
                               color=[COLORS["Full"],COLORS["Ref-DP"]][j],s=21,label=t if i==0 else None)
        ax.set(xticks=range(len(mapped)),xticklabels=mapped,
               ylabel=label("最低能耗安全候选的 NPU 请求占比（%）","NPU share in lowest-energy safe candidates (%)"))
        ax.legend(frameon=False)
        save(fig,ax,args.output,"03_ab_mapping",language)

        fig,axes = plt.subplots(1,3,figsize=(7.2,3.1),sharey=True)
        for ax,(prefix,zh,en) in zip(axes,(("I","空闲功耗","Idle power"),("T","CPU 时长","CPU duration"),("P","CPU 活动功耗","CPU activity power"))):
            for j,method in enumerate(("Full","Load-risk")):
                vals = [numeric(fixed.get((prefix+suffix,method),{}),"reliable_safe_flows") for suffix in ("050","200")]
                ax.bar(np.arange(2)+(j-.5)*.29,vals,width=.29,color=COLORS[method],label=method)
            ax.set(xticks=range(2),xticklabels=["0.5×","2×"],title=label(zh,en),yticks=range(5))
        axes[0].set_ylabel(label("可靠安全流数","Reliably safe flows"))
        axes[-1].legend(frameon=False,loc="upper right",fontsize=8)
        save(fig,axes,args.output,"04_cpu_idle_sensitivity",language)

        fig,axes = plt.subplots(1,2,figsize=(5.8,3.1),sharey=True)
        for ax,m in zip(axes,("S050","S300")):
            for j,method in enumerate(("Full","Load-risk")):
                vals = [sum(int(r["safe"]) for r in cells if r["model"]==m and r["case"]=="N09"
                            and r["method"]==method and r["group"]==g) for g in ("fixed","normalized")]
                ax.bar(np.arange(2)+(j-.5)*.28,vals,width=.28,color=COLORS[method],label=method)
            for i,group in enumerate(("fixed","normalized")):
                obs = [r for r in cells if r["model"]==m and r["case"]=="N09" and r["group"]==group]
                if obs and all(r["outcome"]=="fault" for r in obs):
                    ax.text(i,.1,label("认证保护","Proof guard"),ha="center",fontsize=8,color="#333333")
            ax.set(title=m,xticks=range(2),xticklabels=[label("固定","Fixed"),label("归一化","Normalized")],
                   yticks=range(4),ylim=(0,3.35))
        axes[0].set_ylabel(label("60 s 内安全交付次数","Safe deliveries by 60 s"))
        axes[1].legend(frameon=False,fontsize=8)
        save(fig,axes,args.output,"05_capacity_normalization",language)

        fig,ax = plt.subplots(figsize=(5.5,3.2))
        for method in ("Full","Load-risk"):
            series = [sum(int(r[f"reliable_at_{t}"]) for r in coverage
                          if r["method"]==method and r["group"]=="fixed") for t in CUTS]
            ax.step((0,*CUTS),(0,*series),where="post",color=COLORS[method],label=method,lw=1.3)
        ax.set(xlabel=label("求解时间（s）","Solve time (s)"),
               ylabel=label("累计可靠画像—任务流数（共 80）","Cumulative reliably safe model–flow pairs (of 80)"))
        ax.legend(frameon=False)
        save(fig,ax,args.output,"06_search_efficiency",language)

        fig,axes = plt.subplots(1,2,figsize=(7.15,3.25))
        values = [numeric(r,"thermal_minus_reference_full_J") for r in dp
                  if r["reference_status"] in ("SAFE","HOT") and r["thermal_status"] in ("SAFE","HOT")]
        if values:
            axes[0].scatter(range(1,len(values)+1),values,color=COLORS["Full"],s=17)
        axes[0].axhline(0,color="#666666",lw=.8)
        axes[0].set(xlabel=label("配对起点","Paired start"),ylabel=label("热感知 − 普通 DP 能耗（J）","Thermal − reference DP energy (J)"))
        categories = ("both_safe","thermal_only_safe","reference_only_safe","both_hot","unresolved_or_timing")
        counts = Counter(r["safety_comparison"] for r in dp)
        names = [label("均安全","Both safe"),label("仅热感知","Thermal only"),label("仅普通","Reference only"),
                 label("均超温","Both hot"),label("其他","Other")]
        axes[1].barh(range(5),[counts[c] for c in categories],color=COLORS["Ref-DP"])
        axes[1].set(yticks=range(5),yticklabels=names,xlabel=label("配对数","Pairs"))
        axes[1].invert_yaxis()
        save(fig,axes,args.output,"07_paired_frequency_dp",language)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results",type=Path,required=True)
    parser.add_argument("--output",type=Path,required=True)
    run(parser.parse_args())
