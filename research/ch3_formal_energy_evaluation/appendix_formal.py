"""Build the Chinese numeric appendix from the independently verified release tables."""
from formal_data import ARMS, CASES, HERE, OUT, PARTS, read, read_json

def fmt(v,p=3):
    return "—" if v is None or v=="" else f"{float(v):.{p}f}"


def grid(lines,head,rows):
    lines.extend(["","| "+" | ".join(head)+" |","|"+"|".join("---" for _ in head)+"|"])
    lines.extend("| "+" | ".join(str(x) for x in row)+" |" for row in rows)
    lines.append("")


def main():
    verification=read_json(OUT/"verification.json")
    assert verification["passed"]
    methods,comp,flow=read("methods"),read("comparisons"),read("flow_results")
    lines=["# 数值附录","","本附录对应冻结协议下的新运行。能耗单位为 J，求解时间单位为 s，温度单位为 °C，期限余量单位为 ms。表中“—”表示缺少适用的观测值。CSV 保留计算精度。","","## 安全覆盖与时间"]
    grid(lines,["方法","类别","已执行/36","安全/36","可靠流/12","首解中位","最终在位解交付中位","实际结束中位"],
         [(r["arm"],"主" if r["family"]=="main" else "辅助",r["started"],r["safe"],r["reliable"],fmt(r["first_median_s"]),fmt(r["last_median_s"]),fmt(r["wall_median_s"])) for r in methods])
    lines.extend(["首解和最终解交付时间按成功重复统计。实际结束时间含全部已执行单元的监督与回收。","","## 共同可靠流的配对节能率",
                  "胜、平、负按物理认证区间判定。区间相接或重叠计平。上下界分别取成功重复中位数。没有任何一方可靠时记入“均未可靠”。"])
    grid(lines,["基线","共同可靠","平均 %","中位 %","最小 %（流）","最大 %（流）","胜/平/负","仅本文/仅基线/均未可靠"],
         [(r["other"],r["common"],fmt(r["mean_saving_pct"]),fmt(r["median_saving_pct"]),fmt(r["min_saving_pct"])+" "+r["min_cases"],fmt(r["max_saving_pct"])+" "+r["max_cases"],"/".join(r[k] for k in ("win","overlap","loss")),"/".join(r[k] for k in ("proposed_only","baseline_only","neither"))) for r in comp])
    lines.extend(["## 登记输入与逐流能耗","每格为安全次数/3 与成功重复的能耗中位数。一次成功也保留观测；至少两次成功才进入配对。请求数、场景顺序、核验用 SHA-256 见 inputs。"])
    ix={(r["case"],r["arm"]):r for r in flow}
    for title,arms in (("主比较",ARMS[:5]),("辅助比较",ARMS[5:])):
        lines.append("### "+title)
        grid(lines,["流","场景顺序","请求数",*arms],[(o["id"],o["word"],o["requests"],*[ix[o["id"],a]["safe"]+"/3 · "+fmt(ix[o["id"],a]["J"]) for a in arms]) for o in CASES])
    lines.extend(["## 逐流配对","","正值表示本文算法节能。失败以及可靠性不足的配对留空。"])
    pairs={(r["case"],r["other"]):r for r in read("flow_pairs")}
    grid(lines,["任务流",*[a+" (%)" for a in ARMS[1:]]],[(o["id"],*[fmt(pairs[o["id"],a]["saving_pct"]) for a in ARMS[1:]]) for o in CASES])
    lines.extend(["## 同次求解的时间截面","每格为截至该时刻的安全运行数/36、可靠任务流数/12；同一次求解的截面共享运行轨迹。"])
    coverage={(r["arm"],int(r["seconds"])):r for r in read("coverage")}
    timers=(5,10,20,30,60)
    grid(lines,["方法",*[str(t)+" s" for t in timers]],[(a,*[coverage[a,t]["safe"]+"/36 · "+coverage[a,t]["reliable"]+"/12" for t in timers]) for a in ARMS])
    lines.extend(["## 按时长和负载构成分组","各组报告实际覆盖。组内平均总能耗和平均单请求能耗按可靠流等权；各法成功集合可能不同。节能率仅在同一组内双方均可靠的流上平均。"])
    for field,label in (("windows","时长"),("load","轻重构成")):
        lines.append("### "+label)
        grid(lines,["组别","方法","安全运行","可靠流","组内平均 J","组内平均 mJ/请求","共同可靠流","平均节能 %"],
             [(r["level"],r["arm"],r["safe"]+"/"+r["registered_cells"],r["reliable"]+"/"+r["registered_flows"],fmt(r["mean_J_reliable"]),fmt(r["mean_mJ_per_request_reliable"]),r["common_with_proposed"] or "—",fmt(r["mean_saving_pct"])) for r in read("strata") if r["group_by"]==field])
    lines.extend(["## 典型流的五项能耗与热安全","选取最接近成功重复中位能耗的实际在位解。同距取重复号较小者。峰温为四节点连续认证上界的最高值。"])
    grid(lines,["流","方法","重复","总能耗","驻留","活动","切换","温度相关","外部","峰温上界","最小余量"],
         [(r["case"],r["arm"],r["rep"] or "—",fmt(r["J"]),*[fmt(r[k]) for k in PARTS],fmt(r["peak_C"]),fmt(r["slack_ms"])) for r in read("representatives") if r["case"] in ("N02","N09","N12")])
    lines.extend(["## 共同可靠流的物理分项差额","下表按任务流等权汇总实际代表排程（基线减本文），正值表示本文在该项耗能更低。各项与总差额对应同一批实际排程。"])
    differences = read("paired_components")
    comp_rows = []
    for a in ARMS[1:]:
        block = [r for r in differences if r["other"]==a]
        comp_rows.append((a,len(block),*[fmt(sum(float(r[k]) for r in block)/len(block) if block else None)
                                         for k in ("representative_difference_J",*PARTS)]))
    grid(lines,["对照","共同可靠流","总差 J","驻留 J","活动 J","切换 J","温度相关 J","外部 J"],comp_rows)
    lines.extend(["## 阶段开销","各阶段时间互斥。认证和证据写盘合并计时。未完成的调频调用计入未归因时间；遗传搜索中的认证已从遗传独占时间中扣除。"])
    grid(lines,["方法","计时合计","实例","构造及打分","认证及写盘","完成调频","候选交接和选择","遗传准备及独占搜索","文献调整","未归因"],
         [(r["arm"],fmt(r["charged_s"],1),fmt(r["instance"],1),fmt(r["construct_and_score"],1),fmt(r["cert_and_write"],1),fmt(r["completed_dp"],1),fmt(float(r["map_handoff"])+float(r["selection"]),1),fmt(float(r["ga_handoff"])+float(r["genetic"]),1),fmt(r["literature_adjustment"],1),fmt(r["unattributed"],1)) for r in read("stage_totals")])
    lines.extend(["## 失败与截止","下表只列实测原因。证书给出超温、期限违约程度；构造尚未完成时，两项物理量留空。成功单元也可能耗尽剩余搜索预算，逐次表分别列出是否已取得安全解和停止原因。"])
    reasons={"certificate deadline":"认证开始后到达截止","task timing construction failed":"逐任务时序构造未完成","quota pool empty":"窗口配额候选集为空","construction unfinished at deadline":"截止时构造未完成","no legal terminal delivered":"无完整可认证排程","delivered HOT; no SAFE":"已交付超温证书，未交付安全解","fault":"进程异常","cpu_guard":"资源保护触发"}
    grid(lines,["方法","原因","单元数"],[(r["arm"],reasons.get(r["outcome"],r["outcome"]),r["count"]) for r in read("failure_summary")])
    lines.extend(["## 逐次记录","每行是一份正式单元回执。完整排程指纹、峰温、能耗认证上下界和阶段计时见同目录 CSV。"])
    grid(lines,["流","方法","重复","实际结束 s","首解 s","最终解交付 s","J","峰温上界","期限余量","停止","结果"],
         [(r["case"],r["arm"],r["rep"],fmt(r["wall_s"]),fmt(r["first_s"]),fmt(r["last_s"]),fmt(r["J"]),fmt(r["peak_C"]),fmt(r["slack_ms"]),r["stop"],reasons.get(r["outcome"],r["outcome"])) for r in sorted(read("cells"),key=lambda r:(r["case"],ARMS.index(r["arm"]),int(r["rep"])))])
    b=read_json(OUT/"budget.json")
    lines.extend(["## 资源与证据核验"])
    grid(lines,["项目","数值"],[("登记/已执行/未启动",f'{b["registered"]}/{b["started"]}/{b["unstarted"]}'),
        ("名义预算（核秒）",b["nominal_core_seconds"]),("已发放上限之和（秒）",b["issued_s"]),
        ("计费墙钟之和（秒）",fmt(b["charged_s"])),("实际单元墙钟之和（秒）",fmt(b["actual_wall_sum_s"])),
        ("正式进程树合计（核秒）",fmt(b["formal"]["cpu_s"])),("正式批次经过时间（秒）",fmt(b["formal"]["elapsed_parallel_s"])),
        ("正式公共预热（核秒）",fmt((b["preparation"] or {}).get("cpu_s"))),
        ("物理归档（核秒）",fmt(b["archive_cpu_s"])),("物理归档核验（核秒）",fmt(verification["verification_cpu_s"])),
        ("已核验交付/在位解/截面",f'{verification["eligible_deliveries"]}/{verification["verified_incumbents"]}/{verification["checked_snapshots"]}'),
        ("唯一排程/证书字节版本",f'{verification["unique_physical_plans"]}/{verification["raw_certificate_variants"]}')])
    lines.extend(["各轮中性准入另列于 [准备成本表](results/tables/preflight_resources.csv)。若一次准备中断、缺少父进程总账，表中保留已记录的核秒下界。离线处理分步耗时见 [离线账本](results/offline_resources.json)。"])
    lines.extend(["## 冻结版本"])
    grid(lines,["用途","Git 提交"], [
        ("本次正式运行器、协议与准入",b["formal"]["source"]),
        ("第三章直接热感知调频","a38630d8b9e2a025e13992203e64b760b8e33870"),
        ("历史统一基线","bddb5fc21f51b32fcc7ac18c86699318951c5c86"),
        ("统一效率运行及离线接口","423c9417f3085be7e7f9f78280f3bc52690efaa2"),
        ("独立验证执行","911f4afc63fa12e74db58b4d8faf4cac75bece8f"),
        ("任务流预登记","77b81b5eaf290209741ba262277144fbeb572527"),
        ("文献方法适配及泛化","85969e8ed78cbab4d693122819ebe866e0721bb7"),
        ("遗传算法","c585f3461378c3188b4a032991cd875fa5fa4aa4")])
    lines.extend(["## 完整数值文件",""])
    for name,title in (("cells","逐次能耗、区间、热安全、首解与结束时间"),("flow_results","84 组能耗、单请求能耗、重复范围及中位绝对偏差"),
                       ("flow_pairs","72 个可靠性配对和逐流节能率"),("comparisons","六项配对统计"),
                       ("certificates","每份日志证书、交付时刻、资格、证书及轨迹指纹"),("steps","实际改进阶梯"),
                       ("snapshots","5、10、20、30、60 秒截面"),("representatives","选定的真实排程和五项能耗"),
                       ("paired_components","共同可靠流的真实代表排程物理分项差"),("stage_ledger","各单元独占阶段时间"),
                       ("failures","定时与温度诊断"),("unstarted","未启动登记")):
        lines.append(f"- [{title}](results/tables/{name}.csv)")
    lines.extend(["","各流可恢复排程、证书及温度轨迹见 [物理证据目录](results/physical)。原始日志及回执见 [审计目录](results/audit)。"])
    (HERE/"APPENDIX_zh.md").write_text("\n".join(lines)+"\n",encoding="utf8")


if __name__=="__main__":
    main()
