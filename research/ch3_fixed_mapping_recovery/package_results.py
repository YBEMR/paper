"""Build tables, figures and lossless physical evidence from one completed run."""
import argparse
from collections import Counter
import csv
from fractions import Fraction
import json
from pathlib import Path
import tarfile
import subprocess
from time import perf_counter

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager
from matplotlib.ticker import MaxNLocator
import numpy as np

from archive import read, sha, sha_file, table, write


NODES = ("CPU1", "CPU2", "GPU", "NPU")
LABELS = dict(recovered="恢复安全", cooler_hot="降温后仍超温", warmer_hot="峰温升高",
              no_resolved_peak_change="峰温变化未分辨", out_of_model="超出模型定义域",
              timing_failure="时序失败", no_dp_path="无调频路径",
              timeout="超时", unresolved_certificate="认证未判定")
COLORS = dict(recovered="#087f71", cooler_hot="#4a70ad", warmer_hot="#cb6540")
plt.rcParams.update({"font.family": ["Noto Sans CJK SC", "DejaVu Sans"], "axes.unicode_minus": False,
                     "svg.fonttype": "path", "axes.spines.top": False, "axes.spines.right": False,
                     "axes.labelcolor": "#263345", "xtick.color": "#39495a", "ytick.color": "#39495a"})


def save_table(path, records):
    fields = list(dict.fromkeys(key for row in records for key in row))
    with path.open("w", newline="", encoding="utf8") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        writer.writerows(records)


def metrics(row, prefix, cert):
    if cert is None:
        return
    m = cert["metrics"]
    fields = dict(status=m["status"], peak_lo_C=max(m["peak_lo"]), peak_hi_C=max(m["peak_hi"]),
                  slack_ms=m["min_deadline_slack_ms"], energy_J=m["E_J"],
                  energy_lo_J=m["E_bounds"][0], energy_hi_J=m["E_bounds"][1], switch_count=m["switch_count"],
                  hotspot=NODES[m["hotspot"]], peak_time_s=m["peak_tick"][m["hotspot"]]/10000)
    for node, lo, hi in zip(NODES, m["peak_lo"], m["peak_hi"], strict=True):
        fields[f"{node}_peak_lo_C"] = lo
        fields[f"{node}_peak_hi_C"] = hi
    row.update({prefix + "_" + k:v for k,v in fields.items()})


def frequencies(plan):
    counts = Counter((u, k) for u, k, _ in plan["rows"][1::3])
    return {device: [counts[i, k] for k in range(count)] for device, i, count in (("GPU", 2, 10), ("NPU", 3, 3))}


def register_chinese_fonts(work):
    family = "Noto Sans CJK SC"
    try:
        font_manager.findfont(family, fallback_to_default=False)
    except ValueError:
        from fontTools.ttLib import TTFont
        cache = work / "plot-font-cache"
        cache.mkdir(exist_ok=True)
        for style in ("Regular", "Bold"):
            path, index = subprocess.check_output(
                ["fc-match", "-f", "%{file}\n%{index}", f"{family}:style={style}"], text=True
            ).splitlines()
            target = cache / f"noto-sc-{style}.otf"
            if not target.exists():
                with TTFont(path, fontNumber=int(index)) as font:
                    assert family in {entry.toUnicode() for entry in font["name"].names}
                    font.save(target)
            font_manager.fontManager.addfont(target)


def save_svg(fig, file):
    fig.savefig(file, metadata={"Date": None})
    file.write_text("\n".join(row.rstrip() for row in file.read_text().splitlines())+"\n", encoding="utf8")


