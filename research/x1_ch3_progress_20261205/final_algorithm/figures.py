"""Render print-size figures from the final CSVs and the deadline certificate."""
import matplotlib
matplotlib.use("Agg")
from matplotlib import pyplot as plt, font_manager
from matplotlib.ticker import MaxNLocator
import numpy as np
from algorithm import HERE, PROJECT, read_json
from tables import read_csv, BASELINES, ABLATIONS

PDF = PROJECT.parent / "latex/figures/x1_ch3_final"
PREVIEW = HERE / "figures"
BLUE = "#315876"
TEAL = "#38756e"
GRAY = "#64686b"
fonts = {f.name for f in font_manager.fontManager.ttflist}
cn = next((s for s in ("SimSun","Noto Serif CJK SC","Microsoft YaHei") if s in fonts), None)
if cn is None:
    raise RuntimeError("Install a Chinese serif font for publication figures")
plt.rcParams.update({"font.family":["Times New Roman",cn], "font.size":10, "pdf.fonttype":42,
                     "axes.unicode_minus":False, "axes.spines.top":False,"axes.spines.right":False,
                     "axes.linewidth":0.7,"lines.linewidth":1.1})


def save(fig,name):
    PDF.mkdir(parents=True,exist_ok=True)
    PREVIEW.mkdir(exist_ok=True)
    fig.savefig(PDF/(name+".pdf"),bbox_inches="tight",pad_inches=.06)
    fig.savefig(PREVIEW/(name+".png"),dpi=300,bbox_inches="tight",pad_inches=.06)
    plt.close(fig)


def baselines():
    data = {(r["panel"],r["comparison"]):float(r["mean_saving_pct"]) for r in read_csv(HERE/"summary.csv")}
    fig,axes = plt.subplots(1,2,figsize=(6.45,3.05),width_ratios=(1,1.65))
    fig.subplots_adjust(left=.12,right=.985,bottom=.21,top=.82,wspace=.29)
    for ax,arms,names in zip(axes,(BASELINES[:2],BASELINES[2:]),
                            (("Zhou","Li"),("CAuWS","Niknafs","CAuWS\n+ 联合","Niknafs\n+ 联合"))):
        pos = np.arange(len(arms))
        for panel,offset,mark,color,label in (("primary",-.10,"o",BLUE,"两任务（18 条）"),
                                                ("central",.10,"s",TEAL,"四任务（11 条）")):
            val = [data[panel,a] for a in arms]
            ax.scatter(pos+offset,val,marker=mark,s=34,facecolors="white",edgecolors=color,label=label,zorder=3)
        ax.axhline(0,color=GRAY,lw=.8)
        ax.set_xticks(pos,names)
        ax.set_xlim(-.5,len(arms)-.5)
        ax.grid(axis="y",lw=.5,alpha=.30)
    axes[0].set_ylim(-1,30)
    axes[1].set_ylim(-.22,2.15)
    axes[0].set_ylabel("逐流平均相对节能率（%）")
    fig.legend(*axes[0].get_legend_handles_labels(),loc="upper center",ncol=2,frameon=False)
    save(fig,"baseline_savings")


def ablations():
    rows = read_csv(HERE/"paired.csv")
    fig,axes = plt.subplots(1,3,figsize=(6.55,2.9),layout="constrained")
    for ax,arm,title in zip(axes,ABLATIONS,("全流联合优化","温敏候选排序","温敏调频目标")):
        subset = [r for r in rows if r["panel"]=="primary" and r["comparison"]==arm]
        for pos,(suffix,marker,color) in enumerate((("I","o",BLUE),("W","s",TEAL))):
            vals = [float(r["saving_pct"]) for r in sorted(subset,key=lambda r:r["case"]) if r["case"].endswith(suffix)]
            ax.scatter(pos+np.linspace(-.17,.17,len(vals)),vals,marker=marker,facecolors="none",edgecolors=color,s=24,zorder=3)
        ax.axhline(0,color=GRAY,lw=.8)
        ax.set(xticks=[0,1],xticklabels=["冷入口","热入口"],xlim=(-.45,1.45),title=title)
        ax.yaxis.set_major_locator(MaxNLocator(nbins=5))
        ax.grid(axis="y",lw=.5,alpha=.30)
    axes[0].set_ylabel("相对对应消融的节能率（%）")
    save(fig,"ablation_flows")


def boundary():
    rows = {r["case"]:r for r in read_csv(HERE/"regression.csv")}
    proof = read_json(PROJECT/"deadline_quota/failure_18ms.json")[0]["forced_gpu"]["first_overloaded_interval"]
    tasks = proof["tasks"]
    release = tasks[0]["release_tick"]
    a,b = [(proof[k]-release)/10 for k in ("start","end")]
    t0,t1 = [t["fastest_required_device_ticks"]/10 for t in tasks]
    fig,(ax,curve) = plt.subplots(1,2,figsize=(6.55,2.9),layout="constrained")
    ax.barh(1,b-a,left=a,color="white",edgecolor=GRAY,hatch="//",height=.45)
    ax.text((a+b)/2,1.34,f"{b-a:.1f} ms",ha="center")
    ax.barh(0,t0,left=a,color=BLUE,height=.45)
    ax.barh(0,t1,left=a+t0,color=TEAL,hatch="..",edgecolor="white",height=.45)
    ax.text(a+t0/2,0,f"{t0:g}",color="white",ha="center",va="center")
    ax.text(a+t0+t1/2,0,f"{t1:g}",color="white",ha="center",va="center",
            bbox=dict(facecolor=TEAL,edgecolor="none",pad=1.2))
    ax.axvline(b,ls="--",lw=.8,color=GRAY)
    ax.set(yticks=[0,1],yticklabels=["最快需求","可用窗口"],ylim=(-.6,1.75),xlim=(0,23),
           title="18 ms 共同 GPU 窗口",xlabel="自同时释放起的时间（ms）")
    ids = [f"same_flow_{k}" for k in range(19,25)]+["balanced_hot"]
    curve.plot([float(rows[k]["deadline_ms"]) for k in ids],[float(rows[k]["energy_J"]) for k in ids],
               marker="o",ms=4,color=BLUE,mfc="white")
    assert rows["tight"]["status"] == "proven_infeasible"
    curve.text(18.02,.22,"18 ms\n不可行",transform=curve.get_xaxis_transform(),ha="left",color=GRAY)
    curve.set(xticks=range(18,26),xlim=(17.75,25.25),xlabel="相对期限（ms）",ylabel="完整系统能耗（J）",
              title="同一释放流的安全排程")
    curve.grid(axis="y",lw=.5,alpha=.30)
    save(fig,"deadline_boundary")


if __name__=="__main__":
    baselines()
    ablations()
    boundary()
