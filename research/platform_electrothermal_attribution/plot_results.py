"""Draw vector and preview figures from the archived attribution tables."""

import argparse
import csv
import gzip
from pathlib import Path
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.with_name("jetson_orin_reference_mvp")))
from plot import style

INK, BLUE, TEAL, GRAY, BRICK = "#333C46", "#366188", "#488375", "#7D8791", "#A06050"


def table(results, name, packed=False):
    path = results / (name + (".csv.gz" if packed else ".csv"))
    with (gzip.open(path, "rt", encoding="utf-8", newline="") if packed else
          path.open(encoding="utf-8", newline="")) as file:
        return list(csv.DictReader(file))


def save(fig, dest, name):
    for extension in ("svg", "png", "pdf"):
        path = dest / (name+"."+extension)
        fig.savefig(path,dpi=300,metadata={"Date":None} if extension=="svg" else None)
        if extension=="svg":
            path.write_bytes(b"\n".join(line.rstrip() for line in path.read_bytes().splitlines())+b"\n")
    plt.close(fig)


def pareto(results, dest):
    points = table(results,"scatter",True)
    opt = table(results,"pareto",True)
    fig, axes=plt.subplots(2,2,figsize=(8.7,5.7),layout="constrained")
    regimes=(("old","all","P1：全部频档"),("old","930.75/1000","P1：GPU 930.75 / NPU 1000 MHz"),
             ("orin","all","Orin M2：全部频档"),("orin","714/1600","Orin M2：GPU 714 / DLA 1600 MHz"))
    for ax,(plat,frequency,title) in zip(axes.flat,regimes):
        condition=lambda r: r["platform"]==plat and r["frequency_group"]==frequency and float(r["ambient_c"])==35
        ax.axhline(80, color=INK, lw=.85, ls=":")
        for rate,color,marker in ((20,BLUE,"o"),(60,TEAL,"s"),(100,BRICK,"^")):
            plot_rows=[r for r in points if condition(r) and int(r["b_rate"])==rate]
            if not plot_rows:
                continue
            frontier=[r for r in opt if condition(r) and r["case"]=="native" and int(r["b_rate"])==rate]
            ax.scatter([float(r["energy_j"]) for r in plot_rows],[float(r["peak_c"]) for r in plot_rows],
                       s=8,color=color,alpha=.20,marker=marker,linewidths=0)
            ax.plot([float(r["energy_j"]) for r in frontier],[float(r["peak_c"]) for r in frontier],
                    color=color,ms=3.8,marker=marker,lw=1.2,label=f"B = {rate} 次/s")
        ax.set_title(title,fontsize=10)
        ax.set(xlabel="单窗系统能耗 (J)",ylabel="稳态峰温 (°C)")
        ax.grid(axis="y",alpha=.36)
    axes[0,0].legend(frameon=False,fontsize=8,loc="lower right")
    axes[1,0].legend(frameon=False,fontsize=8,loc="lower right")
    save(fig,dest,"native_pareto")


def factor_effects(results,dest):
    rows = table(results,"one_factor",True)
    labels=(("shape","热响应结构"),("relative","相对设备能效"),("sources","热源分配"),
            ("uniform_task","统一任务功耗"),("r_low","热阻 ×0.75"),("r_high","热阻 ×1.25"),
            ("feedback_off","关闭反馈"),("feedback_uniform","统一反馈"),
            ("idle_low","低频空闲"),("idle_gate","空闲关断"))
    fig,ax=plt.subplots(figsize=(8.4,4.7),layout="constrained")
    for offset, (platform,color,legend,marker) in zip((-.14,.14),
            (("old",BLUE,"P1","o"),("orin",TEAL,"Orin M2","s"))):
        for i,(key,_) in enumerate(labels):
            series=[float(r["delta_gap_c"]) for r in rows if r["platform"]==platform
                    and r["factor"]==key and r["delta_gap_c"]]
            if series:
                ax.hlines(i+offset,min(series),max(series),color=color,lw=1.8)
                ax.scatter(np.median(series),i+offset,marker=marker,s=18,color=color,
                           label=legend if i==0 else None,zorder=4)
    ax.set_yticks(range(len(labels)),[name for _,name in labels])
    ax.invert_yaxis()
    ax.axvline(0,color=INK,ls=":",lw=.85)
    ax.grid(axis="x",alpha=.4)
    ax.legend(loc="lower right",frameon=False)
    ax.set_xlabel("温度优化空间的变化 (K)")
    save(fig,dest,"factor_effects")


