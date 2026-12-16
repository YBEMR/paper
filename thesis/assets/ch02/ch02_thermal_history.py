"""Figure 2-9: single-node RC example from the author's section 2.5 draft."""

from math import exp
from pathlib import Path
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

AMBIENT = 25.0       # °C
INITIAL = 25.0       # °C
RESISTANCE = 5.0     # K/W
CAPACITANCE = 0.4    # J/K
SWITCH_TIME = 3.0    # s
END_TIME = 9.0       # s
HIGH_HISTORY = 6.0   # W
LOW_HISTORY = 2.0    # W
COMMON_POWER = 8.0   # W


def temperature(elapsed, entry_temperature, power):
    steady = AMBIENT + power * RESISTANCE
    return steady + (entry_temperature - steady) * exp(
        -elapsed / (RESISTANCE * CAPACITANCE)
    )


def trace(history_power, times):
    entry = temperature(SWITCH_TIME, INITIAL, history_power)
    return [
        temperature(t, INITIAL, history_power)
        if t <= SWITCH_TIME
        else temperature(t - SWITCH_TIME, entry, COMMON_POWER)
        for t in times
    ]


def draw(output):
    plt.rcParams.update({
        "font.family": ["Times New Roman", "SimSun"],
        "font.size": 10.5,
        "pdf.fonttype": 42,
        "axes.linewidth": 0.65,
        "xtick.major.width": 0.65,
        "ytick.major.width": 0.65,
    })
    figure, (power_ax, temp_ax) = plt.subplots(
        2, 1, sharex=True, figsize=(5.20, 2.92),
        gridspec_kw={"height_ratios": [1.0, 1.7]},
    )
    figure.subplots_adjust(left=0.15, right=0.965, bottom=0.161, top=0.82, hspace=0.30)
    samples = [i / 50 for i in range(int(END_TIME * 50) + 1)]
    for power, style in [(HIGH_HISTORY, "-"), (LOW_HISTORY, "--")]:
        power_ax.plot([0, SWITCH_TIME, SWITCH_TIME], [power, power, COMMON_POWER],
                      linestyle=style, color="black", linewidth=1.0)
        temp_ax.plot(samples, trace(power, samples), linestyle=style, color="black",
                     linewidth=1.05, label=f"前一场景 {int(power)} W")
    power_ax.plot([SWITCH_TIME, END_TIME], [COMMON_POWER, COMMON_POWER],
                  color="black", linewidth=1.0)
    for axis in (power_ax, temp_ax):
        axis.axvline(SWITCH_TIME, color="0.42", linestyle=(0, (2, 2)), linewidth=0.75,
                     zorder=0)
        axis.spines[["top", "right"]].set_visible(False)
        axis.tick_params(direction="out", length=3)
    power_ax.set(ylim=(0, 9.3), yticks=[2, 6, 8], ylabel="发热功率 / W")
    power_ax.text(SWITCH_TIME + 0.15, 0.85, "场景切换", va="bottom")
    temp_ax.set(xlim=(0, END_TIME), ylim=(24, 67), xticks=[0, 3, 6, 9],
                yticks=[25, 35, 45, 55, 65], xlabel="时间 / s", ylabel="温度 / °C")
    figure.align_ylabels([power_ax, temp_ax])
    figure.legend(*temp_ax.get_legend_handles_labels(), loc="upper center",
                  bbox_to_anchor=(0.55, 0.996), ncols=2, frameon=False)
    figure.savefig(output)
    plt.close(figure)


if __name__ == "__main__":
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).with_suffix(".pdf")
    draw(target)

