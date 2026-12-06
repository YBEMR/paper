"""Render paper-size vector PDFs and matching 300 dpi previews from published tables."""
import csv
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

HERE = Path(__file__).resolve().parent
PDF = HERE.parents[1] / "latex/figures/x1_p1_transfer"
PNG = HERE / "figures"
BLUE, TEAL, GRAY = "#345b7b", "#39756b", "#555555"


def rows(name):
    with (HERE / name).open(encoding="utf8", newline="") as stream:
        return list(csv.DictReader(stream))


def save(fig, name):
    for path in (PDF, PNG):
        path.mkdir(parents=True, exist_ok=True)
    fig.savefig(PDF / (name + ".pdf"), metadata={"CreationDate": None})
    fig.savefig(PNG / (name + ".png"), dpi=300)
    plt.close(fig)


def main():
    plt.rcParams.update({"font.family": ["Times New Roman", "SimSun"], "font.size": 10,
                         "pdf.fonttype": 42, "axes.spines.top": False, "axes.spines.right": False,
                         "axes.linewidth": .75, "lines.linewidth": 1.25, "axes.unicode_minus": False})
    data = rows("flows.csv")
    full = [r for r in data if r["arm"] == "Full"]
    bridge = {r["case"]: r for r in data if r["arm"] == "SharedDP"}
    fig, ax = plt.subplots(figsize=(6.7, 2.85), layout="constrained")
    pos = np.arange(len(full))
    for offset, vals, color, marker, label in [
        (-.085, full, BLUE, "o", "P1 完整迁移"),
        (.085, [bridge[r["case"]] for r in full], TEAL, "s", "P1 候选 + X1 调频")]:
        y = [-float(r["saving_vs_X1_pct"]) for r in vals]
        ax.vlines(pos + offset, 0, y, color=color, lw=1)
        ax.scatter(pos + offset, y, s=27, marker=marker, facecolors="white", edgecolors=color,
                   label=label, zorder=3)
    ax.axhline(0, color=GRAY, lw=.75)
    ax.set_xticks(pos, [r["case"] for r in full], fontsize=9)
    ax.set_ylabel("相对冻结 X1 的能耗增幅 (%)")
    ax.legend(frameon=False, loc="upper right")
    save(fig, "energy")

    q11 = {r["case"]: float(r["saving_vs_X1_pct"]) for r in data if r["arm"] == "Q11"}
    ids = ["D1_25", "D2_25", "H1_25", "H2_25"]
    fig, ax = plt.subplots(figsize=(5.7, 2.8), layout="constrained")
    bars = ax.bar(np.arange(4), [q11[i] for i in ids], width=.52,
                  color=[BLUE, "white", "white", "white"], edgecolor=BLUE)
    ax.axhline(0, color=GRAY, lw=.75)
    ax.set_xticks(range(4), ["D1_25\n发现", "D2_25\n复验", "H1_25\n复验", "H2_25\n复验"])
    ax.set_ylabel("Q11 相对冻结 X1 的节能率 (%)")
    ax.set_ylim(-2.7, 1.05)
    ax.bar_label(bars, labels=[f"{q11[i]:+.3f}" for i in ids], padding=3, fontsize=9)
    save(fig, "shortlist")

    traces = rows("temperature_traces.csv")
    fig, axes = plt.subplots(2, 2, figsize=(6.7, 3.8), sharex="col", layout="constrained")
    for col, cid in enumerate(["D1_25", "T1_3"]):
        group = {m: [r for r in traces if r["case"] == cid and r["method"] == m] for m in ("X1", "P1")}
        t = np.array([float(r["t_s"]) for r in group["X1"]])
        assert list(t) == [float(r["t_s"]) for r in group["P1"]]
        for node, color, ls in [("GPU", BLUE, "-"), ("DLA", TEAL, "--")]:
            baseline, migrated = [np.array([float(r[node + "_C"]) for r in group[m]]) for m in ("X1", "P1")]
            axes[0,col].plot(t, baseline, color=color, ls=ls, label=node)
            axes[1,col].plot(t, migrated - baseline, color=color, ls=ls)
        axes[0,col].set_title(cid, fontsize=10)
        axes[1,col].axhline(0, color=GRAY, lw=.7, zorder=0)
        axes[1,col].set_xlabel("时间 (s)")
    axes[0,0].legend(frameon=False, ncol=2, fontsize=8)
    axes[0,0].set_ylabel("X1 温度 (°C)")
    axes[1,0].set_ylabel("P1 迁移 − X1 (K)")
    save(fig, "temperature")


if __name__ == "__main__":
    main()
