"""Create the decision report and reproducible, vector comparison figures."""
import json
from statistics import mean, median

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

COLORS = ("#466b97", "#358878")
MARKERS = ("o", "D")
plt.rcParams.update({"font.family": "serif", "font.serif": ["DejaVu Serif"],
                     "font.size": 10, "axes.spines.top": False, "axes.spines.right": False,
                     "svg.fonttype": "none", "axes.labelpad": 8})


def save(fig, out, name):
    fig.savefig(out/(name+".svg"), bbox_inches="tight")
    fig.savefig(out/(name+".png"), dpi=300, bbox_inches="tight")
    plt.close(fig)


def figures(out, flows, attempts, hot_gate):
    directory = out/"figures"
    directory.mkdir()
    fig, ax = plt.subplots(figsize=(7, 3.4), layout="constrained")
    for j, arm in enumerate(("A", "B")):
        values, labels = [], []
        for deadline in (200, 300):
            cases = [f for f in flows if f["deadline_ms"] == deadline]
            for field, total in ((f"safe_{arm}", len(cases)*3), (f"reliable_{arm}", len(cases))):
                n = sum(f[field] for f in cases)
                values.append(100*n/total)
                labels.append(f"{n}/{total}")
        bars = ax.bar([x+(.19 if j else -.19) for x in range(4)], values, .36,
                      color=COLORS[j], label=arm, edgecolor="#293341", linewidth=.65)
        ax.bar_label(bars, labels=labels, padding=4)
    ax.set_xticks(range(4), ["200 ms\nRuns", "200 ms\nFlows", "300 ms\nRuns", "300 ms\nFlows"])
    ax.set(ylim=(0, 117), ylabel="Coverage (%)", title="Safe deliveries and reliable flows")
    ax.set_yticks(range(0, 101, 20))
    ax.legend(frameon=False, loc="lower right")
    save(fig, directory, "safe_coverage")

    done = [a for a in attempts if a["after_peak_C"] is not None]
    fig, ax = plt.subplots(figsize=(7, 3.5), layout="constrained")
    if done:
        grid = sorted({(a["deadline_ms"], a["flow"]) for a in done})
        labels = [f"{v} ms / {f}" for v, f in grid]
        for a in done:
            y = grid.index((a["deadline_ms"], a["flow"]))+(a["rep"]-2)*.15+(a["rank"]-2)*.032
            x, z = a["before_peak_C"], a["after_peak_C"]
            color = COLORS[1] if a["recovered"] else "#815746"
            ax.plot([x, z], [y, y], color=color, lw=1)
            ax.plot(x, y, "o", mfc="white", mec=color, ms=4)
            ax.plot(z, y, "D", color=color, ms=4)
        ax.axvline(80, linestyle="--", color="#333333", lw=.9)
        ax.set_yticks(range(len(grid)), labels)
        ax.plot([], [], "o", mfc="white", mec="#444", ms=4, label="Before")
        ax.plot([], [], "D", color="#444", ms=4, label="After")
        ax.plot([], [], "--", color="#333", lw=.9, label="80 °C limit")
        ax.legend(frameon=False, loc="upper center", bbox_to_anchor=(.5, -.18), ncol=3)
    else:
        before, after = hot_gate["before_peak_C"], hot_gate["after_peak_C"]
        ax.plot([after, before], [0, 0], color=COLORS[1], lw=1.25)
        ax.plot(before, 0, "o", mfc="white", mec=COLORS[1], ms=7)
        ax.plot(after, 0, "D", color=COLORS[1], ms=7)
        for value, label in ((before, "Before"), (after, "After")):
            ax.annotate(f"{label}  {value:.3f} °C", (value, 0),
                        xytext=(0, 13), textcoords="offset points", ha="center",
                        bbox=dict(facecolor="white", edgecolor="none", pad=1.5))
        ax.axvline(80, linestyle="--", color="#333333", lw=.9, label="80 °C limit")
        ax.set(xlim=(min(before, after)-1.4, max(before, after)+1.4), ylim=(-.4, .65), yticks=[])
        ax.spines["left"].set_visible(False)
        ax.text(.5, .13, "Formal batch: no recovery triggered", transform=ax.transAxes,
                ha="center", color="#444")
        ax.legend(frameon=False, loc="upper left")
    title = "Temperature change after recovery" if done else "N10 fixed-mapping recovery in preflight"
    ax.set(xlabel="Continuous peak temperature upper bound (°C)", title=title)
    save(fig, directory, "recovery_peak")

    same = [f for f in flows if "delta_median_energy_pct" in f]
    fig, ax = plt.subplots(figsize=(7, 3.5), layout="constrained")
    for j, arm in enumerate(("A", "B")):
        ax.scatter(range(len(same)), [f[f"median_energy_J_{arm}"] for f in same],
                   color=COLORS[j], marker=MARKERS[j], s=30, label=arm, alpha=.9,
                   facecolors="none" if j else COLORS[j])
    ax.set_xticks(range(len(same)), [f"{f['deadline_ms']} / {f['flow']}" for f in same], rotation=40, ha="right")
    ax.set(ylabel="System energy (J)", title="Energy on jointly reliable flows",
           xlabel="Deadline (ms) / flow")
    ax.legend(frameon=False)
    save(fig, directory, "system_energy")