def figures(out, rows, folders, runtime):
    dest = out / "figures"
    dest.mkdir(exist_ok=True)
    fig, ax = plt.subplots(figsize=(8.9, 7))
    ax.axvline(80, color="#8a4140", lw=1.2, ls="--", label="80°C 温限", zorder=1)
    conditions = {"D200": "200 ms 期限", "T45": "45°C 环境", "A70": "A 类占 70%"}
    groups = {}
    positions = []
    for i, row in enumerate(rows):
        name = f"{conditions[row['condition']]} · {row['flow']}"
        y = i + (len(groups) - (name in groups)) * .65
        positions.append(y)
        groups.setdefault(name, []).append(y)
    marked = set()
    for i, (row, y) in enumerate(zip(rows, positions, strict=True)):
        before, after = row["before_peak_hi_C"], row.get("after_peak_hi_C")
        ax.scatter(before, y, s=43, color="white", edgecolor="#5b6879", linewidth=1.3,
                   label="调频前" if i == 0 else None, zorder=4)
        if after is not None:
            outcome = row["outcome"]
            color = COLORS.get(outcome, "#5b6879")
            ax.plot([before, after], [y,y], c=color, lw=1.35, alpha=.75, zorder=2)
            ax.scatter(after, y, s=32, color=color, label=LABELS[outcome] if outcome not in marked else None,
                       zorder=5)
            marked.add(outcome)
    group_positions = list(groups.values())
    for left, right in zip(group_positions, group_positions[1:]):
        ax.axhline((left[-1]+right[0])/2, lw=.55, color="#e3e9ef")
    ax.set_yticks([np.mean(v) for v in group_positions], list(groups))
    ax.invert_yaxis()
    ax.xaxis.set_major_locator(MaxNLocator(11))
    ax.grid(axis="x", alpha=.19)
    ax.set_xlabel("整机连续峰温上界（°C）")
    ax.set_title("固定设备映射后，调频如何改变峰温", loc="left", fontsize=16, pad=15, fontweight="bold")
    ax.legend(loc="upper center", bbox_to_anchor=(.5, -.10), ncol=3, frameon=False, fontsize=8.5)
    ax.tick_params(axis="y", length=0)
    fig.subplots_adjust(left=.24, right=.96, bottom=.16, top=.9)
    save_svg(fig, dest / "peak_comparison.svg")
    plt.close(fig)

    profile = runtime / "scratch/four/research/chapter4_cross_analysis_v5/formal_runner/v1/p1/config"
    mhz = {2: {int(r["k"]):float(Fraction(r["MHz"])) for r in table(profile/"gpu_profiles.csv")
               if r["stage"]=="A.main"},
           3: {int(r["k"]):1000*float(Fraction(r["GHz"])) for r in table(profile/"cpu_npu_profiles.csv")
               if r["stage"]=="A.main" and r["domain"]=="npu"}}

    for candidate, title, slug in (
        ("D200-N10-1", "200 ms 期限 · 调频后恢复安全", "deadline_recovered"),
        ("T45-N01-1", "45°C 环境 · NPU 降温，GPU 峰温升高", "ambient_warmer"),
        ("A70-N11-1", "A 类占 70% · 峰温降低，仍超出温限", "mix_cooler"),
    ):
        if candidate not in folders or folders[candidate][1] is None:
            continue
        fig, axes = plt.subplots(2, 2, figsize=(10.6, 5.6), sharex="col")
        row = next(r for r in rows if r["id"] == candidate)
        for tag, folder, color in zip(("调频前","调频后"), folders[candidate], ("#566d85", "#d75b39"), strict=True):
            trace = np.load(folder / "trace.npz", allow_pickle=False)["events"]
            t = np.r_[trace[:,0], trace[-1,1]] / 10000
            cert = read(folder/"certificate.json")
            for i, (device, unit) in enumerate((("GPU",2), ("NPU",3))):
                ax = axes[0,i]
                ax.plot(t, np.r_[trace[:,14+unit], trace[-1,18+unit]], color=color, lw=1.03, label=tag)
                ax.set_title(device, loc="left", fontweight="bold")
                ax.axhline(80, color="#aa4147", alpha=.62, ls="--", lw=.95, zorder=0)
                ax.grid(alpha=.16)
                edges = [(end/10000, mhz[unit][new]) for _,end,u,_,new in cert["switches"] if u == unit]
                x = [0, *(e[0] for e in edges), t[-1]]
                y = [mhz[unit][0], *(e[1] for e in edges)]
                axes[1,i].step(x, y+[y[-1]], where="post", lw=1.05, color=color, label=tag, alpha=.9)
                axes[1,i].grid(alpha=.16)
                axes[1,i].set_xlabel("排程时间（秒）")
        axes[0,0].set_ylabel("事件边界温度（°C）")
        axes[1,0].set_ylabel("频率（MHz）")
        handles, labels = axes[0,0].get_legend_handles_labels()
        fig.legend(handles, labels, loc="upper right", bbox_to_anchor=(.94,.96), frameon=False, ncol=2)
        fig.suptitle(title, x=.075, ha="left", y=.955, fontsize=15, fontweight="bold")
        fig.text(.076,.885,f"整机连续峰温上界 {row['before_peak_hi_C']:.3f} → {row['after_peak_hi_C']:.3f}°C",
                 fontsize=10, color="#39495a")
        fig.subplots_adjust(top=.81, bottom=.12, wspace=.24, hspace=.22)
        save_svg(fig, dest / (slug+".svg"))
        plt.close(fig)


