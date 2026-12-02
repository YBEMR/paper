"""Render figures from the registered geometry and archived numeric results."""

import argparse
import csv
import gzip
from pathlib import Path
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.colors import LinearSegmentedColormap, TwoSlopeNorm
from matplotlib.patches import FancyBboxPatch
import numpy as np

from thermal import AMBIENTS, EXTERNAL, HERE, LOADS, PROTOCOL

sys.path.insert(0, str(HERE.with_name("jetson_orin_reference_mvp")))
from plot import style as inherited_style

SERIES = {
    "mvp5": ("M1 原热网", "#687480", "--", "s"),
    "tdg_equal": ("M2 均分参考", "#305D86", "-", "o"),
    "tdg_shared": ("M3 公共发热参考", "#3B8173", "-.", "^"),
}
INK = "#30363C"
LIMIT = 80


def read(directory, name):
    with gzip.open(directory / (name + ".csv.gz"), "rt", encoding="utf-8", newline="") as file:
        return list(csv.DictReader(file))


def save(figure, directory, name):
    for suffix in ("png", "svg", "pdf"):
        file = directory / (name + "." + suffix)
        figure.savefig(file, dpi=300, metadata={"Date": None} if suffix == "svg" else None)
        if suffix == "svg":
            data = file.read_bytes()
            file.write_bytes(b"\n".join(line.rstrip() for line in data.splitlines()) + b"\n")
    plt.close(figure)


def schematic(directory):
    figure, axes = plt.subplots(2, 1, figsize=(8.6, 4.2), layout="constrained")
    for axis, corrected in zip(axes, (False, True)):
        locations = ((1, 2.35), (1, 1.5), (1, 0.65))
        axis.set(xlim=(0, 10.8), ylim=(0, 3.0))
        axis.axis("off")

        def node(x, y, title, color, width=1.47):
            axis.add_patch(FancyBboxPatch((x-width/2, y-0.26), width, 0.52,
                                         boxstyle="round,pad=0.015,rounding_size=0.07",
                                         fc=color, ec="#53616F", lw=0.8))
            axis.text(x, y, title, va="center", ha="center", fontsize=9.5)

        intermediate = 3.8
        ttp = 6.1 if corrected else intermediate
        sink, ambient = (8.1, 10.0) if corrected else (6.1, 8.3)
        for source, (x, y) in zip(("CPU", "GPU", "DLA"), locations):
            node(x, y, source, "#DCE8F3")
            axis.plot([x+.735, intermediate-.735], [y, 1.5], lw=0.9, color=INK)
        axis.text(2.6, 2.27, r"$R_l$" if corrected else "0.565 K/W", ha="center")
        if corrected:
            node(intermediate, 1.5, "公共内部", "#DCEDE8")
            axis.plot([intermediate+.735, ttp-.735], [1.5, 1.5], lw=0.9, color=INK)
            axis.text((intermediate+ttp)/2, 1.73, r"$R_c$", ha="center")
        node(ttp, 1.5, "TTP", "#F0F2F4")
        node(sink, 1.5, "散热器", "#F0F2F4")
        node(ambient, 1.5, "环境", "#FFFFFF")
        for first, second, label in ((ttp, sink, r"$0.2 R_{pa}$"), (sink, ambient, r"$0.8 R_{pa}$")):
            axis.plot([first+.735, second-.735], [1.5, 1.5], lw=0.9, color=INK)
            axis.text((first+second)/2, 1.75, label, ha="center", fontsize=9)
        axis.annotate("公共热源", (intermediate, 1.78), (intermediate, 2.55),
                      arrowprops={"arrowstyle": "->", "color": "#485A67", "lw": 0.9},
                      ha="center", va="center", fontsize=9)
        if corrected:
            axis.annotate("部分背景热源直达 TTP（旁路对照）", (ttp, 1.2), (6.9, .47),
                          arrowprops={"arrowstyle": "->", "color": "#63727B", "lw": .8, "linestyle": "--"},
                          ha="center", va="center", fontsize=9)
        axis.set_title("修正热网络" if corrected else "上一轮五节点热网络", loc="left", fontsize=10.5)
    save(figure, directory, "network")


def energy_temperature(results, directory):
    cloud = read(results, "plot_points")
    front = read(results, "pareto")
    figure, axes = plt.subplots(1, 3, figsize=(10.2, 3.55), sharey=True, sharex=True, layout="constrained")
    for axis, resistance in zip(axes, EXTERNAL):
        axis.axhline(LIMIT, color=INK, ls=":", lw=1, label="80°C 温限")
        for model, (label, color, line, marker) in SERIES.items():
            valid = lambda row: (row["model"] == model and float(row["rpa_k_per_w"]) == resistance
                                 and float(row["ambient_c"]) == 45 and int(row["b_rate"]) == 100
                                 and float(row.get("alpha_per_k", "0")) == 0
                                 and float(row.get("power_multiplier", "1")) == 1)
            selected = [row for row in cloud if valid(row)]
            optimal = [row for row in front if valid(row)]
            axis.scatter([float(row["energy_j"]) for row in selected],
                         [float(row["hotspot_c"]) for row in selected],
                         s=6, color=color, marker=marker, alpha=.16, linewidths=0)
            axis.plot([float(row["energy_j"]) for row in optimal],
                      [float(row["hotspot_c"]) for row in optimal],
                      marker=marker, color=color, ls=line, lw=1.1, ms=5, label=label)
        axis.set_title(f"外部热阻 {resistance:.2f} K/W", fontsize=10, pad=17)
        axis.grid(axis="y", linewidth=.5, alpha=.3)
        axis.set_xlabel("单窗模块能耗 (J)")
    axes[0].text(0, 1.012, "稳态峰值温度 (°C)", transform=axes[0].transAxes,
                 ha="left", va="bottom", fontsize=9)
    axes[0].legend(loc="upper left", fontsize=8, frameon=True, framealpha=.9,
                   borderpad=.25, labelspacing=.26, handlelength=1.6)
    save(figure, directory, "energy_temperature")