def report(out, cells, pairs, flows, attempts, resource):
    preflight = json.loads((out/"preflight.json").read_bytes())
    hot_gate = preflight["hot"]
    figures(out, flows, attempts, hot_gate)
    stats = {}
    table = []
    for limit in (200, 300):
        rr = [f for f in flows if f["deadline_ms"] == limit]
        line = dict(n=len(rr))
        for arm in ("A", "B"):
            line["safe"+arm] = sum(f["safe_"+arm] for f in rr)
            line["rel"+arm] = sum(f["reliable_"+arm] for f in rr)
        stats[limit] = line
        table.append(f"| {limit} ms | {line['safeA']}/{3*len(rr)} | {line['safeB']}/{3*len(rr)} | "
                     f"{line['relA']}/{len(rr)} | {line['relB']}/{len(rr)} |")
    x, y = stats[200], stats[300]
    gain = x["relB"]-x["relA"]
    hard = [p for p in pairs if p["deadline_ms"]==200]
    gained = [p for p in hard if p["safe_B"] and not p["safe_A"]]
    lost = [p for p in hard if p["safe_A"] and not p["safe_B"]]
    late = [p for p in hard if p["A_late_first"]]
    safe_rescues = sum(a["recovered"] for a in attempts)
    completed = sum(a["complete"] for a in attempts)
    triggered = sum(c["triggered"] for c in cells)
    tried = sum(a["attempted"] for a in attempts)
    normal = [p for p in pairs if p["deadline_ms"]==300]
    normal_resolved_higher = sum(p.get("certified_energy_change") == "B_higher" for p in normal)
    normal_loss = (y["relB"] < y["relA"] or y["safeB"] < y["safeA"]
                   or any(p["safe_A"] and not p["safe_B"] for p in normal))
    if not triggered:
        early = sum(c["safe"] and c["first_safe_s"] < 55 for c in cells)
        advice = (f"**本轮未观察到额外安全覆盖。** {early}/{len(cells)} 次正式运行在 55 秒前取得安全排程，"
                  "恢复分支没有触发。这批数据验证了新旧流程在已有安全初解时的表现，"
                  "尚无法估计无安全初解时的端到端恢复收益。当前证据支持保留正式版本，暂停进一步确认。")
    elif gain > 0 and not lost and not normal_loss and not normal_resolved_higher:
        advice = "困难工况的可靠覆盖提高，正常档未观测到覆盖或可区分的能耗退化。建议进入进一步确认。"
    elif gain > 0 and not normal_loss:
        advice = "困难工况的可靠覆盖提高，但仍有配对失败或可区分的正常档能耗增加，先核查损失发生在哪些流。"
    else:
        advice = "本轮证据不足以支持进入进一步确认。优先查看候选选择及最后五秒的机会成本。"
    body = [
        "# 第三章无安全初解时的调频恢复",
        "",
        advice,
        "",
        f"**200 ms 档的可靠覆盖为 {x['relA']}/{x['n']} → {x['relB']}/{x['n']}。** "
        f"改进版多交付 {len(gained)} 个配对中的安全排程，少交付 {len(lost)} 个。可靠流要求同一条任务流三次均交付安全排程。",
        "",
        "| 工况 | A 安全交付 | B 安全交付 | A 可靠流 | B 可靠流 |",
        "| --- | ---: | ---: | ---: | ---: |",
        *table,
        "",
        "## 恢复触发与最后五秒",
        "",
        f"恢复分支触发 {triggered} 次。提名 {len(attempts)} 个映射，实际尝试 {tried} 个，"
        f"完整结束 {completed} 个，其中 {safe_rescues} 个交付安全证书。一次运行可能恢复多个映射。",
        "",
    ]
    for flow in ("N10", "N11"):
        rr = [p for p in hard if p["flow"] == flow]
        counts = [sum(p["safe_"+a] for p in rr) for a in ("A", "B")]
        rr2 = [a for a in attempts if a["deadline_ms"]==200 and a["flow"]==flow and a["recovered"]]
        signal = min(rr2, key=lambda a: a["after_peak_C"], default=None)
        content = (f"峰温上界最低的一次恢复将 {signal['before_peak_C']:.3f} °C 降至 "
                   f"{signal['after_peak_C']:.3f} °C，期限余量从 {signal['before_slack_ms']:.3f} ms "
                   f"变为 {signal['after_slack_ms']:.3f} ms，系统能耗从 {signal['before_energy_J']:.3f} J "
                   f"变为 {signal['after_energy_J']:.3f} J。" if signal else "未观察到有效恢复证书。")
        if not any(p["triggered_B"] for p in rr):
            tt = [p["first_safe_s_"+arm] for p in rr for arm in ("A", "B") if p["safe_"+arm]]
            if tt:
                content = f"双方首次安全交付均落在 {min(tt):.2f}–{max(tt):.2f} 秒，恢复分支未触发。"
        body.append(f"- **{flow}** 安全交付 {counts[0]}/3 → {counts[1]}/3。{content}")
    late_note = (f"对照组在 55–60 秒内首次安全交付的短期限运行有 {len(late)} 次，"
                 f"其中 {sum(not p['safe_B'] for p in late)} 个配对的改进版最终未交付安全解。"
                 if late else "对照组在 55–60 秒内首次安全交付的短期限运行有 0 次。"
                 "本批没有观察到预留恢复时间的机会成本。")
    body += ["", late_note, "",
             f"独立预检重放一份历史 N10 超温排程。固定设备映射后，连续峰温上界从 "
             f"{hot_gate['before_peak_C']:.3f} °C 降至 {hot_gate['after_peak_C']:.3f} °C，"
             f"在 {hot_gate['completed_s']:.3f} 秒交付安全证书。该见证仅用于入口验证。",
             "", "## 能耗、交付时间与资源", ""]
    for limit in (200, 300):
        es = [p["delta_median_energy_pct"] for p in flows
              if p["deadline_ms"]==limit and "delta_median_energy_pct" in p]
        ts = [p["safe_time_delta_s"] for p in pairs if p["deadline_ms"]==limit and "safe_time_delta_s" in p]
        if es and all(p.get("energy_delta_pct") == 0 for p in pairs if p["deadline_ms"] == limit):
            body.append(f"- {limit} ms 的所有配对最终系统能耗逐次一致，共 {len(es)} 条共同可靠流。")
        elif es:
            body.append(f"- {limit} ms 共同可靠流共 {len(es)} 条，系统能耗逐流中位数的相对变化等权平均为 "
                        f"{mean(es):+.4f}%，范围 {min(es):+.4f}% 至 {max(es):+.4f}%。")
        if ts:
            body.append(f"- {limit} ms 的 {len(ts)} 个双方均安全的配对中，首次安全交付时间差 B−A 的中位数为 "
                        f"{median(ts):+.3f} 秒。")
    body += [
        f"- 90 次正式运行的名义预算为 5,400 秒。单元实际合计 CPU 时间 {resource['cell_cpu_s']:.2f} 秒，"
        f"计费墙钟之和 {resource['charged_cell_wall_s']:.2f} 秒，同机并行经过 {resource['elapsed_s']:.2f} 秒。"
        "预热、预检及离线整理单独处理。",
        "",
        "运行采用 Linux runner。与历史 WSL 批次的 55 秒位置可能不同，本结论以本次同机同核配对为准。",
        "",
        "[逐流结果](flows.csv) · [逐次配对](pairs.csv) · [恢复前后数据](recovery_attempts.csv) · "
        "[资源账本](resources.json) · [预检证据](preflight.json) · [物理分片与日志](physical) · [复现](../REPRODUCE.md)",
        "",
        "[覆盖率](figures/safe_coverage.svg) · [恢复峰温图](figures/recovery_peak.svg) · [能耗对比](figures/system_energy.svg)",
        "",
    ]
    (out/"REPORT_zh.md").write_text("\n".join(body), encoding="utf-8")
