"""Chinese appendix containing the matched support, edge cases, all units and resource records."""
from statistics import mean
from ambient_data import ARMS,CASES,HERE,OLD,OUT,PARTS,TEMPS,TIMES,data,read_json


def fmt(x,n=3):
    return "—" if x is None or x=="" else f"{float(x):.{n}f}"


def grid(lines,headers,rows):
    lines.extend(["","| "+" | ".join(headers)+" |","|"+"|".join("---" for _ in headers)+"|"])
    lines.extend("| "+" | ".join(str(v) for v in r)+" |" for r in rows)
    lines.append("")


def main():
    budget=read_json(OUT/"budget.json")
    verified=read_json(OUT/"verification.json")
    assert verified["passed"]
    lines=["# 三温正式数值附录","","25°C 和 45°C 来自本次交替运行，35°C 来自独立历史批次。能耗单位为 J，求解时间单位为 s，温度单位为 °C。表中“—”表示没有相应观测。完整精度保存在 CSV 中。","","## 安全覆盖与求解时间"]
    methods=data("methods")
    grid(lines,["环境","方法","执行/36","安全/36","可靠流/12","首解中位","最终在位中位","实际结束中位"],
        [(r["ambient"],r["arm"],r["started"],r["safe"],r["reliable"],fmt(r["first_median_s"]),fmt(r["last_median_s"]),fmt(r["wall_median_s"])) for r in methods])
    lines.extend(["首解与最终在位时间仅在成功重复中取中位数。实际结束时间包含监督与回收。","","## 同温度下的逐法配对","共同可靠要求双方在该流三次中各至少两次交付完整安全排程。每条任务流权重相同。胜、平、负使用成功重复的认证上下界分别取中位数判定，区间接触或相交计平。"])
    grid(lines,["环境","基线","共同/12","平均 %","中位 %","最小 %","最大 %","胜/平/负","仅本文/仅基线/均未可靠"],
         [(r["ambient"],r["other"],r["common"],*[fmt(r[k+"_saving_pct"]) for k in ("mean","median","min","max")],
           "/".join(r[k] for k in ("win","overlap","loss")),"/".join(r[k] for k in ("proposed_only","baseline_only","neither"))) for r in data("comparisons")])
    lines.extend(["## 同法跨温度的配对能耗变化","每条流变化率为（高温代表能耗 − 低温代表能耗）/低温代表能耗。汇总为逐流百分比的等权统计。共同样本可能随温度组合变化。"])
    grid(lines,["低→高","方法","共同/12","共同流","平均 %","中位 %","最小 %","最大 %","仅低/仅高/均未可靠"],
         [(r["low_C"]+"→"+r["high_C"],r["arm"],r["n"],r["cases"] or "—",
           *[fmt(r[k+"_change_pct"]) for k in ("mean","median","min","max")],"/".join(r[k] for k in ("low_only","high_only","neither"))) for r in data("temperature_comparisons")])
    lines.extend(["## 同法三温固定子集","每行只用同一算法在三个温度均可靠的任务流。各算法的固定子集可以不同。"])
    fixed={(r["arm"],int(r["ambient"])):r for r in data("fixed_temperature_energy")}
    grid(lines,["方法","三温共同/12","固定任务流","25°C J","35°C J","45°C J"],
         [(a,fixed[a,25]["n"],fixed[a,25]["cases"] or "—",*[fmt(fixed[a,t]["mean_J"]) for t in TEMPS]) for a in ARMS])
    fc=data("fixed_temperature_comparisons")
    grid(lines,["方法","共同/12","低→高","平均逐流变化 %","中位 %","最小 %","最大 %"],
         [(r["arm"],r["n"],r["low_C"]+"→"+r["high_C"],*[fmt(r[k+"_change_pct"]) for k in ("mean","median","min","max")]) for r in fc])
    lines.extend(["## 本文与基线的三温固定子集","每个基线单独取本文和该基线在三个温度均可靠的相同任务流，计算三组节能率。"])
    fs={(r["other"],int(r["ambient"])):r for r in data("fixed_pair_savings")}
    grid(lines,["基线","共同/12","共同流","25°C 平均 %","35°C 平均 %","45°C 平均 %"],
         [(a,fs[a,25]["n"],fs[a,25]["cases"] or "—",*[fmt(fs[a,t]["mean_saving_pct"]) for t in TEMPS]) for a in ARMS[1:]])
    lines.extend(["## 逐流覆盖与整机能耗","每格为成功次数/3 与成功重复的能耗中位数。精确能耗区间、峰温、最小余量、单请求平均能耗和重复范围见逐流 CSV。"])
    fx={(int(r["ambient"]),r["case"],r["arm"]):r for r in data("flow_results")}
    for t in TEMPS:
        lines.append(f"### {t}°C")
        for label,arms in (("主比较",ARMS[:5]),("辅助比较",ARMS[5:])):
            lines.append(label)
            grid(lines,["任务流","请求数",*arms],[(o["id"],o["requests"],*[
                "未运行" if not int(fx[t,o["id"],a]["started"]) else
                fx[t,o["id"],a]["safe"]+"/3 · "+fmt(fx[t,o["id"],a]["J"]) for a in arms]) for o in CASES])
    lines.extend(["## 时间截面","每格为安全运行/36 与可靠流/12。时间按完整物理证据与对应在线记录写完后的交付时点截取。"])
    cr={(int(r["ambient"]),r["arm"],int(r["seconds"])):r for r in data("coverage")}
    grid(lines,["环境","方法",*[str(t)+" s" for t in TIMES]],
         [(t,a,*[cr[t,a,sec]["safe"]+"/36 · "+cr[t,a,sec]["reliable"]+"/12" for sec in TIMES]) for t in TEMPS for a in ARMS])
    lines.extend(["## 安全排程与失败候选","最终安全排程按运行计数。未获安全结论的完整候选按温度、任务流、方法、重复及排程指纹去重，同一候选反复认证的次数见 CSV。覆盖可以包含既有安全结果也曾产生失败候选的单元，两类统计的观察单位分别列出。"])
    sp=data("safe_peaks")
    out=[]
    for t in TEMPS:
        for a in ARMS:
            block=[r for r in sp if int(r["ambient"])==t and r["arm"]==a]
            out.append((t,a,len(block),fmt(max((float(r["peak_C"]) for r in block),default=None)),
                        fmt(min((float(r["thermal_margin_C"]) for r in block),default=None)),
                        fmt(min((float(r["slack_ms"]) for r in block),default=None))))
    grid(lines,["环境","方法","成功运行","最高连续温度上界","最小温度余量","最小期限余量 ms"],out)
    grid(lines,["环境","方法","失败候选类别","单元内唯一候选","实际认证交付","涉及单元","最高连续上界","最大超80幅度"],
         [(r["ambient"],r["arm"],r["status"],r["unique_run_plan"],r["deliveries"],r["distinct_cells"],fmt(r["max_peak_upper_C"]),fmt(r["max_excess_over_80_C"])) for r in data("candidate_status") if int(r["deliveries"])])
    lines.extend(["完整认证器区分超温、模型域外和未决。模型有效温度范围为 20–100°C；域外结果用于登记模型适用范围，不作合法总能耗或节能率。若未完成构造且没有完整证书，温度和期限违约量留空。"])
    lines.extend(["## 五项能耗在升温时的变化","取同温度下最接近成功重复中位能耗的实际排程，同距取较小重复号。下表为三温固定子集上代表排程的平均差额（高温减低温，J）。分项可能同时受到所选排程变化的影响。"])
    component=data("temperature_components")
    out=[]
    for a in ARMS:
        for lo,hi in ((25,35),(35,45),(25,45)):
            selected=[r for r in component if r["arm"]==a and int(r["low_C"])==lo and int(r["high_C"])==hi and int(r["fixed_three"])]
            out.append((a,f"{lo}→{hi}",len(selected),*[fmt(mean(float(r[k]) for r in selected) if selected else None) for k in ("total_delta_J",*PARTS)]))
    grid(lines,["方法","低→高","固定流","总差","驻留","活动","切换","温度相关","外部"],out)
    lines.extend(["## 正式单元与失败诊断","自然结束与获得安全排程分别登记。无合法安全排程时能耗、首解和最终交付时间留空。35°C 行均为上一轮归档。"])
    census=data("census")
    cells={(r["ambient"],r["case"],r["arm"],r["rep"]):r for r in data("cells")}
    for t in TEMPS:
        lines.append(f"### {t}°C")
        out=[]
        for e in census:
            if int(e["ambient"])!=t:continue
            r=cells.get((e["ambient"],e["case"],e["arm"],e["rep"]),{})
            out.append((e["case"],e["arm"],e["rep"],fmt(r.get("wall_s")),fmt(r.get("first_s")),fmt(r.get("last_s")),
                        fmt(r.get("J")),fmt(r.get("peak_C")),fmt(r.get("slack_ms")),r.get("stop","—"),e["reason"]))
        grid(lines,["流","方法","重复","实际结束 s","首解 s","最终交付 s","能耗 J","峰温上界","期限余量","停止","结果"],out)
    lines.extend(["## 资源与证据"])
    hist=budget["history"]
    grid(lines,["项目","数值"],[("本次执行提交",budget["formal"]["source"]),("35°C 历史发布提交",OLD),
        ("主分支正式算法登记","a3a7505ca4c40663cb0e06cccd9eb2a531a0e006"),("正式算法冻结提交","a38630d8b9e2a025e13992203e64b760b8e33870"),
        ("35°C 是否满足比较复用条件","是" if hist["reuse_in_comparisons"] else "否，仅作历史参照"),
        ("新增登记/执行/阻塞",f'504/{budget["started"]}/{504-budget["started"]}'),("历史观测数",verified["historical_cells"]),
        ("新增名义核秒/发放上限秒",f'30240/{budget["issued_s"]}'),("新增正式进程树核秒",fmt(budget["formal"]["cpu_s"])),
        ("本批并行经过秒",fmt(budget["formal"]["elapsed_parallel_s"])),("已执行单元计费墙钟之和秒",fmt(budget["charged_s"])),
        ("正式公共预热核秒",fmt((budget["preparation"] or {}).get("cpu_s"))),
        ("历史复用文件哈希核验数",hist["file_count"]),("新增唯一排程数",verified.get("new_unique_plans",0)),
        ("已核验三温交付/在位解/截面",f'{verified["eligible_certificates"]}/{verified["incumbents"]}/{verified["snapshots"]}'),
        ("离线采集/核验核秒",fmt(budget["collection_cpu_s"])+" / "+fmt(verified["verification_cpu_s"]))])
    lines.extend(["中性准入、固定排程物理核验与运行时核查分列于[预检资源表](results/tables/preflight_resources.csv)。归档、统计与证据回读记入[离线资源表](results/offline_resources.json)。"])
    lines.extend(["## 数据与复现入口",""])
    for name,label in (("census","全部登记与阻塞原因"),("cells","逐次运行与认证结果"),("flow_results","逐流重复波动、热安全及单位请求能耗"),
       ("flow_pairs","同温逐流配对"),("temperature_pairs","跨温逐流配对"),("temperature_membership","三温固定集合资格"),
       ("fixed_pair_flows","本文与各基线固定集合"),("representatives","代表排程与五项物理能耗"),("temperature_components","跨温同流分项差"),
       ("steps","实际交付阶梯"),("snapshots","时间截面"),("stage_ledger","逐次互斥阶段开销"),("failures","失败诊断"),
       ("failed_candidates","非安全候选"),("safe_peaks","最终安全排程温度"),("certificates","全部确认证书与交付时刻")):
        lines.append(f"- [{label}](results/tables/{name}.csv)")
    lines.extend(["","[35°C 复用清单](inputs/reuse35_manifest.csv)及[复用判定](config/reuse35_decision.json)可核对来源。",
                  "[新增物理证据](results/physical)与[35°C 冻结证据](../ch3_formal_energy_evaluation/results/physical)均可用 restore_ambient.py 还原。"])
    (HERE/"APPENDIX_zh.md").write_text("\n".join(lines)+"\n",encoding="utf8")


if __name__=="__main__":
    main()