def interaction(results,dest):
    table_rows=table(results,"crossed",True)
    records={(r["platform"],int(r["b_rate"]),r["frequency_group"],r["arm"]):r
             for r in table_rows if float(r["ambient_c"])==35}
    fig,axes=plt.subplots(1,2,sharey=True,figsize=(8.8,3.3),layout="constrained")
    for ax,platform,series in (
        (axes[0],"old",((20,"all","B20\n全频档"),(20,"930.75/1000","B20\n固定频档"),(60,"all","B60\n全频档"))),
        (axes[1],"orin",((20,"all","B20\n全频档"),(60,"all","B60\n全频档"),(100,"all","B100\n全频档")))):
        for index,((arm,color),detail) in enumerate(zip(
                (("00",GRAY),("01",TEAL),("10",BLUE),("11",BRICK)),
                ("原始","只替换热结构","只替换能效","同时替换"))):
            for x,(rate,freq,_) in enumerate(series):
                row=records[platform,rate,freq,arm]
                if row["energy_peak_gap_c"]:
                    ax.bar(x+(index-1.5)*.18,float(row["energy_peak_gap_c"]),.17,color=color,
                           label=detail if x==0 else None)
        ax.set_xticks(range(len(series)),[caption for _,_,caption in series])
        ax.set_title("P1：扩大相对设备能效差距" if platform=="old" else "Orin M2：缩小相对设备能效差距",
                     fontsize=10)
        ax.grid(axis="y",alpha=.4)
        ax.set_axisbelow(True)
    axes[0].set_ylabel("温度优化空间 (K)")
    axes[1].legend(fontsize=8,frameon=False)
    save(fig,dest,"interaction")


def transient(results,dest):
    traces=table(results,"event_traces",True)
    plans=table(results,"event_mappings")
    series=(("native",False,BLUE,"-","原热容"),("native",True,GRAY,":","原热容（边界重置）"),
            ("scaled_c",False,TEAL,"--","整体热容 ×10"),("public_c",False,BRICK,"-.","公共热容模型"))
    fig,axes=plt.subplots(2,2,sharey=True,figsize=(8.9,5.8),layout="constrained")
    for col,(case,boundary) in enumerate((("D2",1),("D3",5))):
        for row,(filter_key,caption) in enumerate((("is_native_min_energy","归档最低能耗排程"),
                                                    ("is_reset_witness","边界重置温差最大排程"))):
            schedule=next(r["schedule"] for r in plans if r["case"]==case and r[filter_key]=="True")
            ax=axes[row,col]
            for variant,reset,color,line,label in series:
                selected=[r for r in traces if r["case"]==case and r["schedule"]==schedule
                          and r["model"]==variant and r["reset"]==str(reset)]
                values=[max(float(r[key]) for key in ("cpu1_c","cpu2_c","gpu_c","npu_c")) for r in selected]
                ax.plot([float(r["t_s"]) for r in selected],values,color=color,ls=line,lw=1.16,label=label)
            ax.axhline(80,color=INK,ls=":",lw=.75)
            ax.axvline(boundary,color="#BAC0C6",lw=.8)
            ax.axhline(100,color="#B8B8B8",ls="--",lw=.6)
            ax.set_title(f"{case}  {caption}",fontsize=10)
            ax.set(xlabel="时间 (s)",ylim=(36,110))
            ax.grid(axis="y",alpha=.3)
    axes[0,0].set_ylabel("最高局部温度 (°C)")
    axes[1,0].set_ylabel("最高局部温度 (°C)")
    axes[0,0].legend(frameon=False,fontsize=8,loc="upper left")
    save(fig,dest,"event_thermal")


if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results",type=Path,default=ROOT/"results")
    parser.add_argument("--out",type=Path,default=ROOT/"figures")
    args=parser.parse_args()
    style()
    plt.rcParams.update({"svg.hashsalt":"platform-attribution","svg.fonttype":"none"})
    args.out.mkdir(parents=True,exist_ok=True)
    pareto(args.results,args.out)
    factor_effects(args.results,args.out)
    interaction(args.results,args.out)
    transient(args.results,args.out)
