"""Render matched-arm confirmation figures and the LaTeX result table."""

import argparse
import csv
import gzip
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
from matplotlib import font_manager, pyplot as plt
import numpy as np

from confirm import ARMS, BUDGETS


STYLES = {
    "legacy_wait": ("#444444", "--", "s", "第三章增强"),
    "legacy_early": ("#497368", "-.", "D", "仅增加提前调频"),
    "complement_wait": ("#886c4e", ":", "^", "仅调整候选评价"),
    "protected_current": ("#224f67", "-", "o", "第四章正式配置"),
}


def table(path):
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rt", encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def style():
    for font in (Path("C:/Windows/Fonts/simsun.ttc"), Path("C:/Windows/Fonts/times.ttf")):
        if font.exists():
            font_manager.fontManager.addfont(font)
    installed = {font.name for font in font_manager.fontManager.ttflist}
    plt.rcParams.update({"font.family": [f for f in ("Times New Roman", "SimSun", "Noto Serif CJK SC", "DejaVu Serif") if f in installed],
                         "font.size": 10, "legend.fontsize": 9, "axes.unicode_minus": False, "pdf.fonttype": 42,
                         "axes.spines.top": False, "axes.spines.right": False})


def save(fig, name, vectors, preview):
    fig.savefig(vectors / (name+".pdf"), bbox_inches="tight", facecolor="white")
    fig.savefig(preview / (name+".png"), dpi=320, bbox_inches="tight", facecolor="white")
    plt.close(fig)


def deadlines(rows, vectors, preview):
    book = {(r["panel"], r["arm"], float(r["budget_s"])): r for r in rows}
    fig, axes = plt.subplots(2, 2, figsize=(7.08, 4.55), sharey=True, layout="constrained")
    legend = {}
    for column, panel in enumerate(("long", "tight")):
        for row, (metric, name) in enumerate((("safe", "预算前安全证书"), ("returned_hit_1pct", "按时返回且达 1%"))):
            ax = axes[row, column]
            for arm, (color, line, mark, text) in STYLES.items():
                values = [book[panel, arm, b] for b in BUDGETS]
                denominator = "runs" if metric == "safe" else "reference_count"
                rate = [100*int(r[metric])/int(r[denominator]) for r in values]
                legend[text], = ax.plot(BUDGETS, rate, color=color, linestyle=line, marker=mark, linewidth=1.2, markersize=4)
            ax.set_title(("长任务流" if panel=="long" else "紧期限") + " · " + name)
            ax.set_xticks(BUDGETS, ["0.75", "1.5", "3"])
            ax.set_ylim(-3, 105)
            ax.set_yticks((0, 25, 50, 75, 100))
            ax.grid(axis="y", color="#dedede", linewidth=.6)
            if column == 0:
                ax.set_ylabel("比例 / %")
            if row:
                ax.set_xlabel("独立求解墙钟预算 / s")
    fig.legend(legend.values(), legend.keys(), loc="outside upper center", ncols=2, frameon=False)
    save(fig, "matched_deadlines", vectors, preview)


def trajectories(data, vectors, preview):
    focus = ("heavy_8", "alternate_8@52.9", "mix6_new", "same_flow_19")
    runs = [r for r in table(data / "runs.csv") if r["budget_s"] == "3.0" and r["tag"] in focus]
    selected = {r["run"]: r for r in runs}
    histories = {key: [] for key in selected}
    for e in table(data / "events.csv.gz"):
        t = float(e["t"])
        run = selected.get(e["run"])
        if run and e["safe"] == "True" and t <= 3:
            histories[e["run"]].append((t, 100*(float(e["J"])/float(run["reference_J"])-1)))
    fig, axes = plt.subplots(2, 2, figsize=(7.08, 4.55), sharex=True, layout="constrained")
    handles = {}
    for ax, tag in zip(axes.flat, focus):
        observed = []
        for arm, (color, line, _, title) in STYLES.items():
            traces = [histories[r["run"]] for r in runs if r["arm"] == arm and r["tag"] == tag]
            if not traces or not all(traces):
                continue
            points = sorted({3., *(t for trace in traces for t, _ in trace)})
            values = np.median([[min((gap for t, gap in trace if t <= timestamp), default=np.inf)
                                 for timestamp in points] for trace in traces], axis=0)
            values[~np.isfinite(values)] = np.nan
            observed.extend(values[np.isfinite(values)])
            handles[title], = ax.step(points, values, where="post", color=color, linestyle=line, linewidth=1.15)
        ax.set_xlim(0, 3.)
        ax.axhline(1., color="#999999", linestyle=":", linewidth=.7)
        if observed and max(observed) > 12:
            low, high = min(-.17, min(observed)-.1), max(observed)*1.14
            ax.set_yscale("symlog", linthresh=1.)
            ticks = [y for y in (-1, 0, .5, 1, 5, 15, 40, 75) if low <= y <= high]
            ax.set_yticks(ticks, [f"{y:g}" for y in ticks])
            ax.set_ylim(low, high)
        ax.set_title(tag.replace("@52.9", " · 52.9 °C"))
        ax.grid(axis="y", color="#dedede", linewidth=.6)
    for ax in axes[:, 0]:
        ax.set_ylabel("相对冻结能耗差 / %")
    for ax in axes[-1]:
        ax.set_xlabel("求解墙钟时间 / s")
    if handles:
        fig.legend(handles.values(), handles.keys(), loc="outside upper center", ncols=2, frameon=False)
    save(fig, "matched_energy_time", vectors, preview)


def latex(rows, path):
    lookup = {(r["arm"], float(r["budget_s"])): r for r in rows if r["panel"] == "all"}
    lines = [r"\begin{tabular}{lccc}", r"\toprule",
             r"方法 & 0.75 s & 1.5 s & 3 s \\", r"\midrule"]
    for arm in ARMS:
        cells = []
        for b in BUDGETS:
            row = lookup[arm, b]
            cells.append(f'{row["hit_1pct"]}/{row["returned_hit_1pct"]}')
        lines.append(" & ".join([STYLES[arm][3], *cells]) + r" \\")
    lines.extend((r"\bottomrule", r"\end{tabular}"))
    path.write_text("\n".join(lines)+"\n", encoding="utf-8", newline="\n")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for field in ("data", "vectors", "preview", "latex"):
        p.add_argument(field, type=Path)
    args = p.parse_args()
    args.vectors.mkdir(parents=True, exist_ok=True)
    args.preview.mkdir(parents=True, exist_ok=True)
    style()
    rows = table(args.data / "summary.csv")
    deadlines(rows, args.vectors, args.preview)
    trajectories(args.data, args.vectors, args.preview)
    latex(rows, args.latex)


if __name__ == "__main__":
    main()
