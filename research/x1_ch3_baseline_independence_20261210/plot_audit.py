"""Draw paper-style figures directly from the audited CSV averages and pair rows."""
import csv

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.font_manager import findfont

from run_audit import HERE


OUT = HERE / "figures"
REPO_PDF = HERE.parent / "latex" / "figures" / HERE.name
PDF_OUT = REPO_PDF if REPO_PDF.is_dir() else OUT
PAIRS = HERE / "tables/formal_pairs.csv"
DEVELOPMENT = HERE / "tables/development.csv"
COMMON = {
    "CAuWS-based": "CAuWS",
    "Niknafs-based": "Niknafs",
    "CAuWS+joint": "CAuWS＋全流调频",
    "Niknafs+joint": "Niknafs＋全流调频",
}
NEW = {"cauws": "CAuWS 独立适配", "niknafs": "Niknafs 独立适配"}
COLORS = ("#385a72", "#303030")


def data(file):
    with file.open(encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def save(fig, name):
    fig.savefig(PDF_OUT / f"{name}.pdf")
    fig.savefig(OUT / f"{name}.png", dpi=240)
    plt.close(fig)


def format_axis(ax):
    ax.spines[["top", "right"]].set_visible(False)
    ax.set_axisbelow(True)
    ax.grid(axis="x", color=".88", linewidth=.45)
    ax.tick_params(width=.65, length=3)
    ax.axvline(0, color=".35", linewidth=.75, linestyle="--", zorder=1)


def shared_plot(records):
    fig, ax = plt.subplots(figsize=(6.25, 2.7), layout="constrained")
    y = list(range(len(COMMON), 0, -1))
    for i, ((key, label), position) in enumerate(zip(COMMON.items(), y)):
        group = [r for r in records if r["method"] == key]
        paired = [float(r["saving_pct"]) for r in group if r["saving_pct"]]
        ax.boxplot([paired], positions=[position], orientation="horizontal", widths=.45,
                   showfliers=False, patch_artist=True,
                   boxprops={"facecolor": "#e5ecf0" if i < 2 else "#ffffff",
                             "edgecolor": COLORS[0], "linewidth": .8},
                   medianprops={"linewidth": 1.0, "color": "#171717"},
                   whiskerprops={"linewidth": .7}, capprops={"linewidth": .7})
        # Plot all pairs, including sign changes near zero, with deterministic vertical offset.
        points = sorted(paired)
        offsets = np.tile([-.1, .05, .135, -.04, .09], (len(points)+4)//5)[:len(points)]
        ax.scatter(points, position+offsets, s=6, facecolors="none", edgecolors=COLORS[i//2],
                   linewidths=.45, alpha=.52, zorder=3)
    ax.set_yticks(y, list(COMMON.values()))
    ax.set_ylim(.55, 4.5)
    ax.set_xlabel("MixedPrefix 的配对能耗节省（%）")
    format_axis(ax)
    save(fig, "common_candidate_savings")


def independent_plot(records):
    fig, (top, bottom) = plt.subplots(
        2, 1, figsize=(6.25, 4.45), layout="constrained", sharex=True,
        gridspec_kw={"height_ratios": (3.3, 1)},
    )
    tags = list(dict.fromkeys(r["tag"] for r in records))
    index = {t:i+1 for i,t in enumerate(tags)}
    if len(tags) != 88:
        raise ValueError("Unexpected test matrix")
    markers = ("o", "s")
    seen = 0
    for i, (key, label) in enumerate(NEW.items()):
        group = [r for r in records if r["method"] == key]
        delivered = [r for r in group if r["saving_pct"]]
        seen += len(delivered)
        top.scatter([index[r["tag"]] for r in delivered], [float(r["saving_pct"]) for r in delivered],
                    s=15, marker=markers[i], facecolors="none", edgecolors=COLORS[i],
                    linewidth=.75, label=label)
        categories = {
            "safe": ("|", COLORS[i], "安全交付"),
            "no_safe_schedule_found": ("x", ".28", "未交付"),
            "invalid_history": ("+", ".25", "热史无效"),
            "proven_infeasible": ("d", ".2", "不可行见证"),
            "program_error": ("^", ".20", "程序异常"),
            "process_timeout": ("v", ".20", "进程超时"),
            "unrun": (".", ".66", "尚未运行"),
        }
        for status, (marker, color, description) in categories.items():
            points = [index[r["tag"]] for r in group if r["status"]==status]
            if points:
                bottom.scatter(points, [1-i]*len(points), s=12, marker=marker,
                               color=color, linewidth=.65, label=description)
    if not seen:
        plt.close(fig)
        return
    for ax in (top, bottom):
        ax.spines[["top","right"]].set_visible(False)
        ax.set_xlim(0, 89)
        ax.tick_params(width=.65, length=3)
    top.axhline(0, color=".35", linestyle="--", linewidth=.75)
    top.grid(axis="y", color=".88", linewidth=.45)
    top.set_axisbelow(True)
    top.set_ylabel("配对能耗节省（%）")
    top.legend(loc="best", frameon=False)
    bottom.set_yticks([1,0], list(NEW.values()))
    bottom.set_ylim(-.6, 1.6)
    bottom.set_xlabel("冻结正式工况序号")
    handles, labels = bottom.get_legend_handles_labels()
    unique = {label:handle for handle,label in zip(handles, labels)}
    bottom.legend(unique.values(), unique.keys(), loc="upper center", bbox_to_anchor=(.5, -.79),
                  frameon=False, ncol=min(4, len(unique)), columnspacing=1.3)
    save(fig, "independent_formal_comparison")


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    for font in ("Times New Roman", "SimSun"):
        findfont(font, fallback_to_default=False)
    plt.rcParams.update({"font.family": ["Times New Roman", "SimSun"], "font.size": 10,
                         "pdf.fonttype": 42, "axes.unicode_minus": False, "axes.linewidth": .7,
                         "legend.fontsize": 9, "savefig.facecolor": "white"})
    records = data(PAIRS)
    shared_plot(records)
    independent_plot(records)
