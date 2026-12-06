"""Draw time–energy curves and budget-aware coverage from the committed CSV data."""

import argparse
from collections import defaultdict
import csv
import gzip
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
from matplotlib import font_manager, pyplot as plt
import numpy as np


HERE = Path(__file__).resolve().parent
STYLES = {"frozen": ("#404040", "-", "o", "第三章"),
          "cheap": ("#787878", ":", "o", "低成本前缀"),
          "late": ("#366279", "--", "s", "第一轮扩展后调频"),
          "early": ("#806145", "-.", "^", "第一轮提前调频"),
          "combined": ("#1c4e49", "-", "D", "第二轮组合原型")}


def read(folder, name):
    path = folder / name
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rt", encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def save(fig, stem, output, vector):
    fig.savefig(output / f"{stem}.png", dpi=320, bbox_inches="tight", facecolor="white")
    fig.savefig(vector / f"{stem}.pdf", bbox_inches="tight", facecolor="white")
    plt.close(fig)


def trajectories(data, output, vector):
    tags = ("loose", "PHHI@49.6", "ratio_8", "four_mix_8")
    runs = defaultdict(set)
    events = defaultdict(list)
    for r in read(data, "conditions.csv"):
        if r["batch"] not in ("cold_fixed", "raw_cold_baselines", "flow_fixed") or r["budget_s"]:
            continue
        runs[r["mode"], r["tag"], r["arm"]].add(r["run"])
    for row in read(data, "events.csv.gz"):
        match = row["mode"], row["tag"], row["arm"]
        if row["run"] in runs.get(match, ()) and row["safe"] == "True":
            events[row["run"]].append((float(row["t"]), (float(row["J"])/float(row["reference_J"])-1)*100))
    for mode, xmax in (("cold", 24.), ("flow", 10.)):
        fig, axes = plt.subplots(2, 2, figsize=(7.0, 4.8), layout="constrained", sharex=True)
        handles = {}
        for ax, tag in zip(axes.flat, tags):
            for arm, (color, line, _, label) in STYLES.items():
                repeats = sorted(runs.get((mode, tag, arm), ()))
                if not repeats:
                    continue
                xs = sorted({0., xmax, *(t for key in repeats for t, _ in events[key] if t <= xmax)})
                per_run = [[min((gap for t, gap in events[key] if t <= time), default=np.inf) for time in xs]
                           for key in repeats]
                ys = np.median(per_run, axis=0)
                ys[~np.isfinite(ys)] = np.nan
                if np.any(np.isfinite(ys)):
                    handles[label], = ax.step(xs, ys, where="post", color=color, linestyle=line,
                                               linewidth=1.25, label=label)
            ax.set_title(tag.replace("@49.6", " · 49.6 °C"), pad=4)
            ax.axhline(1., color="#aaaaaa", linewidth=.75, linestyle=":", zorder=0)
            ax.set_xlim(0, xmax)
            ax.grid(axis="y", linewidth=.5, color="#dddddd")
        for ax in axes[:, 0]:
            ax.set_ylabel("相对冻结能耗差 / %")
        for ax in axes[-1]:
            ax.set_xlabel("求解墙钟时间 / s")
        fig.legend(handles.values(), handles.keys(), loc="outside upper center", ncols=3, frameon=False)
        save(fig, f"energy_time_{mode}", output, vector)


def budgeted(data, output, vector):
    main = defaultdict(list)
    for row in read(data, "time_summary.csv"):
        if row["view"] == "budgeted" and row["arm"] in STYLES:
            main[row["mode"], row["arm"]].append(row)
    if not main:
        return
    fig, axes = plt.subplots(2, 2, figsize=(7.0, 4.6), layout="constrained", sharey=True)
    handles = {}
    for row_index, mode in enumerate(("cold", "flow")):
        for col, (numerator, denominator, title) in enumerate((
                ("safe", "runs", "安全交付率"), ("hits_1pct", "known_quality", "1% 能耗容差达标率"))):
            ax = axes[row_index, col]
            for arm, (color, line, marker, label) in STYLES.items():
                records = sorted(main[mode, arm], key=lambda row: float(row["cutoff_s"]))
                if records:
                    x = [float(r["cutoff_s"]) for r in records]
                    y = [100 * int(r[numerator])/int(r[denominator]) for r in records]
                    handles[label], = ax.plot(x, y, color=color, linestyle=line, marker=marker,
                                             linewidth=1.2, markersize=4, label=label)
            ax.set_title(title, pad=4)
            ax.set_ylim(-3, 106)
            ax.set_yticks([0, 25, 50, 75, 100])
            ax.grid(axis="y", linewidth=.5, color="#dddddd")
            ax.set_xlabel(("冷进程" if mode == "cold" else "已初始化进程") + "墙钟预算 / s")
        axes[row_index, 0].set_ylabel("比例 / %")
    fig.legend(handles.values(), handles.keys(), loc="outside upper center", ncols=3, frameon=False)
    save(fig, "budgeted_coverage", output, vector)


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
    family = [name for name in ("Times New Roman", "SimSun", "Noto Serif CJK SC", "DejaVu Serif") if name in names]
    matplotlib.rcParams.update({"font.family": family,
                               "font.size": 10, "axes.titlesize": 10, "axes.labelsize": 10,
                               "legend.fontsize": 9, "axes.spines.top": False, "axes.spines.right": False,
                               "axes.unicode_minus": False, "pdf.fonttype": 42, "ps.fonttype": 42})
    trajectories(args.data, args.output, args.vector)
    budgeted(args.data, args.output, args.vector)


if __name__ == "__main__":
    main()
