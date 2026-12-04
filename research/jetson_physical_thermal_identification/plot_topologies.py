"""Draw the three uncalibrated topology candidates."""
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D


HERE = Path(__file__).resolve().parent
MODELS = json.loads((HERE / "parameters.json").read_text(encoding="utf-8-sig"))["models"]
POSITIONS = {
    "L2": {"CPU": (.24, .74), "GPU": (.76, .74), "ambient": (.50, .25)},
    "L3": {"CPU": (.15, .76), "GPU": (.85, .76), "CVeq": (.50, .61),
           "ambient": (.50, .20)},
    "L6": {"CPU": (.50, .84), "GPU": (.50, .63), "CVeq": (.50, .42),
           "TTP": (.18, .63), "PCB": (.82, .63), "sink": (.18, .34),
           "ambient": (.5, .15)},
}
LABELS = {"CVeq": "CV equivalent", "TTP": "TTP", "PCB": "PCB", "sink": "Heat sink",
          "ambient": "Ambient", "CPU": "CPU", "GPU": "GPU"}
TITLES = {"L2": "(a) CPU and GPU", "L3": "(b) CPU, GPU and CV",
          "L6": "(c) Package and cooling paths"}

plt.rcParams.update({"font.family": "serif", "font.serif": ["Times New Roman", "DejaVu Serif"],
                     "font.size": 10, "pdf.fonttype": 42, "svg.fonttype": "none"})
fig = plt.figure(figsize=(6.8, 5.1), facecolor="white")
grid = fig.add_gridspec(2, 2, height_ratios=[.9, 1.1], hspace=.10, wspace=.05)
axes = [fig.add_subplot(grid[0, 0]), fig.add_subplot(grid[0, 1]), fig.add_subplot(grid[1, :])]

for ax, name in zip(axes, POSITIONS):
    topology = MODELS[name]
    positions = POSITIONS[name]
    for left, right in topology["links"]:
        x, y = zip(positions[left], positions[right])
        color = "#506679" if right != "ambient" else "#4F4F4F"
        ax.plot(x, y, color=color, linewidth=0.9,
                linestyle="--" if right == "ambient" else "-", zorder=1)
    for node, (x, y) in positions.items():
        fill = {"CPU": "#DCE8F3", "GPU": "#DCE8F3", "CVeq": "#F2F2F2",
                "ambient": "#FFFFFF"}.get(node, "#DCEDE8")
        ax.text(x, y, LABELS[node], ha="center", va="center", color="#171717",
                bbox={"boxstyle": "square,pad=.38", "facecolor": fill,
                      "edgecolor": "#343F48", "linewidth": .85}, zorder=2)
    ax.set(xlim=(0, 1), ylim=(0, 1))
    ax.text(.02, .96, TITLES[name], va="top", fontsize=10, fontweight="bold")
    ax.axis("off")

fig.legend(handles=[
    Line2D([0], [0], color="#506679", linewidth=.9, label="Internal conductance"),
    Line2D([0], [0], color="#4F4F4F", linewidth=.9, linestyle="--", label="Heat loss to ambient"),
], loc="lower center", bbox_to_anchor=(.5, .045), ncols=2, frameon=False)
fig.subplots_adjust(left=.04, right=.96, bottom=.13, top=.95)
for ext in ("pdf", "svg", "png"):
    fig.savefig(HERE / ("topologies." + ext), dpi=300)

svg = HERE / "topologies.svg"
svg_text = svg.read_text(encoding="utf-8")
svg.write_text(
    "\n".join(line.rstrip() for line in svg_text.splitlines()) + "\n",
    encoding="utf-8",
    newline="\n",
)
