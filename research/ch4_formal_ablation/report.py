"""Write the Chinese mechanism report and numerical appendix from certified observations."""
from analyze import HERE, OUT, data


def shown(value,digits=2):
    return "—" if value is None else f"{value:.{digits}f}"


def pct(value):
    return "—" if value is None else f"{value:+.2f}%"


def main():
    s=data.read_json(OUT/"analysis.json")
    ledger=data.read_json(OUT/"storage_ledger.json")
    arm={x["arm"]:x for x in s["arms"]}
    work={(x["left"],x["right"]):x for x in s["work"]}
    energy={(x["left"],x["right"]):x for x in s["energy"]}
    quality={(x["arm"],x["tolerance_pct"]):x for x in s["quality"]}
    pair={(x["left"],x["right"],x["tolerance_pct"]):x for x in s["paired_quality"]}
    early=s["early"]
    quota=work["B","A"]
    ab=energy["B","A"]
    cb=energy["C","B"]
    cr=energy["C","R"]
    ac=energy["C","A"]
    full=work["C","A"]
    pair0=pair["C","B",0]
    pair1=pair["C","B",1]
    report=["# 第四章核心机制消融","",
        "低成本配额改变每个窗口生成设备分配候选的方式。提前调频在首个安全解交付后，先用同一设备分配尝试降低能耗，再回到原搜索。"
        "四组使用相同输入和认证时钟，标准工况为 35 °C、80 °C 温限、300 ms 期限和 301 ms 能耗尾段。","",
        f'登记 144 次，启动 {ledger["started"]} 次，未启动 {ledger["unstarted"]} 次。可靠流指三次中至少两次交付安全解。','',
        '## 低成本配额','',
        f'只替换配额生成后，首个非空完整候选池的配对节时中位数为 **{shown(quota["first_complete_pool_s_saving_median"])} s**'
        f'（{quota["first_complete_pool_s_pairs"]} 对），首解节时为 **{shown(quota["first_s_saving_median"])} s**'
        f'（{quota["first_s_pairs"]} 对）。两种方法的配额组合检查中位数由 {shown(arm["A"]["quota_checks_median"],0)}'
        f' 次变为 {shown(arm["B"]["quota_checks_median"],0)} 次，构造和打分累计中位数由 {shown(arm["A"]["construct_score_median"])}'
        f' s 变为 {shown(arm["B"]["construct_score_median"])} s。更早形成首池和累计开销增加同时出现，必须结合实际检查量理解。','',
        f'共同可靠的 {ab["common"]} 条流上，单独替换配额后的最终能耗平均变化为 **{pct(ab["mean_change_pct"])}**，'
        f'最大单流变化 {pct(ab["max_change_pct"])}。两组各有 {arm["A"]["reliable"]}/12 条可靠流，'
        f'其中仅原解析配额与仅低成本配额可靠的分别有 {arm["A"]["reliable"]-ab["common"]} 条和 {arm["B"]["reliable"]-ab["common"]} 条。','',
        '## 提前调频','',
        f'完整算法触发 {early["early_started"]} 次、完成 {early["early_completed"]} 次、超时 {early["early_timeout"]} 次、恢复 {early["early_resumed"]} 次。'
        f'安全直接结果共 {early["safe_direct"]} 次，直接节能中位数 {shown(early["saving_median_J"],3)} J，提前阶段耗时中位数 '
        f'{shown(early["elapsed_median_s"],3)} s。提前结果最终保留为在位解 {early["early_final_incumbent"]} 次。','',
        f'相对低成本配额但关闭提前调频的配置，1% 目标上有 **{pair1["both"]} 对**共同达标，配对节时中位数 '
        f'**{shown(pair1["median_saving_s"])} s**，加速比 **{shown(pair1["median_speedup"])} 倍**。'
        f'仅完整算法达标 {pair1["left_only"]} 次，仅关闭提前调频的配置达标 {pair1["right_only"]} 次。'
        f'严格 0% 目标的相应结果为 {pair0["both"]} 对、{shown(pair0["median_saving_s"])} s、{shown(pair0["median_speedup"])} 倍。'
        f'严格目标仅关闭提前调频的配置达标 {pair0["right_only"]} 次，仅完整算法达标 {pair0["left_only"]} 次。'
        f'完整算法分别有 {early["first_hits_early_1"]} 次和 {early["first_hits_early_0"]} 次首次达到 1% 和 0% 目标的证书来自提前阶段。','',
        f'开启提前调频后，完成的窗口扩展中位数由 {shown(arm["B"]["full_window_expansions_median"],0)} 次变为 '
        f'{shown(arm["C"]["full_window_expansions_median"],0)} 次，搜索认证次数中位数由 {shown(arm["B"]["search_certificates_median"],0)}'
        f' 次变为 {shown(arm["C"]["search_certificates_median"],0)} 次。关闭提前调频时，共有 {early["B_final_mappings"]} 次交付了最终安全映射。'
        f'在同流同复次，开启提前调频后，有 {early["C_search_certified_B_mapping"]} 次在搜索阶段认证过同一设备分配，'
        f'有 {early["C_certified_B_mapping"]} 次在任一阶段认证过该分配。共同可靠 {cb["common"]} 条流的最终能耗平均变化为 {pct(cb["mean_change_pct"])}。','',
        '## 覆盖和长预算参照','',
        '| 配置 | 安全运行 | 可靠流 | 0% 达标 | 1% 达标 |',
        '|---|---:|---:|---:|---:|']
    names={"A":"第三章 20 秒版","B":"低成本配额版","C":"完整第四章","R":"第三章 60 秒版"}
    for a,v in arm.items():
        q=[quality[a,p] for p in (0,1)]
        t=[f'{x["hit"]}/{x["with_reference"]}（缺参照 {x["missing_reference"]}）' for x in q]
        report.append(f'| {names[a]} | {v["safe"]}/36 | {v["reliable"]}/12 | '+' | '.join(t)+' |')
    report+=["",f'与同预算第三章相比，完整第四章的首解配对节时中位数为 {shown(full["first_s_saving_median"])} s'
        f'（{full["first_s_pairs"]} 对），共同可靠 {ac["common"]} 条流的最终能耗平均变化为 {pct(ac["mean_change_pct"])}。',"",
        f'完整第四章在共同可靠的 {cr["common"]} 条流上，相对第三章 60 秒版的最终能耗平均变化为 '
        f'**{pct(cr["mean_change_pct"])}**，最大单流变化为 {pct(cr["max_change_pct"])}。未获得安全排程的任务流保留在覆盖统计中。'
        "首次达标时间只统计实际交付，配对加速仅使用双方达标的运行。","",
        "[数值附录](APPENDIX_zh.md) · [六组双语图](results/figures) · [正式结果](results/tables) · [复现说明](REPRODUCE.md)",""]
    (HERE/"REPORT_zh.md").write_bytes("\n".join(report).encode())
    source=data.read_json(HERE/"config/source_audit.json")
    app=["# 第四章机制消融数值附录","",
         "## 冻结版本与计量","",
         f'- 统一算法登记主分支 `{source["registry_main"]}`，实验冻结 `{ledger["source"]}`。',
         "- A、B、C、R 对应第三章 20 s、低成本无提前调频、完整第四章、第三章 60 s。B 外层传入 A 仍调用内层低成本配额 B。C 外层传入 B 并安装协调器。",
         "- 第三章正式版 `a38630d8b9e2a025e13992203e64b760b8e33870`，第四章正式版 `a4281f66568b7d887b3916faa6c165c74d3e9407`。",
         f'- 名义 {ledger["nominal_core_seconds"]} 核秒。原始文件批次峰值 {ledger["raw_peak_bytes"]/2**20:.1f} MiB。'
         f'批次最低 F 盘余量 {min((r["minimum_host_free_bytes"] for r in ledger["waves"]),default=0)/2**30:.2f} GiB。',
         "- 首个完整候选池采用冻结的非空构造返回标记。组合检查包含实际执行的部分窗口工作，窗口扩展计完整返回次数。"
         "构造时间覆盖整段构造与打分。搜索机会采用实际认证到的设备分配及实际达标侧差异。"
         "未认证到同一分配无法判定该分配是否在内部候选生成中出现。",
         "- 正常中性准入确认相同物理认证器、四条分派、提前交接与恢复。冻结异常门验证迟交不触发、提前超时和异常后恢复。"
         "正式证书按写入后的交付时钟记账。","",
         "## 逐法搜索与阶段耗时","",
         "| 配置 | 首池（s） | 首解（s） | 完成窗口扩展 | 组合检查 | 搜索认证 | 构造与打分（s） | 认证与写入（s） | 提前阶段（s） | 末段（s） |",
         "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for a,r in arm.items():
        keys=("first_complete_pool_s","first_s","full_window_expansions","quota_checks","search_certificates",
              "construct_score","certify_write","early_refine","tail_refine")
        app.append(f"| {a} | "+" | ".join(shown(r[k+"_median"],0 if k in keys[2:5] else 3) for k in keys)+" |")
    app+=["","## 能耗和质量配对","",
          "| 测试／基线 | 共同可靠 | 胜／平／负 | 平均能耗变化 | 最大单流变化 |",
          "|---|---:|---:|---:|---:|"]
    for r in s["energy"]:
        app.append(f'| {r["left"]}／{r["right"]} | {r["common"]} | {r["win"]}／{r["tie"]}／{r["loss"]} | '
                   f'{pct(r["mean_change_pct"])} | {pct(r["max_change_pct"])} |')
    app+=["","| 测试／基线 | 容差 | 登记 | 双方达标 | 仅测试 | 仅基线 | 均未达标 | 缺参照 | 节时中位数（s） | 加速比中位数 |",
          "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for r in s["paired_quality"]:
        app.append(f'| {r["left"]}／{r["right"]} | {r["tolerance_pct"]}% | {r["registered"]} | {r["both"]} | '
                   f'{r["left_only"]} | {r["right_only"]} | {r["neither"]} | {r["missing_reference"]} | '
                   f'{shown(r["median_saving_s"])} | {shown(r["median_speedup"])} |')
    only_b=[r for r in data.read("target_pairs") if (r["left"],r["right"],r["tolerance_pct"],r["state"])==("C","B","0","right_only")]
    if only_b:
        observations={(r["case"],r["arm"],r["rep"]):r for r in data.read("cells")}
        mapping={(r["case"],r["rep"]):r for r in data.read("paired_work") if (r["left"],r["right"])==("C","B")}
        app+=["","## 严格目标仅关闭提前调频达标的复次","",
              "| 流 | 复次 | B 达标时间（s） | B 最终 J | C 最终 J | C 搜索阶段认证 B 的最终分配 |",
              "|---|---:|---:|---:|---:|---|"]
        for r in only_b:
            c,rep=r["case"],r["rep"]
            b=observations[c,"B",rep]
            a=observations.get((c,"C",rep),{})
            observed=mapping[c,rep]["C_search_certified_B_mapping"]
            app.append(f'| {c} | {rep} | {float(r["right_s"]):.3f} | {float(b["J"]):.6f} | '
                       f'{a.get("J") or "—"} | {"已认证" if observed=="1" else "无认证记录"} |')
    app+=["","## 历史证据交叉核对","",
          "- 低成本配额确认在当时的登记流上报告共同首解中位节时 2.939 s，20 s 配额版平均能耗变化 −0.544%。 [低成本配额确认](https://github.com/YBEMR/paper/blob/84f6a4c64ac3fa78f6fa8f7fa651f8d36675eb95/research/ch4_twelve_quota_confirm/REPORT_zh.md)",
          "- 早调确认的既有登记流在 1% 目标上有 28 对共同达标，中位节时 11.271 s。0% 目标下未显示一致节时方向。 [提前调频确认](https://github.com/YBEMR/paper/blob/a4281f66568b7d887b3916faa6c165c74d3e9407/research/ch4_twelve_early_direct/REPORT_zh.md)",
          "- 独立验证已报告 20 s 提前调频在部分运行减少达标机会。该历史批准批次的计时和结果单列，未进入本轮配对及参考。 [独立验证](https://github.com/YBEMR/paper/blob/911f4afc63fa12e74db58b4d8faf4cac75bece8f/research/ch4_independent_final/REPORT_zh.md)",
          "", "[正常准入](config/admission.json) · [异常准入](config/exception_admission.json) · [尾段及提前归档检查](config/archive_postcheck.json) · "
          "[阶段开销与配额](results/tables/paired_work.csv) · [逐次提前调频](results/tables/early_behavior.csv) · [磁盘与恢复](results/storage_ledger.json)",""]
    (HERE/"APPENDIX_zh.md").write_bytes("\n".join(app).encode())


if __name__=="__main__":
    main()
