"""Generate vector and raster figures directly from observed certificate records."""

import argparse
from collections import defaultdict
import csv
import gzip
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
from matplotlib import font_manager, pyplot as plt
import numpy as np

from run import HERE


STYLE = {"frozen": ("#424242", ":", "o", "第三章"),
         "round2": ("#8c694d", "-.", "^", "第二轮组合原型"),
         "complete": ("#205169", "-", "D", "完整候选"),
         "gradual": ("#3c6e65", "--", "s", "两级渐进")}


def read(data, name):
    path = data / name
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rt", encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def save(plot, name, out, pdf):
    plot.savefig(out / f"{name}.png", dpi=320, bbox_inches="tight", facecolor="white")
    plot.savefig(pdf / f"{name}.pdf", bbox_inches="tight", facecolor="white")
    plt.close(plot)


def trajectories(data, preview, pdf):
    events = defaultdict(list)
    runs = defaultdict(list)
    for r in read(data, "conditions.csv"):
        if not r["budget_s"] and r["batch"] != "new_ablation":
            runs[r["mode"], r["tag"], r["arm"]].append(r["run"])
    for r in read(data, "events.csv.gz"):
        if r["safe"] == "True" and r["reference_J"]:
            events[r["run"]].append((float(r["t"]), 100*(float(r["J"])/float(r["reference_J"])-1)))
    panels = {"cold": ("loose", "PHHI@49.6", "D2_25", "same_flow_22"),
              "flow": ("loose", "PHHI@49.6", "ratio_8", "four_mix_8", "ratio6_new", "mix6_new")}
    for mode, tags in panels.items():
        xmax = 23 if mode == "cold" else 8
        fig, axes = plt.subplots(2, len(tags)//2, figsize=(7.05, 4.65), layout="constrained", sharex=True)
        handles = {}
        for ax, tag in zip(axes.flat, tags):
            for arm, (color, ls, _, label) in STYLE.items():
                reps = runs[mode, tag, arm]
                if not reps:
                    continue
                times = sorted({0, xmax, *(t for rr in reps for t, _ in events[rr] if t <= xmax)})
                energies = np.median([[min((j for t, j in events[rr] if t <= tau), default=np.inf)
                                       for tau in times] for rr in reps], axis=0)
                energies[~np.isfinite(energies)] = np.nan
                if np.isfinite(energies).any():
                    handles[label], = ax.step(times, energies, color=color, linestyle=ls, linewidth=1.35, where="post")
            ax.set_title(tag.replace("@49.6", " · 49.6 °C"))
            ax.axhline(1, linewidth=.7, color="#9b9b9b", linestyle=":")
            ax.grid(axis="y", color="#e2e2e2", linewidth=.6)
            ax.set_xlim(0, xmax)
        for ax in axes[:, 0]:
            ax.set_ylabel("相对冻结能耗差 / %")
        for ax in axes[-1]:
            ax.set_xlabel("求解墙钟时间 / s")
        fig.legend(handles.values(), handles.keys(), loc="outside upper center", ncols=4, frameon=False)
        save(fig, f"energy_time_{mode}", preview, pdf)


def budgeted(data, preview, pdf):
    rows = [r for r in read(data, "budget_summary.csv") if r["panel"] == "all" and r["view"] == "budgeted"]
    fig, axes = plt.subplots(2, 2, figsize=(7.0, 4.7), sharey=True, layout="constrained")
    handles = {}
    for i, mode in enumerate(("cold", "flow")):
        for j, (num, den, title) in enumerate((("safe", "runs", "安全交付率"),
                                              ("hits_1pct", "known_quality", "1% 能耗容差达标率"))):
            ax = axes[i, j]
            budgets = sorted({float(r["cutoff_s"]) for r in rows if r["mode"] == mode})
            indices = np.arange(len(budgets))
            active = [arm for arm in STYLE if any(r["mode"] == mode and r["arm"] == arm for r in rows)]
            width = .21
            for k, (arm, hatch) in enumerate(zip(active, ("//", "", ".."))):
                color, _, _, label = STYLE[arm]
                selected = sorted((r for r in rows if (r["mode"], r["arm"]) == (mode, arm)),
                                  key=lambda r: float(r["cutoff_s"]))
                data_by_time = {float(r["cutoff_s"]): 100*int(r[num])/int(r[den]) for r in selected}
                handles[label] = ax.bar(indices + width*(k-(len(active)-1)/2),
                                        [data_by_time.get(t, np.nan) for t in budgets], width=width,
                                        facecolor=color, edgecolor="#292929", hatch=hatch, linewidth=.5)
            ax.set_title(title)
            ax.set_ylim(0, 108)
            ax.set_yticks((0, 25, 50, 75, 100))
            ax.set_xticks(indices, [f"{t:g}" for t in budgets])
            ax.set_xlabel(("冷进程" if i == 0 else "已初始化进程") + "墙钟预算 / s")
            ax.set_axisbelow(True)
            ax.grid(axis="y", color="#e2e2e2", linewidth=.6)
        axes[i, 0].set_ylabel("比例 / %")
    fig.legend(handles.values(), handles.keys(), loc="outside upper center", ncols=4, frameon=False)
    save(fig, "budgeted_coverage", preview, pdf)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=HERE / "data")
    parser.add_argument("--output", type=Path, default=HERE / "figures")
    parser.add_argument("--vector", type=Path, default=HERE.parent / "latex/figures" / HERE.name)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    args.vector.mkdir(parents=True, exist_ok=True)
    for font in (Path("C:/Windows/Fonts/simsun.ttc"), Path("C:/Windows/Fonts/times.ttf")):
        if font.exists():
            font_manager.fontManager.addfont(font)
    names = {font.name for font in font_manager.fontManager.ttflist}
    family = [n for n in ("Times New Roman", "SimSun", "Noto Serif CJK SC", "DejaVu Serif") if n in names]
    matplotlib.rcParams.update({"font.family": family, "font.size": 10, "legend.fontsize": 9,
                               "axes.spines.top": False, "axes.spines.right": False,
                               "axes.unicode_minus": False, "pdf.fonttype": 42, "ps.fonttype": 42})
    trajectories(args.data, args.output, args.vector)
    budgeted(args.data, args.output, args.vector)


if __name__ == "__main__":
    main()
