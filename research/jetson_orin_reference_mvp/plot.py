"""Draw paper-style summaries from the archived validation tables."""

import argparse
import csv
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager
import numpy as np

HERE = Path(__file__).resolve().parent
BLUE, TEAL, GRAY, INK = "#3B638B", "#438879", "#A2A9B0", "#30363C"
GROUPS = {"all_gpu": ("全 GPU", BLUE, "o"), "all_dla": ("全 DLA", GRAY, "s"),
          "mixed": ("混合映射", TEAL, "^")}


def style():
    names = {font.name for font in font_manager.fontManager.ttflist}
    preferred = [name for name in ("Times New Roman", "SimSun", "Noto Serif CJK SC") if name in names]
    if not {"SimSun", "Noto Serif CJK SC"} & names:
        raise RuntimeError("Install SimSun or Noto Serif CJK SC to render Chinese labels")
    plt.rcParams.update({"font.family": preferred + ["DejaVu Serif"], "font.size": 10,
                         "axes.spines.top": False, "axes.spines.right": False,
                         "axes.linewidth": 0.7, "axes.unicode_minus": False,
                         "axes.labelcolor": INK, "xtick.color": INK, "ytick.color": INK,
                         "grid.color": "#D8DCE0", "grid.linewidth": 0.55,
                         "pdf.fonttype": 42, "ps.fonttype": 42, "svg.fonttype": "none", "svg.hashsalt": "orin-reference-mvp",
                         "figure.facecolor": "white"})


def read(directory, name):
    with (directory / (name + ".csv")).open(encoding="utf-8", newline="") as file:
        return list(csv.DictReader(file))


def save(fig, directory, filename):
    for suffix in ("pdf", "svg", "png"):
        path = directory / (filename + "." + suffix)
        fig.savefig(path, dpi=300, metadata={"Date": None} if suffix == "svg" else None)
        if suffix == "svg":
            lines = path.read_bytes().splitlines()
            path.write_bytes(b"\n".join(line.rstrip() for line in lines) + b"\n")
    plt.close(fig)


def capacity_energy(directory, destination):
    table = read(directory, "capacity")
    fig, (capacity, energy) = plt.subplots(1, 2, figsize=(8.7, 3.35), layout="constrained")
    width = 0.22
    x = np.arange(4)
    for index, (mapping, (label, color, _)) in enumerate(GROUPS.items()):
        row = next(r for r in table if r["task_at_60"] == "A" and r["b_rate"] == "100"
                   and r["mapping_group"] == mapping and r["frequency_group"] == "max_max"
                   and r["objective"] == "min_bottleneck")
        utilization = [100 * float(row[f"{resource}_util"]) for resource in ("pre", "post", "gpu", "dla")]
        capacity.bar(x + (index - 1) * width, utilization, width, label=label, color=color)
        for load_index, b_rate in enumerate(("20", "60", "100")):
            best = next(r for r in table if r["task_at_60"] == "A" and r["b_rate"] == b_rate
                        and r["mapping_group"] == mapping and r["frequency_group"] == "grid"
                        and r["objective"] == "min_w_given_capacity_budget")
            pos = load_index + (index - 1) * width
            if best["avg_70_w"]:
                energy.bar(pos, float(best["avg_70_w"]), width, color=color)
            else:
                energy.text(pos, 1.5, "×", ha="center", color=INK, fontsize=11)
    capacity.axhline(100, color=INK, ls="--", lw=0.85)
    capacity.set_xticks(x, ("CPU 前处理", "CPU 后处理", "GPU", "DLA"))
    capacity.set(ylim=(0, 345))
    capacity.set_title("(a) B = 100 次/s 的容量", pad=18)
    energy.set_xticks(np.arange(3), ("20", "60", "100"))
    energy.set(xlabel="B 类到达率 (次/s)", ylim=(0, 57))
    energy.set_title("(b) 通过容量和 60 W 筛选的方案", pad=18)
    for axis, label in ((capacity, "资源占用率 (%)"), (energy, "最低平均模块功耗 (W)")):
        axis.text(0, 1.013, label, transform=axis.transAxes, ha="left", va="bottom", fontsize=9)
    for axis in (capacity, energy):
        axis.set_axisbelow(True)
        axis.grid(axis="y")
    capacity.legend(frameon=False, ncols=3, fontsize=9, loc="upper left", handlelength=1.1)
    energy.text(0.03, 0.90, "×  无通过筛选的配额", transform=energy.transAxes, fontsize=9)
    save(fig, destination, "capacity_energy")


def thermal_response(directory, destination):
    table = read(directory, "thermal_trace")
    fig, axes = plt.subplots(1, 2, figsize=(8.7, 3.25), sharey=True, layout="constrained")
    for axis, scenario, title in zip(axes, ("nominal", "joint_cooling"),
                                     ("(a) 标称散热", "(b) 较弱散热与热源集中")):
        base = [r for r in table if r["scenario"] == scenario and r["policy"] == "power_min"
                and r["ambient_c"] == "45" and r["phase"] != "sustained"]
        for nodes, color, line, label in (("4", BLUE, "-", "四节点"), ("5", TEAL, "--", "五节点")):
            rows = [r for r in base if r["nodes"] == nodes]
            axis.plot([float(r["time_s"]) for r in rows], [float(r["max_junction_c"]) for r in rows],
                      color=color, ls=line, lw=1.55, label=label)
        axis.axhline(80, color=INK, ls=":", lw=1.0, label="研究温限")
        axis.axvline(120, color=GRAY, lw=0.65)
        axis.axvline(240, color=GRAY, lw=0.65)
        axis.set(xlim=(0, 600), ylim=(44, 89), xlabel="连续仿真时间 (s)")
        axis.set_title(title, pad=17)
        axis.set_xticks(np.arange(0, 601, 120))
        axis.grid(axis="y")
        for x, text in ((60, "轻载"), (180, "重载"), (420, "轻载")):
            axis.text(x, 86.5, text, ha="center", color=INK, fontsize=9)
    axes[0].text(0, 1.015, "最高节点温度 (°C)", transform=axes[0].transAxes,
                 ha="left", va="bottom", fontsize=9)
    axes[0].legend(frameon=False, loc="center right", bbox_to_anchor=(0.985, 0.655),
                   fontsize=9, handlelength=1.8)
    save(fig, destination, "thermal_response")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results", type=Path, default=HERE / "results")
    parser.add_argument("--figures", type=Path, default=HERE / "figures")
    args = parser.parse_args()
    args.figures.mkdir(parents=True, exist_ok=True)
    style()
    capacity_energy(args.results, args.figures)
    thermal_response(args.results, args.figures)
