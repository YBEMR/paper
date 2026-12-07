"""Plot only certificate times and budget outcomes recorded in the data files."""

import argparse
from collections import defaultdict
import csv
import gzip
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
from matplotlib import font_manager, pyplot as plt
import numpy as np

from experiment import HERE


STYLES = {"frozen": ("#454545", ":", "//", "第三章"),
          "complete": ("#8e6f4d", "-.", "..", "第三轮完整候选"),
          "native_mix": ("#224f67", "-", "", "保留原候选互补提名"),
          "wide_mix": ("#48736b", "--", "xx", "扩大候选互补提名")}


def read(data, name):
    path = data / name
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rt", encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def save(fig, name, preview, vector):
    fig.savefig(preview / f"{name}.png", dpi=320, bbox_inches="tight", facecolor="white")
    fig.savefig(vector / f"{name}.pdf", bbox_inches="tight", facecolor="white")
    plt.close(fig)


def trajectories(data, preview, vector):
    repetitions, events = defaultdict(list), defaultdict(list)
    for r in read(data, "conditions.csv"):
        if r["run_kind"] == "fixed" and r["batch"] != "mechanism":
            repetitions[r["mode"], r["tag"], r["arm"]].append(r["run"])
    for r in read(data, "events.csv.gz"):
        if r["safe"] == "True" and r["reference_J"]:
            events[r["run"]].append((float(r["t"]), 100*(float(r["J"])/float(r["reference_J"])-1)))
    samples = {"flow": ("D2_25", "four_mix_8", "ratio_8", "ratio6_new"),
               "cold": ("loose", "D2_25", "PHHI@49.6", "same_flow_23")}
    for mode, tags in samples.items():
        xmax = 8 if mode == "flow" else 22
        fig, axes = plt.subplots(2, 2, figsize=(7.15, 4.7), sharex=True, layout="constrained")
        handles = {}
        for ax, tag in zip(axes.flat, tags):
            for arm, (color, line, _, label) in STYLES.items():
                runs = repetitions[mode, tag, arm]
                if not runs:
                    continue
                xx = sorted({0., xmax, *(t for run in runs for t, _ in events[run] if t <= xmax)})
                yy = np.median([[min((gap for t, gap in events[run] if t <= q), default=np.inf)
                                  for q in xx] for run in runs], axis=0)
                yy[~np.isfinite(yy)] = np.nan
                if np.isfinite(yy).any():
                    handles[label], = ax.step(xx, yy, where="post", color=color, linestyle=line, linewidth=1.35)
            ax.set_title(tag.replace("@49.6", " · 49.6 °C"))
            ax.set_xlim(0., xmax)
            ax.axhline(1., color="#999999", linestyle=":", linewidth=.7)
            ax.grid(axis="y", color="#dfdfdf", linewidth=.6)
        for ax in axes[:, 0]:
            ax.set_ylabel("相对冻结能耗差 / %")
        for ax in axes[-1]:
            ax.set_xlabel("求解墙钟时间 / s")
        fig.legend(handles.values(), handles.keys(), loc="outside upper center", ncols=2, frameon=False)
        save(fig, f"energy_time_{mode}", preview, vector)


def coverage(data, preview, vector):
    rows = [r for r in read(data, "budget_summary.csv") if r["panel"] == "all" and r["run_kind"] == "soft"]
    fig, axes = plt.subplots(2, 2, figsize=(7.1, 4.6), sharey=True, layout="constrained")
    legend = {}
    for i, mode in enumerate(("flow", "cold")):
        mode_data = [r for r in rows if r["mode"] == mode]
        budgets = sorted({float(r["cutoff_s"]) for r in mode_data})
        arms = [arm for arm in STYLES if any(r["arm"] == arm for r in mode_data)]
        x = np.arange(len(budgets))
        for ax, numerator, denominator, name in zip(axes[i], ("safe", "hit_1pct"), ("runs", "quality_den"),
                                                    ("安全交付率", "1% 能耗容差达标率")):
            for j, arm in enumerate(arms):
                color, _, hatch, label = STYLES[arm]
                values = {float(r["cutoff_s"]): 100*int(r[numerator])/int(r[denominator])
                          for r in mode_data if r["arm"] == arm}
                legend[label] = ax.bar(x + .18*(j-(len(arms)-1)/2), [values.get(b, np.nan) for b in budgets],
                                       width=.18, color=color, edgecolor="#222222", hatch=hatch, linewidth=.45)
            ax.set_xticks(x, [f"{b:g}" for b in budgets])
            ax.set_ylim(0, 108)
            ax.set_yticks((0, 25, 50, 75, 100))
            ax.set_title(name, pad=4)
            ax.set_xlabel(("已初始化进程" if mode == "flow" else "冷进程") + "墙钟预算 / s")
            ax.set_axisbelow(True)
            ax.grid(axis="y", color="#dfdfdf", linewidth=.6)
        axes[i, 0].set_ylabel("比例 / %")
    fig.legend(legend.values(), legend.keys(), loc="outside upper center", ncols=2, frameon=False)
    save(fig, "soft_budget_coverage", preview, vector)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--data", type=Path, default=HERE / "data")
    ap.add_argument("--output", type=Path, default=HERE / "figures")
    ap.add_argument("--vector", type=Path, default=HERE.parent / "latex/figures" / HERE.name)
    args = ap.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    args.vector.mkdir(parents=True, exist_ok=True)
    for font in (Path("C:/Windows/Fonts/simsun.ttc"), Path("C:/Windows/Fonts/times.ttf")):
        if font.exists():
            font_manager.fontManager.addfont(font)
    names = {font.name for font in font_manager.fontManager.ttflist}
    plt.rcParams.update({"font.family": [font for font in ("Times New Roman", "SimSun", "Noto Serif CJK SC", "DejaVu Serif") if font in names],
                         "font.size": 10, "legend.fontsize": 9, "axes.unicode_minus": False,
                         "axes.spines.top": False, "axes.spines.right": False, "pdf.fonttype": 42})
    trajectories(args.data, args.output, args.vector)
    coverage(args.data, args.output, args.vector)


if __name__ == "__main__":
    main()
