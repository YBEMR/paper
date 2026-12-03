"""Render publication figures and PNG previews from the saved numeric evidence."""

import matplotlib
matplotlib.use("Agg")
from matplotlib import font_manager
from matplotlib import pyplot as plt
from matplotlib.colors import BoundaryNorm, ListedColormap
from matplotlib.lines import Line2D
from matplotlib.patches import Patch
import numpy as np

from envelope import A_RATES, B_RATES, CASES, HERE, OUT
from evidence import csv_rows


FIG = HERE / "figures"
MODE = {"maxn": "MAXN", "mode40": "原生 40 W"}
YLABEL = "A 类到达率（次/s）"
XLABEL = "B 类到达率（次/s）"
BLUE, TEAL, OCHRE, GREY = "#246a9c", "#237c74", "#a46222", "#49525c"
COLORS = ["#d9edf1", "#dcc192", "#8599b0", "#eeeeee"]
CAPTIONS = ("最低能耗配额安全", "最低能耗超温，有安全替代", "常量配额无热安全解", "容量或功率不可行")


def style():
    names = {entry.name for entry in font_manager.fontManager.ttflist}
    chinese = next(x for x in ("SimSun", "Noto Serif CJK SC", "Microsoft YaHei") if x in names)
    western = "Times New Roman" if "Times New Roman" in names else "STIXGeneral"
    plt.rcParams.update({"font.family": [western, chinese], "font.size": 10,
                         "axes.unicode_minus": False, "pdf.fonttype": 42, "svg.fonttype": "none",
                         "svg.hashsalt": "orin32_service_envelope",
                         "axes.spines.top": False, "axes.spines.right": False, "axes.linewidth": .8,
                         "xtick.major.width": .75, "ytick.major.width": .75,
                         "savefig.facecolor": "white", "figure.facecolor": "white"})
    return western, chinese


def save_figure(fig, name):
    FIG.mkdir(exist_ok=True)
    for ext in ("pdf", "png"):
        fig.savefig(FIG / f"{name}.{ext}", dpi=320, facecolor="white")
    vector = FIG / f"{name}.svg"
    fig.savefig(vector, facecolor="white", metadata={"Date": None})
    lines = vector.read_text(encoding="utf8").splitlines()
    vector.write_text("\n".join(line.rstrip() for line in lines) + "\n", encoding="utf8", newline="\n")
    plt.close(fig)


def panels(w=7.8, h=5.2):
    fig, axes = plt.subplots(2, 2, figsize=(w, h), sharex=True, sharey=True)
    fig.subplots_adjust(left=.12, bottom=.20, right=.98, top=.92, wspace=.19, hspace=.36)
    return fig, axes.ravel()


def grid_axis(ax, index, mode, r):
    ax.set_title(f"({chr(97 + index)})  {MODE[mode]} · {float(r):.2f} K/W", fontsize=10.5, pad=7)
    ax.set_xticks([20, 40, 60, 80, 100, 110])
    ax.set_yticks(A_RATES)
    ax.set_xlim(19.5, 110.5)
    ax.set_ylim(10, 90)
    if index >= 2:
        ax.set_xlabel(XLABEL)
    if index % 2 == 0:
        ax.set_ylabel(YLABEL)


def classification(rows):
    fig, axs = panels()
    handles = [Patch(facecolor=color, edgecolor="#575e66", linewidth=.45, label=label)
               for color, label in zip(COLORS, CAPTIONS)]
    handles[1] = Line2D([], [], marker="D", linestyle="none", color="#58340f", markerfacecolor=COLORS[1],
                        markersize=5, label=CAPTIONS[1])
    for index, ((mode, r), ax) in enumerate(zip(CASES, axs)):
        lookup = {(int(row["a"]), int(row["b"])): row["category"] for row in rows
                  if (row["mode"], row["rpa"]) == (mode, r)}
        values = np.array([["ABCD".index(lookup[a, b]) for b in B_RATES] for a in A_RATES])
        cmap = ListedColormap(COLORS)
        ax.pcolormesh(np.arange(19.5, 111), np.arange(10, 91, 20), values, cmap=cmap,
                      norm=BoundaryNorm(np.arange(5) - .5, cmap.N), shading="flat")
        y, x = np.where(values == 1)
        ax.scatter(x + 20, np.array(A_RATES)[y], marker="D", s=4, c="#58340f", zorder=4)
        ax.hlines([30, 50, 70], 19.5, 110.5, colors="white", linewidth=.55, alpha=.9)
        grid_axis(ax, index, mode, r)
    fig.legend(handles=handles, loc="lower center", ncol=2, frameon=False,
               handlelength=1.55, columnspacing=2.2, bbox_to_anchor=(.54, .022))
    save_figure(fig, "load_classification")