def joint_sensitivity(results, directory):
    grid = read(results, "steady_grid")
    select = {(r["model"], int(r["b_rate"]), float(r["ambient_c"]), float(r["rpa_k_per_w"])): r
              for r in grid if float(r["alpha_per_k"]) == 0 and float(r["power_multiplier"]) == 1}
    figure, axes = plt.subplots(3, 3, figsize=(8.5, 7), sharex=True, sharey=True, layout="constrained")
    cmap = LinearSegmentedColormap.from_list("margin", ["#B96A59", "#FFFDF8", "#53899E"])
    norm = TwoSlopeNorm(vmin=-6, vcenter=0, vmax=50)
    for i, (model, label_spec) in enumerate(SERIES.items()):
        for j, rate in enumerate(LOADS):
            axis = axes[i, j]
            values = np.array([[float(select[model, rate, a, r]["energy_margin_c"])
                                for r in EXTERNAL] for a in AMBIENTS])
            mapped = axis.imshow(values, cmap=cmap, norm=norm, origin="lower", aspect="auto")
            for y, ambient in enumerate(AMBIENTS):
                for x, resistance in enumerate(EXTERNAL):
                    row = select[model, rate, ambient, resistance]
                    mark = {"infeasible": " ×", "active_feasible": " *", "inactive": ""}[row["status"]]
                    value = values[y, x]
                    axis.text(x, y, f"{value:+.1f}{mark}", ha="center", va="center", fontsize=8.7,
                              color="white" if value > 33 or value < -9 else INK)
            if i == 0:
                axis.set_title(f"B = {rate} 次/s", fontsize=10)
            if j == 0:
                axis.set_ylabel(label_spec[0] + "\n环境温度 (°C)", fontsize=8.2,
                                rotation=0, ha="right", va="center", labelpad=7)
            if i == 2:
                axis.set_xlabel("外部热阻 (K/W)", fontsize=9)
            axis.set_xticks(range(3), [f"{r:.2f}" for r in EXTERNAL])
            axis.set_yticks(range(3), AMBIENTS)
            axis.tick_params(length=0)
            for edge in axis.spines.values():
                edge.set_visible(False)
    colorbar = figure.colorbar(mapped, ax=axes, pad=.025, shrink=.8)
    colorbar.set_label("最低能耗方案的温度余量 (°C)", fontsize=9)
    save(figure, directory, "ambient_cooling")


def history(results, directory):
    records = read(results, "sequence")
    figure, axes = plt.subplots(2, 2, figsize=(9.2, 5.75), sharex=True, sharey=True, layout="constrained")
    for j, resistance in enumerate((.58, .85)):
        axes[0, j].set_title(f"外部热阻 {resistance:.2f} K/W", fontsize=10)
        for i, target in enumerate(("hotspot_c", "internal_c")):
            axis = axes[i, j]
            for model, (label, color, line, _) in SERIES.items():
                rows = [r for r in records if r["model"] == model and float(r["ambient_c"]) == 45
                        and float(r["rpa_k_per_w"]) == resistance]
                field = "ttp_c" if target == "internal_c" and model == "mvp5" else target
                display_label = ("M1 TTP" if field == "ttp_c" else
                                 label[:2] + " 公共内部" if target == "internal_c" else label)
                axis.plot([float(r["t_s"]) for r in rows], [float(r[field]) for r in rows],
                          color=color, lw=1.3, ls=line, label=display_label)
                if target == "internal_c" and model == "tdg_equal":
                    axis.plot([float(r["t_s"]) for r in rows], [float(r["ttp_c"]) for r in rows],
                              color="#8C969D", lw=1.05, ls=":", label="M2 TTP")
            for mark in (120, 240):
                axis.axvline(mark, color="#BDC3CA", lw=.75)
            if i == 0:
                axis.axhline(80, color=INK, ls=":", lw=.85)
            else:
                axis.set_xlabel("连续时间 (s)")
            axis.grid(axis="y", alpha=.25)
            axis.set(xlim=(0, 600), ylim=(44, 89))
            axis.set_xticks([0, 120, 240, 360, 480, 600])
    axes[0, 0].set_ylabel("局部最高温度 (°C)")
    axes[1, 0].set_ylabel("公共节点温度 (°C)")
    axes[0, 0].legend(frameon=True, framealpha=.95, fontsize=8, loc="upper right")
    axes[1, 0].legend(frameon=False, fontsize=8, loc="upper right")
    save(figure, directory, "continuous_history")


def main(results, figures):
    inherited_style()
    plt.rcParams.update({"svg.hashsalt": "orin-thermal-validation", "svg.fonttype": "none"})
    figures.mkdir(parents=True, exist_ok=True)
    schematic(figures)
    energy_temperature(results, figures)
    joint_sensitivity(results, figures)
    history(results, figures)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results", type=Path, default=HERE / "results")
    parser.add_argument("--figures", type=Path, default=HERE / "figures")
    args = parser.parse_args()
    main(args.results, args.figures)