def build(results, work, runtime, out):
    start = perf_counter()
    out.mkdir(parents=True, exist_ok=True)
    ev = out / "evidence"
    ev.mkdir(exist_ok=True)
    resources = read(results / "resources.json")
    ledger = {r["id"]:r for r in resources["runs"]}
    items = [r for r in read(results / "selection.json") if r["id"] != "safe-gate"]
    rows, snapshots, folders = [], [], {}
    evidence = {}
    for item in items:
        key = item["id"]
        timing = ledger[key]
        dest = results / "formal" / key
        seed = work / "seeds" / key
        r = read(dest / "receipt.json") if timing["delivery_s"] is not None else None
        after = dest / r["after_path"] if r and r["after_path"] else None
        folders[key] = (seed, after)
        obj, hist = item["object"], item["historical"]
        row = dict(id=key, flow=obj["id"], condition=item["condition"], historical_arm=hist["arm"],
                   historical_rep=int(hist["rep"]), historical_stage=hist["stage"],
                   historical_delivery_s=float(hist["t"]), archive_commit=item["archive_commit"],
                   solver_commit=hist["source_commit"], selection=item["rule"], outcome=timing["category"],
                   ambient_C=obj["ambient"], deadline_ms=obj.get("deadline_ms", 300), horizon_ticks=obj["horizon_ticks"],
                   requests=obj["requests"], input_sha256=obj["input_sha256"], mapping_sha256=hist["mapping_sha256"],
                   before_plan_sha256=hist["plan"], before_cert_sha256=hist["certificate_sha256"],
                   before_trace_sha256=hist["trace_sha256"], after_plan_sha256=None, after_cert_sha256=None,
                   after_trace_sha256=None, map_unchanged=r["map_unchanged"] if r else None,
                   delivery_s=timing["delivery_s"], wall_s=timing["wall_s"], cpu_s=timing["cpu_s"])
        metrics(row, "before", read(seed / "certificate.json"))
        row["before_device_opp_counts"] = json.dumps(frequencies(read(seed / "plan.json")), separators=(",",":"))
        if r:
            row.update(r["stages"])
            row["reserve_ticks_tried"] = ",".join(str(e["reserve"]) for e in r["native_log"] if e["kind"] == "dp")
        if after:
            metrics(row, "after", r["after"])
            row["after_plan_sha256"] = r["after_hashes"]["plan_sha256"]
            row["after_cert_sha256"] = r["after_hashes"]["certificate_sha256"]
            row["after_trace_sha256"] = r["after_hashes"]["trace_sha256"]
            row["after_device_opp_counts"] = json.dumps(frequencies(read(after / "plan.json")), separators=(",",":"))
            for field in ("peak_hi_C", "GPU_peak_hi_C", "NPU_peak_hi_C", "slack_ms", "energy_J"):
                row["delta_"+field] = row["after_"+field]-row["before_"+field]
            row["energy_saving_pct"] = -100*row["delta_energy_J"]/row["before_energy_J"]
            row["upshifts"] = sum(x["new"]>x["old"] for x in r["changed_requests"])
            row["downshifts"] = sum(x["new"]<x["old"] for x in r["changed_requests"])
        for cut in (5, 10, 20):
            done = timing["delivery_s"] is not None and timing["delivery_s"] <= cut
            snapshots.append(dict(id=key, checkpoint_s=cut, delivered=done,
                state=timing["category"] if done else ("timeout" if cut == 20 else "pending"),
                certified_outcome=(r["after"] or {}).get("metrics", {}).get("status") if done else None,
                peak_hi_C=row.get("after_peak_hi_C") if done else None,
                certified_safe=bool(done and row.get("after_status") == "SAFE")))
        key_group = key.rsplit("-", 1)[0]
        evidence.setdefault(key_group, []).append((key, seed, after, dest))
        rows.append(row)

    for gate in ("safe-gate","hot-gate"):
        entry = results/"preflight"/gate
        r = read(entry/"receipt.json")
        evidence.setdefault("preflight", []).append((gate, work/"seeds"/gate, entry/r["after_path"], entry))
    for group, entries in evidence.items():
        with tarfile.open(ev / f"{group}.tar.xz", "w:xz", preset=6) as pack:
            for name, seed, after, dest in entries:
                for state, folder in (("before",seed), ("after",after)):
                    if folder is None:
                        continue
                    for filename in ("plan.json","certificate.json","trace.npz"):
                        pack.add(folder / filename, arcname=f"{name}/{state}/{filename}")
                for filename in ("receipt.json","delivery.json","events.jsonl"):
                    file = dest / filename
                    if file.exists():
                        pack.add(file, arcname=f"{name}/{filename}")
    save_table(out / "candidates.csv", rows)
    save_table(out / "snapshots.csv", snapshots)
    register_chinese_fonts(work)
    figures(out, rows, folders, runtime)
    write(out / "packaging.json", dict(seconds=perf_counter()-start,
        evidence={p.name: dict(sha256=sha_file(p), bytes=p.stat().st_size) for p in sorted(ev.glob("*.tar.xz"))}))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("results", "work", "runtime", "out"):
        p.add_argument(name, type=Path)
    args = p.parse_args()
    build(args.results, args.work, args.runtime, args.out)
