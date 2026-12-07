"""Vector figures for the registered regression and actual wall-clock trials."""

import argparse
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
from matplotlib import font_manager, pyplot as plt
import numpy as np

from analyze5 import table


STYLES = {
    "frozen": ("#484848", "--", "s", "第三章"),
    "selected": ("#224f67", "-", "o", "第五轮"),
    "zhou": ("#876c50", ":", "^", "Zhou 平台适配"),
    "cauws_joint": ("#47726b", "-.", "D", "CAuWS ＋全流调频"),
}


def save(fig, prefix, out, preview):
    fig.savefig(out / f"{prefix}.pdf", bbox_inches="tight", facecolor="white")
    fig.savefig(preview / f"{prefix}.png", dpi=320, bbox_inches="tight", facecolor="white")
    plt.close(fig)


def coverage(rows, out, preview):
    fig, axes = plt.subplots(2, 2, figsize=(7.1, 4.7), sharey=True, layout="constrained")
    handles = {}
    for row, phase in enumerate(("flow", "cold")):
        for col, (stat, denominator, title) in enumerate((
                ("safe", "runs", "预算内获得安全证书"),
                ("returned_hit_1pct", "reference_count", "按时交付且达 1% 容差"))):
            ax = axes[row, col]
            for arm, (color, line, mark, label) in STYLES.items():
                values = sorted((float(r["budget_s"]), 100*int(r[stat])/int(r[denominator]))
                                for r in rows if r["batch"] == phase and r["arm"] == arm and int(r[denominator]))
                if values:
                    x, y = zip(*values)
                    handles[label], = ax.plot(x, y, color=color, linestyle=line, marker=mark,
                                                markersize=4, linewidth=1.25)
                    ax.set_xticks(x)
            ax.set_ylim(-3, 105)
            ax.set_title(title)
            ax.set_xlabel(("连续流" if phase == "flow" else "冷启动") + "墙钟预算 / s")
            ax.grid(axis="y", color="#dddddd", linewidth=.6)
        axes[row, 0].set_ylabel("比例 / %")
    fig.legend(handles.values(), handles.keys(), loc="outside upper center", ncols=2, frameon=False)
    save(fig, "wall_budget_coverage", out, preview)


def regression(rows, out, preview):
    fig, axes = plt.subplots(1, 2, figsize=(7.05, 2.65), layout="constrained")
    panels = ("formal", "thermal", "mixed_thermal", "prior_holdout", "new_holdout")
    marks = ("正式", "临界", "热压力", "既有留出", "七场景")
    finite = [float(r["final_gap_pct"]) for r in rows if r["final_gap_pct"]]
    domain = min(finite)-.04, max(finite)+.04
    for arm, color, line, label in (("native_mix", "#866b4d", ":", "第四轮原型"),
                                    ("selected", "#224f67", "-", "第五轮完整搜索")):
        cohort = [r for r in rows if r["arm"] == arm]
        differences = sorted(float(r["final_gap_pct"]) for r in cohort if r["final_gap_pct"])
        if differences:
            x = [domain[0], *differences, domain[1]]
            y = [0., *(np.arange(1, len(differences)+1)*100/len(differences)), 100.]
            axes[0].step(x, y, where="post",
                         color=color, linestyle=line, linewidth=1.25, label=label)
    axes[0].axvline(.25, color="#777777", linestyle="--", linewidth=.8)
    axes[0].set_xlabel("相对第三章最终能耗差 / %")
    axes[0].set_ylabel("共同安全工况累计比例 / %")
    axes[0].legend(frameon=False, loc="lower right")
    selected = [r for r in rows if r["arm"] == "selected"]
    for i, panel in enumerate(panels):
        group = [r for r in selected if r["panel"] == panel]
        n = len(group)
        if not n:
            continue
        for q, (column, condition, c, mark) in enumerate((
                ("frozen_status", "safe", "#555555", "s"), ("safe", "1", "#224f67", "o"))):
            m = sum(r[column] == condition for r in group)
            axes[1].plot(i+(q-.5)*.16, m/n*100, marker=mark, color=c, linestyle="none", markersize=5,
                         label=("第三章" if q == 0 else "第五轮") if i == 0 else None)
    axes[1].legend(frameon=False, loc="lower right")
    axes[1].set_xticks(range(len(panels)), marks, rotation=18, ha="right")
    axes[1].set_ylim(78, 103)
    axes[1].set_ylabel("安全覆盖率 / %")
    for ax in axes:
        ax.grid(axis="y", color="#dddddd", linewidth=.6)
    save(fig, "matrix_quality", out, preview)


