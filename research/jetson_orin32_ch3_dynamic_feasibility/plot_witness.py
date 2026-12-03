"""Render the certified hard-flow witness and its original-menu control."""

import matplotlib
matplotlib.use("Agg")
from matplotlib import font_manager
from matplotlib import pyplot as plt
import numpy as np

from catalog import OUT, csv_rows


def draw():
    witnesses = csv_rows(OUT/"hard_witness_index.csv")
    rows = [r for r in witnesses if r["tier"]=="old"]
    chosen = min(rows,key=lambda r:float(r["energy_j"]))
    runs = ((chosen["id"]+"_legacy_greedy", "原逐窗热优化", "#9d5d23", "-"),
            (chosen["witness"], "跨窗口安全见证", "#246a9c", "--"))
    available = {f.name for f in font_manager.fontManager.ttflist}
    cjk = next(f for f in ("SimSun","Noto Serif CJK SC","Microsoft YaHei") if f in available)
    latin = "Times New Roman" if "Times New Roman" in available else "STIXGeneral"
    plt.rcParams.update({"font.family":[latin,cjk],"font.size":10,"axes.unicode_minus":False,
                         "svg.fonttype":"none","svg.hashsalt":"orin32_dynamic_witness","pdf.fonttype":42,
                         "axes.spines.top":False,"axes.spines.right":False})
    fig, axes = plt.subplots(2,1,figsize=(7.2,4.6),sharex=True)
    fig.subplots_adjust(left=.16,right=.97,bottom=.22,top=.95,hspace=.19)
    observed_min = [float("inf"),float("inf")]
    for folder,label,color,ls in runs:
        records = csv_rows(OUT/"witnesses"/folder/"thermal_events.csv.gz")
        t = np.array([float(r["time_s"]) for r in records])
        hot = np.array([max(float(r[n+"_c"]) for n in ("cpu","gpu","dla")) for r in records])
        ttp = np.array([float(r["ttp_c"]) for r in records])
        # Keep event extrema within each 50 ms plotting bin. The full raw
        # event sequence, including values between retained points, is archived.
        edges = np.searchsorted(t,np.linspace(t[0],t[-1],325))
        for i,(ax,y) in enumerate(zip(axes,(hot,ttp))):
            observed_min[i] = min(observed_min[i],float(y.min()))
            ids = [0,len(t)-1]
            for left,right in zip(edges[:-1],edges[1:]):
                if right>left:
                    ids.extend([left+int(y[left:right].argmin()),left+int(y[left:right].argmax())])
            ix = np.unique(ids)
            ax.plot(t[ix],y[ix],label=label,color=color,ls=ls,linewidth=1.35)
    for ax,limit in zip(axes,(97,80)):
        ax.axhline(limit,color="#404953",lw=.8)
        ax.axvline(8,color="#68717a",lw=.75,ls="-.")
        ax.set_xlim(0,16.3)
        ax.set_xticks([0,2,4,6,8,10,12,14,16])
        ax.grid(axis="y",alpha=.25,linewidth=.6)
        ax.text(16.17,limit,f"{limit}°C",va="bottom",ha="right",fontsize=9,color="#404953")
    axes[0].set_ylabel("局部热点（°C）")
    axes[1].set_ylabel("导热板温度（°C）")
    axes[1].set_xlabel("时间（s）")
    axes[0].set_ylim(np.floor(observed_min[0])-.2,97.55)
    axes[1].set_ylim(np.floor(observed_min[1])-.2,80.5)
    zoom = axes[0].inset_axes([.57,.51,.38,.36])
    for line in axes[0].lines[:2]:
        zoom.plot(line.get_xdata(),line.get_ydata(),color=line.get_color(),ls=line.get_linestyle(),lw=1.1)
    zoom.axhline(97,color="#404953",lw=.65)
    zoom.set_xlim(3.5,8.05)
    zoom.set_ylim(96.78,97.055)
    zoom.set_xticks([4,6,8])
    zoom.set_yticks([96.8,96.9,97.0])
    zoom.tick_params(labelsize=8)
    axes[1].legend(ncol=2,loc="upper center",bbox_to_anchor=(.5,-.28),frameon=False)
    folder = OUT.parent/"figures"
    folder.mkdir(exist_ok=True)
    for ext in ("pdf","png"):
        fig.savefig(folder/f"maxn_same_menu_witness.{ext}",dpi=320,facecolor="white")
    vector = folder/"maxn_same_menu_witness.svg"
    fig.savefig(vector,facecolor="white",metadata={"Date":None})
    lines = vector.read_text(encoding="utf8").splitlines()
    vector.write_text("\n".join(x.rstrip() for x in lines)+"\n",encoding="utf8",newline="\n")


if __name__=="__main__":
    draw()