def feasibility(rows, continuous):
    fig, axs = panels()
    handles = [Line2D([], [], color=BLUE, linewidth=1.5, label="97°C 稳态安全上界"),
               Line2D([], [], color=TEAL, linestyle="--", linewidth=1.3, label="99°C 后验稳态上界"),
               Line2D([], [], color=GREY, linestyle=":", linewidth=1.3, label="非热容量上界"),
               Line2D([], [], color=BLUE, marker="o", linestyle="none", markersize=4, label="暖入口找到安全配额"),
               Line2D([], [], color=OCHRE, marker="x", linestyle="none", markersize=4, label="暖入口未找到安全配额")]
    for index, ((mode, r), ax) in enumerate(zip(CASES, axs)):
        group = [row for row in rows if (row["mode"], row["rpa"]) == (mode, r)]
        for col, style, color, width in (("safe_quotas", "-", BLUE, 1.5), ("safe99_quotas", "--", TEAL, 1.3),
                                         ("admissible", ":", GREY, 1.3)):
            x = [max(int(row["b"]) for row in group if int(row["a"]) == a and int(row[col]) > 0) for a in A_RATES]
            ax.plot(x, A_RATES, ls=style, color=color, linewidth=width, zorder=2)
        for row in continuous:
            if (row["mode"], row["rpa"], row["entry"]) != (mode, r, "warm"):
                continue
            has = int(row["safe"]) > 0
            ax.scatter(int(row["b"]), int(row["a"]), marker="o" if has else "x", s=5,
                       color=BLUE if has else OCHRE, linewidths=.75, zorder=3)
        ax.grid(axis="y", linewidth=.55, alpha=.25)
        grid_axis(ax, index, mode, r)
    fig.legend(handles=handles, loc="lower center", ncol=3, frameon=False, fontsize=9, columnspacing=1.4,
               bbox_to_anchor=(.53, .018))
    save_figure(fig, "service_envelope")


def thermal_curves(traces, transitions):
    constant = [r for r in traces if r["entry"] == "warm"]
    varied = [r for r in transitions if r["entry"] == "warm" and r["flow"] == "boundary_reverse"]
    fig, axes = plt.subplots(2, 2, figsize=(7.8, 4.9), sharex=True)
    fig.subplots_adjust(left=.12, bottom=.21, right=.98, top=.92, wspace=.28, hspace=.27)
    groups = ((constant, "(a)  持续 A40/B73"), (varied, "(b)  A40/B73 → A40/B60"))
    for col, (rows, title) in enumerate(groups):
        seen = set()
        for tag, label, color, ls in (
            (("steady_minimum" if col == 0 else "ordinary"), "最低能耗配额" if col == 0 else "普通搜索", OCHRE, "-"),
            (("steady_safe_minimum" if col == 0 else "greedy"), "稳态安全替代" if col == 0 else "逐窗热优化", BLUE, "--"),
            (("finite_safe_minimum" if col == 0 else "phase_enumeration"), "有限流安全配额" if col == 0 else "分段配额枚举", TEAL, ":"),
        ):
            tag_match = next((s for s in {row["plan"] for row in rows} if tag in s.split("+")), None)
            if tag_match is None or tag_match in seen:
                continue
            seen.add(tag_match)
            data = [row for row in rows if row["plan"] == tag_match]
            data.sort(key=lambda r: float(r["time_s"]))
            x = [float(r["time_s"]) for r in data]
            for i, keys in enumerate((("cpu_c", "gpu_c", "dla_c"), ("ttp_c",))):
                y = [max(float(r[key]) for key in keys) for r in data]
                axes[i, col].plot(x, y, color=color, ls=ls, linewidth=1.45, label=label)
        axes[0, col].set_title(title, fontsize=10.5, pad=8)
        for i, limit in enumerate((97, 80)):
            ax = axes[i, col]
            ax.axhline(limit, color=GREY, linewidth=.75, alpha=.8)
            if col == 1:
                ax.axvline(8, color="#747981", ls="-.", linewidth=.8)
            ax.set_xlim(0, 16.3)
            ax.set_xticks([0, 4, 8, 12, 16])
            ax.grid(axis="y", linewidth=.55, alpha=.25)
    for i, y in enumerate(("局部热点（°C）", "导热板温度（°C）")):
        axes[i, 0].set_ylabel(y)
        lower = min(ax.get_ylim()[0] for ax in axes[i])
        upper = max(ax.get_ylim()[1] for ax in axes[i])
        for ax in axes[i]:
            ax.set_ylim(lower, upper)
            ax.set_yticks([91, 93, 95, 97] if i == 0 else [78, 79, 80])
    for ax in axes[1]:
        ax.set_xlabel("时间（s）")
    axes[1, 0].legend(loc="upper center", bbox_to_anchor=(.5, -.38), ncol=2, frameon=False, fontsize=9)
    axes[1, 1].legend(loc="upper center", bbox_to_anchor=(.5, -.38), ncol=2, frameon=False, fontsize=9)
    save_figure(fig, "warm_event_trajectories")


if __name__ == "__main__":
    print("Fonts:", *style())
    rows = csv_rows(OUT / "steady.csv")
    classification(rows)
    feasibility(rows, csv_rows(OUT / "constant_summary.csv"))
    thermal_curves(csv_rows(OUT / "constant_traces.csv.gz"), csv_rows(OUT / "transition_traces.csv.gz"))
