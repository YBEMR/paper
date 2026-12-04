"""Draw a reproducible comparison of exact unit-input thermal responses."""

from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.font_manager import FontProperties, findfont
from matplotlib.ticker import FuncFormatter
import numpy as np

from reconstruct import HERE, GPU, DLA, Response, candidates

STYLES = {
    "frozen": ("#4B4B4B", "-", "Frozen", "冻结模型"),
    "capacity_redistributed": ("#28678E", "--", "Redistributed capacity", "热容重分布"),
    "geometric_mid": ("#107668", "-.", "Geometry-based candidate", "几何候选"),
}


def render(lang):
    font_name = "SimSun" if lang == "zh" else "Times New Roman"
    try:
        findfont(font_name, fallback_to_default=False)
        font = FontProperties(family=font_name)
    except ValueError:
        font = FontProperties(family="Noto Serif CJK SC" if lang == "zh" else "DejaVu Serif")
    plt.rcParams.update({"font.family": font.get_name(), "font.size": 10, "axes.spines.top": False,
                        "axes.spines.right": False, "svg.fonttype": "none", "svg.hashsalt": "orin-thermal", "axes.unicode_minus": False})
    fig, panels = plt.subplots(2, 2, figsize=(8, 5.6), sharex=True)
    x = np.geomspace(.001, 16., 400)
    changes = ((GPU, 1), (DLA, 1), (DLA-GPU, 2), (GPU, 4))
    titles = (("GPU self-heating", "DLA-to-GPU coupling", "DLA after GPU-to-DLA transfer", "TTP after GPU step"),
              ("GPU 自热", "DLA 至 GPU 交叉响应", "GPU 向 DLA 迁移后的 DLA", "GPU 阶跃下的 TTP"))
    z = np.zeros(6)
    found = {row.name:row for row in candidates(("maxn","1"))}
    for i, (ax, (input_w, node)) in enumerate(zip(panels.flat, changes)):
        for name,(color,style,en,zh) in STYLES.items():
            exact = Response(found[name])
            ax.plot(x, [exact.advance(z,input_w,t)[node] for t in x], c=color, ls=style,
                    lw=1.5, label=zh if lang == "zh" else en)
        ax.set_xscale("log")
        ax.set_xlim(.001,16)
        ax.set_ylim(bottom=0)
        ax.set_title(f"({chr(97+i)}) {titles[lang=='zh'][i]}", loc="left", fontproperties=font, fontsize=10)
        ax.grid(True, which="major", linewidth=.42, alpha=.32)
        ax.set_xticks([.001,.01,.1,1,10])
        ax.xaxis.set_major_formatter(FuncFormatter(lambda x,_: f"{x:g}"))
        if i%2 == 0:
            ax.set_ylabel("温升（K）" if lang == "zh" else "Temperature rise (K)", fontproperties=font)
        if i>=2:
            ax.set_xlabel("时间（s，对数刻度）" if lang == "zh" else "Time (s, logarithmic)", fontproperties=font)
    handles, labels = panels[0,0].get_legend_handles_labels()
    fig.legend(handles, labels, loc="lower center", ncol=3, frameon=False, prop=font,
               bbox_to_anchor=(.5,.006))
    fig.subplots_adjust(left=.11,right=.97,bottom=.18,top=.93,wspace=.27,hspace=.35)
    out = HERE/"figures"
    out.mkdir(exist_ok=True)
    metadata = {"Date":None}
    vector = out/f"unit_thermal_responses_{lang}.svg"
    fig.savefig(vector, metadata=metadata)
    svg = vector.read_text(encoding="utf8")
    vector.write_text("\n".join(line.rstrip() for line in svg.splitlines())+"\n", encoding="utf8", newline="\n")
    fig.savefig(out/f"unit_thermal_responses_{lang}.png", dpi=300)
    plt.close(fig)


if __name__ == "__main__":
    for language in ("zh", "en"):
        render(language)
