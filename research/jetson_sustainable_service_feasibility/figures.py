"""Create paired-language publication figures from verified results."""
import csv
import os

import matplotlib as mpl
mpl.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager
import numpy as np

from core import HERE, read

COLORS = ["#36628f","#525252","#96704b"]
MODELS = ["gpu_hot_B","symmetric_B","dla_hot_B"]
HISTORIES = ["H0","H600L","H120","H240","Hnear"]

def out(name, fig, zh):
    folder = HERE / "figures"
    folder.mkdir(exist_ok=True)
    for fmt in ("svg","png"):
        name_path = folder/f"{name}_{'zh' if zh else 'en'}.{fmt}"
        fig.savefig(name_path,dpi=300,metadata={"Date":None} if fmt=="svg" else None)
        if fmt=="svg":
            lines=name_path.read_text(encoding="utf-8").splitlines()
            name_path.write_text("\n".join(line.rstrip() for line in lines)+"\n",
                                 encoding="utf-8",newline="\n")
    plt.close(fig)


def capacity(records, zh):
    fig, axes = plt.subplots(1,3,figsize=(8,3),sharey=True,layout="constrained")
    for ax,mix in zip(axes,[25,50,75]):
        chosen=[next(r for r in records if (r["model"],r["A_pct"],r["deadline_ms"])==(m,mix,35))
                for m in MODELS]
        for i,(r,c) in enumerate(zip(chosen,COLORS)):
            row=2-i
            ax.hlines(row,r["steady_witness_rps"],r["thermal_upper_rps"],color=c,lw=1.2)
            ax.plot(r["steady_witness_rps"],row,"o",ms=4,color=c)
            ax.plot(r["thermal_upper_rps"],row,"|",ms=9,color=c)
        comp=chosen[0]
        ax.hlines(3,comp["timing_witness_rps"],comp["compute_upper_rps"],color="#292929",lw=1.2)
        ax.plot(comp["timing_witness_rps"],3,"o",ms=4,color="#292929")
        ax.plot(comp["compute_upper_rps"],3,"|",ms=9,color="#292929")
        ax.set_yticks([3,2,1,0],["计算","GPU 聚热 B","对称 B","DLA 聚热 B"] if zh else
                      ["Compute","GPU-hot B","Symmetric B","DLA-hot B"])
        ax.set_title(f"A {mix}%")
        ax.grid(axis="x",color="#e0e0e0")
        ax.set_xlim(390,710)
        ax.set_xticks([400,500,600,700])
    fig.supxlabel("服务率（请求/秒）　● 排程见证 / │ 必要上界" if zh else
                  "Service rate (requests/s)   ● Witness / │ Necessary upper bound")
    out("capacity_bounds",fig,zh)


def histories(records, zh):
    fig,ax=plt.subplots(figsize=(6.4,3.15),layout="constrained")
    steady_rates=[]
    for m,c,mark in zip(MODELS,COLORS,["o","s","^"]):
        r=next(r for r in records if (r["model"],r["A_pct"],r["deadline_ms"])==(m,50,35))
        local = {"gpu_hot_B":"GPU 聚热 B","symmetric_B":"对称 B","dla_hot_B":"DLA 聚热 B"}
        ax.plot(range(5),[r["finite_witness_rps"].get(h,np.nan) for h in HISTORIES],
                marker=mark,color=c,label=local[m] if zh else m.replace("_"," "),
                linewidth=1.25)
        steady_rates.append(r["steady_witness_rps"])
    assert len(set(steady_rates))==1
    ax.axhline(steady_rates[0],color="#292929",linestyle=":",linewidth=1,
               label="三模型的持续见证" if zh else "Steady witness for all three")
    ax.set_xticks(range(5),HISTORIES)
    ax.set_xlabel("入口热历史" if zh else "Initial thermal history")
    ax.set_ylabel("已认证服务率（请求/秒）" if zh else "Certified rate (requests/s)")
    ax.legend(loc="lower left",bbox_to_anchor=(0,.09),fontsize=8,ncol=2,frameon=False)
    ax.grid(axis="y",color="#e4e4e4")
    out("finite_history_capacity",fig,zh)


def scenarios(rows, zh):
    fig,axes=plt.subplots(1,2,figsize=(7.5,3),sharey=True,layout="constrained")
    for ax,rate in zip(axes,[454,520]):
        for index,(m,c,mark) in enumerate(zip(MODELS,COLORS,["o","s","^"])):
            opt=[next(r for r in rows if (r["model"],r["order"],r["high_rps"],r["method"])
                      ==(m,o,str(rate),"global_ordinary")) for o in ("LMHX","XHML","HLXM")]
            labels = ["GPU 聚热 B","对称 B","DLA 聚热 B"] if zh else ["GPU-hot B","Symmetric B","DLA-hot B"]
            ax.plot(np.arange(3)+(index-1)*.06,[float(r["peak_hi_C"]) for r in opt],marker=mark,
                    color=c,label=labels[index],linewidth=1)
        ax.set_title(f"{rate} "+("请求/秒" if zh else "requests/s"))
        ax.set_xticks(range(3),["LMHX","XHML","HLXM"])
        ax.axhline(80,color="#191919",linestyle="--",linewidth=1)
        ax.set_ylim(74,87)
        ax.grid(axis="y",color="#e4e4e4")
    axes[0].set_ylabel("峰温证书上界（°C）" if zh else "Certified peak upper bound (°C)")
    axes[0].legend(loc="upper left",fontsize=8,frameon=False)
    fig.supxlabel("相同场景的顺序" if zh else "Ordering of the same scenes")
    out("scenario_ordinary_temperature",fig,zh)


if __name__=="__main__":
    rows=read("capacity.json")
    with (HERE/"scenarios.csv").open(newline="",encoding="utf-8") as src:
        scenario_rows=list(csv.DictReader(src))
    for zh in (False,True):
        fonts=["Times New Roman","DejaVu Serif"]
        if zh:
            custom=os.environ.get("XAVIER_CJK_FONT")
            if custom:
                font_manager.fontManager.addfont(custom)
                fonts.insert(0,font_manager.FontProperties(fname=custom).get_name())
            else:
                fonts.insert(0,"Microsoft YaHei" if os.name=="nt" else "Noto Sans CJK SC")
        mpl.rcParams.update({"font.family":fonts,"font.size":10,"axes.spines.top":False,
                             "axes.spines.right":False,"svg.fonttype":"none","svg.hashsalt":"xavier-service"})
        capacity(rows,zh)
        histories(rows,zh)
        scenarios(scenario_rows,zh)
