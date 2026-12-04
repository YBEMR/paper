"""Render the Chinese numerical appendix from the archived continuation tables."""

import argparse
from pathlib import Path

from replay_pool import HERE, read_csv, read_json
from trial_metrics import CUTS


def table(columns, rows):
    headings = "| "+" | ".join(columns)+" |"
    separator = "| "+" | ".join("---" for _ in columns)+" |"
    return "\n".join((headings,separator,*("| "+" | ".join(map(str,r))+" |" for r in rows)))


def num(value, places=3):
    return f"{float(value):.{places}f}" if value not in ("",None) else "—"


def rate(a,b):
    return f"{a}/{b}" if a!="" else "—"


def run(tables,path):
    summary = read_csv(tables/"formal_summary.csv")
    paired = read_csv(tables/"formal_pairs.csv")
    beam = read_csv(tables/"beam_pairs_by_model.csv")
    dp = read_csv(HERE/"results/native_dp_pairs.csv")
    account = read_json(tables/"observation_budget.json")
    body = ["# 续跑数值附录","",
        f"本次回收 {account['new_formal_observed']} 个新正式单元，复用 {account['previous_formal_reused']} 个历史基准。"
        f"新增名义预算为 {account['nominal_seconds_for_observed_new']:,} 秒，逐单元实测墙钟之和为 "
        f"{account['wall_seconds_observed']:,.2f} 秒。CPU 计量为 {account['cpu_seconds_observed']:,.2f} 秒。"
        f"无回执数为 {account['new_not_observed']}，求解故障数为 {account['solver_faults']}。","",
        "## 安全交付与首解","",
        "可靠指同一模型中三次重复至少两次交付安全排程。初始和最终能耗均使用完整连续电热证书。"
        "首解中位数只在成功回执中计算，安全覆盖使用全部登记单元。Base 是原参数历史对照。","",
        table(("模型","方法","安全交付","可靠流","首解中位 s","搜索超温/已证数量","有池外安全搜索解的试次"),
            [(r["model"],r["method"],rate(r["safe_deliveries"],r["registered"]),
              rate(r["reliable_flows"],r["reliable_denominator"]),num(r["first_safe_median_s"]),
              rate(r["search_hot"],r["search_certified"]),r["trials_with_new_search_safe"] or "—") for r in summary]),
        "", "## 不同预算时间截面的安全交付","",
        table(("模型","方法",*(f"{t} s" for t in CUTS)),
              [(r["model"],r["method"],*(rate(r[f"safe_at_{t}"],r["registered"]) for t in CUTS))
               for r in summary]),
        "", "## 共可靠流能耗与逐重复安全配对","",
        "节能率按对照减 Full 计算，以对照能耗为分母。先取各流成功重复的完整能耗中位数，再对双方可靠的流等权平均。", "",
        table(("模型","对照","共同可靠流","Full 节能率 %","均安全","仅 Full 安全","仅对照安全","均无安全交付"),
              [(r["model"],r["other"],r["common_reliable"],num(r["full_energy_saving_pct"],4),
                r["both_safe"],r["full_only"],r["other_only"],r["neither_safe"]) for r in paired]),
        "", "## 窗口热风险干预下的保留路径","",
        "只按同流、同重复、同束宽、同窗口和同访问顺序配对。不同亲本历史也会造成路径差异。", "",
        table(("模型","重复配对数","有匹配窗口","保留顺序不同","保留路径完全不相交"),
              [(r["model"],r["trial_pairs"],r["paired_windows"],r["different_path_order"],
                r["disjoint_kept_paths"]) for r in beam]),
        "", "## 同映射、同起点 DP","",
        "差值统一为热感知减参考温度 DP。安全状态针对调频后的连续认证。", "",
        table(("模型","流","起点","参考 DP","热感知 DP","频档改变请求",
               "Δ 参考能耗 mJ","Δ 温度能耗 mJ","Δ 总能耗 mJ","Δ 峰温 °C"),
              [("B100" if r["model"]=="Base" else r["model"],r["case"],r["seed_status"],
                r["reference_status"],r["thermal_status"],r["different_frequency_requests"],
                num(1000*float(r["thermal_minus_reference_E35_J"])),num(1000*float(r["thermal_minus_reference_temperature_J"])),
                num(1000*float(r["thermal_minus_reference_full_J"])),num(r["thermal_minus_reference_peak_C"],4))
               for r in dp]),
        ""]
    path.write_text("\n".join(body),encoding="utf-8",newline="\n")


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tables",type=Path,required=True)
    parser.add_argument("--output",type=Path,required=True)
    args = parser.parse_args()
    run(args.tables,args.output)
