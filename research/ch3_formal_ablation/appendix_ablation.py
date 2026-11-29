"""Render numerical tables directly from the verified, fresh ablation cohort."""
from collections import Counter,defaultdict
from statistics import mean,median
from ablation_data import ARMS,CASES,HERE,OUT,read,read_json


def f(value,precision=4):
    return "—" if value is None or value=="" else f"{float(value):.{precision}f}"


def table(doc,headers,rows):
    doc.extend(["","| "+" | ".join(headers)+" |","| "+" | ".join("---" for _ in headers)+" |"])
    doc.extend("| "+" | ".join(map(str,r))+" |" for r in rows)
    doc.append("")


def main():
    verify=read_json(OUT/"verification.json")
    budget=read_json(OUT/"budget.json")
    cells=read("cells")
    methods=read("methods")
    sums=read("comparisons")
    flow=read("flow_results")
    maps=read("map_cells")
    candidates=read("candidate_cells")
    stages=read("stages")
    matches=read("matched_starts")
    noms=read("nominations")
    dp=read("dp_attempts")
    doc=["# 核心机制消融数值附录","",
         f"执行提交 `{budget['formal']['source']}`。本批登记 324 个单元，运行 {len(cells)} 个，未运行 {budget['blocked']} 个。每流每组三次，至少两次按时交付安全证书记为可靠。能耗、能耗下界和上界分别取成功重复的中位数。成对区间严格分离判胜负，接触和重叠记平。空项表示相应观测缺失。"]
    doc.append("## 安全交付与计算开销")
    table(doc,["组别","成功/36","可靠/12","首解中位 s","最终解中位 s","墙钟中位 s","实际 CPU s"],
          [(r["arm"],r["safe"],r["reliable"],f(r["first_median_s"],3),f(r["last_median_s"],3),f(r["wall_median_s"],3),
            f(r["cpu_sum_s"],2)) for r in methods])
    doc.append("## 端到端机制收益")
    doc.append("每行保留组相对移除组，收益分母为移除组能耗。每条共同可靠流等权。末三列按两组可靠性分类。")
    table(doc,["保留组","移除组","共同流","均值 %","中位 %","最小 %","最大 %","胜/平/负","仅保留组","仅移除组","均不可靠"],
          [(r["retained"],r["removed"],r["common"],f(r["mean_saving_pct"]),f(r["median_saving_pct"]),
            f(r["min_saving_pct"]),f(r["max_saving_pct"]),"/".join(r[k] for k in ("win","overlap","loss")),
            r["retained_only"],r["removed_only"],r["neither"]) for r in sums])
    doc.append("## 逐流配对收益")
    pairs=read("pairs")
    for obj in CASES:
        code=obj["id"]
        doc.append(f"### {code}")
        table(doc,["保留组","移除组","成功重复数","保留组 J","移除组 J","收益 %","区间判定"],
              [(r["retained"],r["removed"],r["retained_safe"]+"/"+r["removed_safe"],f(r["retained_J"]),
                f(r["removed_J"]),f(r["saving_pct"]),r["result"]) for r in pairs if r["case"]==code])
    doc.append("## 成功重复的能耗波动与实际交付")
    doc.append("能耗列按重复 1、2、3 排列。首解和最终解交付时间仅汇总安全成功的重复。机器表 `cells.csv` 同时列出证书、轨迹哈希、五项能耗、各节点峰温上界及最小期限余量。")
    by={(r["case"],r["arm"],int(r["rep"])):r for r in cells}
    table(doc,["流","组别","三次能耗 J","成功中位 J","单请求 mJ","极差 J","绝对中位差 J","首解中位 s","最终解中位 s"],
        [(r["case"],r["arm"]," / ".join(f(by.get((r["case"],r["arm"],i),{}).get("J")) for i in (1,2,3)),
          f(r["J"]),f(r["mJ_per_request"]),f(r["range_J"]),f(r["mad_J"]),f(r["first_median_s"],3),
          f(r["last_median_s"],3)) for r in flow])
    doc.append("## 同次运行的全局调频贡献")
    full=[r for r in stages if r["arm"]=="Full"]
    table(doc,["组别","取得搜索安全解","严格改善","最终沿用同一排程","可靠配对流","逐流等权收益均值 %","改善重复的均值 %"],
          [(r["arm"],r["prepost_safe"],r["improved"],r["same_plan"],r["flow_coverage"],
            f(r["mean_paired_flow_saving_pct"]),f(r["mean_saving_if_improved_pct"])) for r in read("stage_summary")])
    table(doc,["流","重复","调频前 J","最终 J","改善 %","严格改善","最终交付阶段"],
          [(r["case"],r["rep"],f(r["pre_J"]),f(r["post_J"]),f(r["saving_pct"]),r["improvement"] or "—",
            r["final_stage"] or "—") for r in sorted(full,key=lambda x:(x["case"],int(x["rep"])))])
    doc.append("## 映射提名、调频尝试与超温恢复")
    sm=[]
    for a in ARMS:
        block=[r for r in maps if r["arm"]==a]
        selected=[r for r in noms if r["arm"]==a]
        attempts=[r for r in dp if r["arm"]==a]
        sm.append([a,*(sum(int(r[k]) for r in block) for k in
                  ("nominated","started","completed","hot_nominated","hot_recovered")),
                   len(attempts),sum(int(r["completed"]) for r in attempts),sum(int(r["reserve_ticks"])>0 for r in attempts),
                   sum(int(r["won"]) for r in selected)])
    table(doc,["组别","提名","开始","结束","超温提名","超温转安全","调频求解启动","调频求解返回","预留重试","贡献最终解"],sm)
    common=[r for r in matches if int(r["common_start"])]
    outputs=[r for r in common if int(r["paired_safe_outputs"])]
    opportunities=read("fourth_opportunity")
    doc.append(f"在相同流和重复中，热目标与参考温度目标匹配了 {len(common)} 份相同的初始排程、频档与轨迹。两边均交付安全调频候选的有 {len(outputs)} 份，覆盖 {len(set(r['case'] for r in outputs))} 条流。完整组观测到 {len(opportunities)} 次超温提名，其中仅安全映射对照实际交付了被替换映射优化结果的有 {sum(int(r['displaced_observed']) for r in opportunities)} 次。逐项证据见 `matched_starts.csv`、`fourth_opportunity.csv`。同一排程跨重复再次出现时，仍按运行事件登记。")
    if outputs:
        vals=[float(r["output_saving_pct"]) for r in outputs]
        doc.append(f"条件于双方均返回安全候选，按匹配事件汇总，热目标相对非热目标的实际候选能耗平均收益为 {f(mean(vals))}%，中位 {f(median(vals))}%，范围 {f(min(vals))}% 至 {f(max(vals))}%。")
        table(doc,["流","初解匹配","双侧安全交付","不同初解","有可比输出的重复数","重复内均值的中位收益 %"],
              [(r["case"],r["matched_seeds"],r["paired_safe_outputs"],r["distinct_safe_initial_plans"],
                r["observed_repeats"],f(r["median_over_repeat_mean_saving_pct"])) for r in read("matched_flow_effects")])
    doc.append("## 候选、认证与分阶段耗时")
    table(doc,["组别","配额名额","重复","时序不合法","时序合法","完整认证","超温","定义域外","最大超温 °C"],
          [(a,*(sum(int(r[k]) for r in candidates if r["arm"]==a) for k in
                 ("quota_slots","duplicate","timing_invalid","valid","certified","hot_certified","outside_model_certified")),
            f(max((float(r["max_thermal_excess_C"]) for r in candidates if r["arm"]==a and r["max_thermal_excess_C"]),default=None)))
           for a in ARMS])
    table(doc,["组别","构造 s","排序保留 s","认证写盘 s","调频求解 s","筛选 s","交接 s","初始化 s","其余 s","合计 s"],
          [(r["arm"],*(f(r[k],2) for k in ("construct","sort_retain","cert_and_write","dp","selection","handoff",
                                            "instance","other","charged_s"))) for r in read("stage_totals")])
    runtime={(r["mechanism"],r["metric"]):r for r in read("runtime_comparisons")}
    doc.append("下表先计算同流同重复的“移除组时间减保留组时间”，再对至少两对有观测的重复取中位，最后对流等权平均。首解时间与最终解时间仅在两组均交付安全排程的重复上配对。")
    runtime_rows=[]
    for summary in sums:
        line=[summary["retained"],summary["removed"]]
        for field in ("cpu_s","wall_s","first_s","last_s"):
            timing=runtime[summary["mechanism"],field]
            printable=f(timing["mean_removed_minus_retained_s"],3)
            if field in ("first_s","last_s"):
                printable+="（"+timing["flows_with_two_matched_reps"]+"）"
            line.append(printable)
        runtime_rows.append(line)
    table(doc,["保留组","移除组","CPU 差 s","墙钟差 s","首解差 s（流数）","最终解差 s（流数）"],
          runtime_rows)
    doc.extend(["候选统计累计已完成写入的父状态与频档组合。末端证书按有效交付计数。排序保留时间覆盖带计时记录的保留动作，未单独计时的末端排序归入构造。中断的调频按实际观察窗记入互斥墙钟分项。","",
        "## 核验与资源账本","",
        f"名义预算 {budget['nominal_core_seconds']:,} 核秒，已签发 {f(budget['issued_s'],0)} 核秒，单元墙钟计费 {f(budget['charged_s'],3)} 秒，逐单元 CPU 合计 {f(budget['unit_cpu_s'],3)} 核秒。正式监管器总 CPU 为 {f(budget['formal']['cpu_s'],3)} 核秒，并行运行历时 {f(budget['formal']['elapsed_parallel_s'],3)} 秒。进程准备、历次中性尝试和离线加工分别列在 `budget.json`、`preflight_resources.csv` 和 `offline_ledger.csv`。","",
        f"逐流归档回读了 {verify['unique_physical_plans']:,} 个不同排程和 {verify['certificate_byte_variants']:,} 版证书原始字节，对每条轨迹按块重组后重算原数组 SHA-256。独立复核了 {verify['eligible_deliveries']:,} 次有效证书交付、{verify['incumbent_steps']:,} 个在位解台阶和 {verify['snapshots']:,} 个预算截面。同一原生路径的相同排程重复获得认证时，保留每条交付事件和路径封口后可取得的证书字节。完整诊断保留在 `results/audit`，恢复工具为 `restore_ablation.py`。",""])
    measured=[float(r["cpu_s"]) for r in cells]
    if measured:
        excess=budget["formal"]["cpu_s"]-budget["nominal_core_seconds"]
        doc.extend([f"单元回执中 {sum(v>60. for v in measured)}/{len(measured)} 个 CPU 读数超过 60 秒，最高 {f(max(measured),3)} 核秒。正式监督树 CPU 实测与名义预算之差为 {excess:+.3f} 核秒。冻结入口 `run_formal.monitored` 向监督器传入 60 秒墙钟及无限 CPU 额度。`control.spent` 累加当前进程与已回收子进程的内核用户和系统 CPU 时间。证书接纳使用写后墙钟截止。现有记录没有将两种读数之差分解到各项主机开销。",""])
    (HERE/"APPENDIX_zh.md").write_text("\n".join(doc),encoding="utf8")


if __name__=="__main__":
    main()
