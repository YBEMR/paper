"""Bilingual plots of measurement evidence, common-domain safety and fragility."""
import os

import matplotlib as mpl
mpl.use("Agg")
from matplotlib import font_manager
import matplotlib.pyplot as plt
import numpy as np

from lab import HERE,csvread,read

BLUE="#36628f"
GRAY="#626262"
BROWN="#96704b"


def save(fig,name,zh):
    folder=HERE/"figures"
    folder.mkdir(exist_ok=True)
    p=folder/f"{name}_{'zh' if zh else 'en'}"
    fig.savefig(p.with_suffix(".png"),dpi=300)
    svg=p.with_suffix(".svg")
    fig.savefig(svg,metadata={"Date":None})
    lines=svg.read_text(encoding="utf-8").splitlines()
    svg.write_text("\n".join(x.rstrip() for x in lines)+"\n",encoding="utf-8",newline="\n")
    plt.close(fig)


def evidence(zh):
    src=read("source_diagnostic_summary.json")["by_model"]
    fig,axs=plt.subplots(1,2,figsize=(7.5,3),layout="constrained")
    for ax,rail in zip(axs,("p_all","p_gpu")):
        keys=["googlenet","mobilenetv2","resnet"]
        xpos=np.arange(3)
        small=np.array([src[t]["rails"][rail]["reversals_ge_1pct"] for t in keys])
        total=np.array([src[t]["rails"][rail]["reversals"] for t in keys])
        ax.bar(xpos,small,color=BLUE,label="两端差均 ≥1%" if zh else "Gap ≥1% at each endpoint")
        ax.bar(xpos,total-small,bottom=small,color="#dddddd",label="其他反转" if zh else "Other reversals")
        for i,key in enumerate(keys):
            count=src[key]["rails"][rail]["matched_frequency_comparisons"]
            ax.text(i,total[i]+3,f"{total[i]}/{count:,}",ha="center",va="bottom",fontsize=8)
        ax.set_xticks(xpos,["GoogleNet","MobileNetV2","ResNet"])
        ax.set_ylim(0,165)
        ax.grid(axis="y",color="#ededed",zorder=-1)
        ax.set_title(("TX2 板级" if rail=="p_all" else "TX2 GPU 电源轨") if zh else
                     ("TX2 board" if rail=="p_all" else "TX2 GPU rail"))
    axs[0].set_ylabel("25–70°C 环境的配对排序反转数" if zh else "Rank reversals between 25–70°C ambient")
    axs[1].legend(loc="upper right",fontsize=8,frameon=False)
    save(fig,"source_rank_reversals",zh)


def pool(zh):
    rows=csvread("common_summary.csv")
    fig,ax=plt.subplots(figsize=(8,3),layout="constrained")
    x=np.arange(len(rows))
    n=np.array([int(r["timing_legal"]) for r in rows])
    a=np.array([int(r["safe"]) for r in rows])
    ax.bar(x,a,color=BLUE,label="连续安全" if zh else "Continuously safe")
    ax.bar(x,n-a,bottom=a,color="#d7d7d7",label="确认超温" if zh else "Certified hot")
    for i,r in enumerate(rows):
        ax.text(i,n[i]+8,r["rate"],ha="center",va="bottom",fontsize=8)
    for k in (3.5,7.5):
        ax.axvline(k,color="#d9d9d9",linewidth=.75)
    ax.set_xticks(x,[r["id"] for r in rows],rotation=30)
    ax.set_ylim(0,640)
    ax.set_ylabel("时序合法候选数" if zh else "Timing-legal candidate count")
    ax.set_xlabel("工况，柱顶为请求/秒" if zh else "Service cases, labels give requests/s")
    ax.legend(loc="upper center",frameon=False,ncol=2,fontsize=8)
    ax.grid(axis="y",color="#eeeeee")
    ax.set_axisbelow(True)
    save(fig,"common_candidate_safety",zh)


def fragility(zh):
    rows=[r for r in csvread("uncertainty_audit.csv") if r["case"]=="same_counts_470_period" and r["plan"]=="best_safe"]
    captions=(["名义","GPU 时长 +1 tick","DLA 时长 +1 tick","活动功耗 −5%","活动功耗 +5%",
               "切换 +1 tick","反馈 ×0.5","反馈 ×1.5","忙段时长 +5%","对称 B","DLA 聚热 B"] if zh else
              ["Nominal","GPU +1 tick","DLA +1 tick","Active power −5%","Active power +5%",
               "Switch +1 tick","Feedback ×0.5","Feedback ×1.5","Busy runtime +5%","Symmetric B","DLA-hot B"])
    fig,ax=plt.subplots(figsize=(6.4,3.9),layout="constrained")
    for i,r in enumerate(rows):
        if not r["period_peak_hi_C"]:
            ax.text(.97,i,"时序不合法" if zh else "Timing infeasible",ha="right",va="center",
                    transform=ax.get_yaxis_transform(),fontsize=8,color=GRAY)
            continue
        value=float(r["period_peak_hi_C"])
        ax.plot(value,i,"o",color=BLUE if r["period_status"]=="safe" else BROWN)
    ax.axvline(80,color="#262626",linestyle="--",linewidth=1)
    ax.set_yticks(range(len(rows)),captions)
    ax.invert_yaxis()
    ax.set_xlim(77.5,83.4)
    ax.grid(axis="x",color="#ededed")
    ax.set_xlabel("周期峰温证书上界（°C）" if zh else "Certified periodic peak upper bound (°C)")
    ax.set_title("同映射、同频率计数，470 请求/秒" if zh else "Fixed mapping and clock counts, 470 requests/s",fontsize=10)
    save(fig,"paired_schedule_sensitivity",zh)


if __name__=="__main__":
    for zh in (True,False):
        fonts=["Times New Roman","DejaVu Serif"]
        if zh:
            fallback=os.environ.get("XAVIER_CJK_FONT")
            if fallback:
                font_manager.fontManager.addfont(fallback)
                fonts.insert(0,font_manager.FontProperties(fname=fallback).get_name())
            else:
                fonts.insert(0,"Microsoft YaHei" if os.name=="nt" else "Noto Sans CJK SC")
        mpl.rcParams.update({"font.family":fonts,"font.size":10,"axes.spines.top":False,"axes.spines.right":False,
                             "svg.fonttype":"none","svg.hashsalt":"profile-driven-energy"})
        evidence(zh)
        pool(zh)
        fragility(zh)