def traces(conditions, events, out, preview):
    tags = ("D2_25", "four_mix_8", "ratio6_new", "PHHI@49.6")
    chosen = [r for r in conditions if r["batch"] == "flow" and float(r["budget_s"]) == 3 and r["tag"] in tags]
    histories = {}
    for row in chosen:
        pts = [(float(e["t"]), 100*(float(e["J"])/float(row["reference_J"])-1))
               for e in events if e["run"] == row["run"] and e["safe"] == "True" and float(e["t"]) <= 3]
        histories.setdefault((row["tag"], row["arm"]), []).append(pts)
    fig, axes = plt.subplots(2, 2, figsize=(7.1, 4.6), sharex=True, layout="constrained")
    legend = {}
    for ax, tag in zip(axes.flat, tags):
        observed = []
        for arm, (color, line, _, label) in STYLES.items():
            histories_for_arm = histories.get((tag, arm), [])
            if not histories_for_arm or not all(histories_for_arm):
                continue
            x = sorted({3., *(t for h in histories_for_arm for t, _ in h)})
            y = [[min((gap for t, gap in h if t <= point), default=np.inf) for point in x]
                 for h in histories_for_arm]
            values = np.median(y, axis=0)
            values[~np.isfinite(values)] = np.nan
            observed.extend(values[np.isfinite(values)])
            legend[label], = ax.step(x, values, where="post", color=color, linestyle=line, linewidth=1.25)
        if observed and max(observed) > 15:
            low, high = min(-.13, min(observed)-.1), max(observed)*1.15
            ax.set_yscale("symlog", linthresh=1.)
            ticks = [x for x in (-1, 0, .5, 1, 5, 20, 60) if low <= x <= high]
            ax.set_yticks(ticks, [f"{x:g}" for x in ticks])
            ax.set_ylim(low, high)
        ax.set_xlim(0., 3.)
        ax.axhline(1., color="#999999", linestyle=":", linewidth=.7)
        ax.set_title(tag.replace("@49.6", " · 49.6 °C"))
        ax.grid(axis="y", color="#e2e2e2", linewidth=.6)
    for ax in axes[:, 0]:
        ax.set_ylabel("相对冻结能耗差 / %")
    for ax in axes[-1]:
        ax.set_xlabel("连续求解墙钟时间 / s")
    if legend:
        fig.legend(legend.values(), legend.keys(), loc="outside upper center", ncols=2, frameon=False)
    save(fig, "energy_trajectories", out, preview)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("data", "output", "preview"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    args.preview.mkdir(parents=True, exist_ok=True)
    for font in (Path("C:/Windows/Fonts/simsun.ttc"), Path("C:/Windows/Fonts/times.ttf")):
        if font.exists():
            font_manager.fontManager.addfont(font)
    names = {font.name for font in font_manager.fontManager.ttflist}
    plt.rcParams.update({"font.family": [f for f in ("Times New Roman", "SimSun", "Noto Serif CJK SC", "DejaVu Serif") if f in names],
                         "font.size": 10, "legend.fontsize": 9, "axes.unicode_minus": False, "pdf.fonttype": 42,
                         "axes.spines.top": False, "axes.spines.right": False})
    coverage(table(args.data / "summary.csv"), args.output, args.preview)
    regression(table(args.data / "matrix.csv"), args.output, args.preview)
    import csv
    import gzip
    with gzip.open(args.data / "events.csv.gz", "rt", encoding="utf-8", newline="") as handle:
        traces(table(args.data / "conditions.csv"), list(csv.DictReader(handle)), args.output, args.preview)


if __name__ == "__main__":
    main()
