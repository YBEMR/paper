"""Make the registered-panel time/energy and budget coverage figures."""
import argparse
import csv
import os
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
from matplotlib import font_manager, pyplot as plt
from matplotlib.ticker import MaxNLocator

from study import HERE

STYLES = {
    "frozen": ("第三章", "#242424", "-", "o"),
    "reuse": ("第三章＋复用", "#785549", ":", "v"),
    "cheap": ("低成本前缀", "#667984", "--", "^"),
    "late": ("扩展后调频", "#3B6490", "-.", "s"),
    "early": ("提前调频", "#2B7C70", "-", "D"),
}
PANEL = ("PLLI", "D1_25", "heavy_8", "four_mix_8", "PHHI@49.6", "ratio_8")


def load(path):
    with path.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def configure():
    windows = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"
    candidates = (windows / "simsun.ttc", windows / "times.ttf")
    for font in candidates:
        if font.is_file():
            font_manager.fontManager.addfont(font)
    choices = ("SimSun", "Noto Serif CJK SC", "Source Han Serif SC", "STSong")
    installed = {f.name for f in font_manager.fontManager.ttflist}
    chinese = next((name for name in choices if name in installed), None)
    if chinese is None:
        raise RuntimeError("Install a Chinese serif font (SimSun or Noto Serif CJK SC)")
    matplotlib.rcParams.update({"font.family": ["Times New Roman", chinese],
                                "axes.unicode_minus": False, "pdf.fonttype": 42, "font.size": 9,
                                "axes.spines.top": False, "axes.spines.right": False})


def style(arm):
    label, color, line, marker = STYLES[arm]
    return dict(label=label, color=color, linestyle=line, marker=marker,
                markersize=3, linewidth=1.15)


def save(fig, filename, pdf, png):
    fig.savefig(pdf / f"{filename}.pdf", bbox_inches="tight")
    fig.savefig(png / f"{filename}.png", dpi=300, bbox_inches="tight")
    plt.close(fig)


def energy(figpath, preview, events, checkpoints):
    fig, axes = plt.subplots(2, 3, figsize=(7.15, 4.25), sharex=True)
    methods = ("frozen", "cheap", "late", "early")
    references = {r["tag"]: float(r["archive_J"]) for r in checkpoints if r["archive_J"]}
    legend = {}
    for label, ax in zip(PANEL, axes.flat):
        for arm in methods:
            safe = [r for r in events if r["tag"] == label and r["arm"] == arm and
                    r["safe"] == "True" and r["repeat"] == "1" and float(r["t"]) <= 40]
            previous = float("inf")
            x, y = [], []
            for row in safe:
                joules = float(row["J"])
                if joules < previous:
                    x.append(float(row["t"]))
                    y.append(100*(joules/references[label]-1))
                    previous = joules
            if x:
                line, = ax.step(x+[40], y+[y[-1]], where="post", markevery=list(range(len(x))),
                                **style(arm))
                legend[arm] = line
        ax.axhline(0, color="#9A9A9A", linewidth=.7, zorder=0)
        ax.set_title(label.replace("_", " "))
        ax.xaxis.set_major_locator(MaxNLocator(5, integer=True))
        ax.yaxis.set_major_locator(MaxNLocator(5))
        ax.set_xlim(0, 40)
        ax.grid(axis="y", color="#E0E0E0", linewidth=.5)
    fig.supxlabel("冷进程求解时间（s）", y=.105, fontsize=9)
    fig.supylabel("相对冻结能耗的变化（%）", x=.02, fontsize=9)
    if legend:
        fig.legend([legend[m] for m in methods if m in legend],
                   [STYLES[m][0] for m in methods if m in legend],
                   loc="lower center", ncol=4, frameon=False)
    fig.subplots_adjust(left=.10, right=.98, bottom=.20, top=.94, hspace=.32, wspace=.34)
    save(fig, "energy_time", figpath, preview)


def coverage(figpath, preview, data):
    fig, axes = plt.subplots(1, 2, figsize=(7.05, 2.75), sharex=True)
    settings = (("safe", "units", "安全交付率"), ("hit_1pct", "reference_units", "1% 容差达标率"))
    for ax, (value, denom, caption) in zip(axes, settings):
        for arm in STYLES:
            selected = [r for r in data if r["arm"] == arm]
            if selected:
                ax.plot([float(r["budget_s"]) for r in selected],
                        [100*int(r[value])/int(r[denom]) for r in selected], **style(arm))
        ax.set(xlabel="冷进程预算（s）", ylabel=f"{caption}（%）", ylim=(-4, 104))
        ax.yaxis.set_major_locator(MaxNLocator(6))
        ax.grid(axis="y", color="#E0E0E0", linewidth=.5)
    handles, labels = axes[0].get_legend_handles_labels()
    fig.legend(handles, labels, loc="lower center", ncol=5, frameon=False)
    fig.subplots_adjust(left=.10, right=.98, bottom=.30, top=.95, wspace=.36)
    save(fig, "budget_coverage", figpath, preview)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--data", type=Path, default=HERE / "data")
    p.add_argument("--pdf", type=Path, default=HERE.parent / "latex/figures/x1_ch4_efficiency_round1")
    p.add_argument("--preview", type=Path, default=HERE / "figures")
    args = p.parse_args()
    for directory in (args.pdf, args.preview):
        directory.mkdir(parents=True, exist_ok=True)
    configure()
    energy(args.pdf, args.preview, load(args.data / "events.csv"),
           load(args.data / "budget_by_case.csv"))
    coverage(args.pdf, args.preview, load(args.data / "budget_summary.csv"))


if __name__ == "__main__":
    main()

