"""Assemble the Chinese report with current, explicitly counted experimental evidence."""
import csv
from importlib.metadata import version
import json
from pathlib import Path
import platform
import sys

from run_audit import HERE, META


LABELS = {
    "Zhou-based": "Zhou X1 适配参考",
    "Li-based": "Li X1 适配参考",
    "CAuWS-based": "CAuWS 共同候选框架",
    "Niknafs-based": "Niknafs 共同候选框架",
    "CAuWS+joint": "CAuWS 共同框架＋全流调频",
    "Niknafs+joint": "Niknafs 共同框架＋全流调频",
    "cauws": "CAuWS 独立适配",
    "niknafs": "Niknafs 独立适配",
}
STATES = {
    "safe": "安全", "invalid_history": "热史无效", "proven_infeasible": "不可行见证",
    "no_safe_schedule_found": "未交付", "process_timeout": "进程超时",
    "program_error": "程序异常", "unrun": "待运行"
}


def read(name):
    with (HERE / "tables" / name).open(encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def num(row, key, digits=3):
    return f"{float(row[key]):.{digits}f}" if row.get(key) else "—"


def band(row, key):
    if not row.get(f"{key}_available_n") or row[f"{key}_available_n"] == "0":
        return "—"
    return f"{num(row, key+'_mean', 2)} / {num(row, key+'_median', 2)}"


def portion():
    repo_figures = HERE.parent / "latex" / "figures" / HERE.name
    figure_dir = f"../latex/figures/{HERE.name}" if repo_figures.is_dir() else "figures"
    statistics = read("formal_summary.csv")
    legacy, new = statistics[:6], statistics[6:]
    full = all(int(r["observed"]) == int(r["n"]) for r in new)
    parts = [
        "## 冻结档案与新增结果",
        "",
        "既有档案中，CAuWS 和 Niknafs 的全流调频增强版各有 4 个工况低于 MixedPrefix 的能耗。"
        "四条分别为 D1_35、T1_1、S1_0 与 VN07，最大差约 0.000124 J。按双方共同安全样本统计，增强后能耗变化的中位数按百分比保留三位小数均为 0.000%。",
        "",
        "| 冻结档案方法 | 安全交付 / 88 | 共同安全 | 平均节能（%） | 中位节能（%） | MixedPrefix 胜 / 平 / 负 |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for row in legacy:
        parts.append(f"| {LABELS[row['method']]} | {row['safe']} / 88 | {row['paired']} | "
                     f"{num(row, 'mean_saving_pct')} | {num(row, 'median_saving_pct')} | "
                     f"{row['mixedprefix_win']} / {row['tied']} / {row['mixedprefix_loss']} |")
    parts.extend([
        "",
        f"共同候选框架四组的能耗分布见[矢量图]({figure_dir}/common_candidate_savings.pdf)。各组 85 个共同安全样本，"
        "横轴负值表示该基线用能较少。",
        "",
    ])
    if not full:
        parts.extend([
            "**正式批次尚在运行。** 下表列明已完成的条目和计划总数。已交付子集的统计仅用于跟踪，"
            "不得替代完整矩阵结论。",
            "",
        ])
    parts.extend([
        "| 新增适配 | 已运行 / 88 | 安全交付 | 共同安全 | 平均 / 中位节能（%） | MixedPrefix 胜 / 平 / 负 |",
        "|---|---:|---:|---:|---:|---:|",
    ])
    for row in new:
        parts.append(f"| {LABELS[row['method']]} | {row['observed']} / 88 | {row['safe']} | {row['paired']} | "
                     f"{num(row, 'mean_saving_pct')} / {num(row, 'median_saving_pct')} | "
                     f"{row['mixedprefix_win']} / {row['tied']} / {row['mixedprefix_loss']} |")
    parts.extend([
        "",
        "| 新增适配 | 完整能耗（J） | 峰温（°C） | 认证上界（°C） | 完整求解（s） | 首次安全解（s） | 检查次数 | 完整认证次数 |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ])
    for row in new:
        columns = ("J", "peak_C", "upper_C", "complete_s", "first_safe_s", "checks", "certificates")
        parts.append(f"| {LABELS[row['method']]} | " + " | ".join(band(row,col) for col in columns) + " |")
    parts.extend([
        "",
        "表中每个单元依次为平均值和中位数。能耗与温度以共同安全样本为分母。"
        "求解时间与检查量采用具备计数的记录，首次安全解时间采用有安全排程的记录。"
        "各列确切样本数与所有逐工况值见汇总及逐条件表。",
        "",
    ])
    for row in new:
        states = json.loads(row["status_counts"])
        labels = "，".join(f"{STATES.get(s,s)} {n} 条" for s,n in states.items())
        parts.append(f"- {LABELS[row['method']]}的状态分布为{labels}。")
    if full:
        losses = read("formal_pairs.csv")
        parts.append("")
        for row in new:
            arm = row["method"]
            lower = [r for r in losses if r["method"] == arm and r["saving_pct"]
                     and float(r["J"]) < float(r["reference_J"]) - 1e-7]
            if lower:
                case_deltas = "，".join(f"{r['tag']}（{float(r['saving_pct']):+.4f}%）" for r in lower)
                parts.append(f"- {LABELS[arm]}的能耗低于 MixedPrefix 的工况为 {case_deltas}。"
                             "括号内的负值按 MixedPrefix 节能方向计算。")
        shared_file = HERE / "tables/formal_shared_subset.csv"
        if shared_file.exists():
            shared = read(shared_file.name)
            common = shared[0]["n"]
            assert all(r["n"] == common for r in shared)
            values = "、".join(f"{LABELS[r['method']]} {num(r,'mean_saving_pct')}%" for r in shared)
            parts.extend(["", f"四种独立适配与 MixedPrefix 同时安全交付 {common} 个工况。"
                         f"在该共同子集上，MixedPrefix 的平均配对节能分别为 {values}。"
                         "整体交付率仍按全部 88 个工况计算。"])
    parts.extend([
        "",
        "[正式工况](tables/formal_cases.csv) · [逐条件对照](tables/formal_pairs.csv) · "
        "[失败记录](tables/formal_failures.csv) · [汇总](tables/formal_summary.csv) · [按任务类型数分组](tables/formal_strata.csv) · "
        f"[开发验证](tables/development.csv) · [新增基线交付与配对图]({figure_dir}/independent_formal_comparison.pdf)",
    ])
    return "\n".join(parts)


def environment():
    deps = ("numpy", "scipy", "numba", "matplotlib")
    return dict(python=sys.version, python_executable=Path(sys.executable).name,
                platform=platform.platform(), threads=1,
                dependencies={name:version(name) for name in deps}, **{"freeze": META["subject"]})


if __name__ == "__main__":
    template = (HERE / "report_template.md").read_text(encoding="utf-8")
    (HERE / "专项复核报告.md").write_text(template.replace("[[RESULTS]]", portion()), encoding="utf-8")
    (HERE / "tables/environment.json").write_text(json.dumps(environment(), indent=2)+"\n", encoding="utf-8")
