"""Build the Chinese numeric appendix from the verified load-level and paired tables."""
from itertools import combinations
from statistics import mean
from mix_data import ARMS,CASES,HERE,LEVELS,OLD,OUT,PARTS,PEAKS,TIMES,data,read_json
from appendix_ambient import fmt,grid


def main():
    b=read_json(OUT/"budget.json")
    v=read_json(OUT/"verification.json")
    assert v["passed"]
    lines=["# 任务类型比例实验数值附录","","A 类占比为 30%、50%、70% 的全部 756 个单元均为本批新运行。全部温度边界为 35°C，热节点限值为 80°C。下文的百分比先在匹配的基础任务流内计算，再对任务流等权汇总。空集合留空，表中显示为“—”。","","## 安全覆盖与求解时间"]
    grid(lines,["比例 %","方法","启动/36","安全/36","可靠流/12","成功首解中位 s","最终在位中位 s","实际结束中位 s"],
         [(r["mix_pct"],r["arm"],r["started"],r["safe"],r["reliable"],fmt(r["first_median_s"]),fmt(r["last_median_s"]),fmt(r["wall_median_s"])) for r in data("methods")])
    lines.extend(["## 同比例配对节能率","每流至少两次安全才可靠。认证上界严格低于对方下界才判胜，区间相接或重叠计平。节能率分母为对应基线能耗。"])
    grid(lines,["比例 %","基线","共同/12","均值 %","中位 %","最小 %","最大 %","胜/平/负","仅本文/仅基线/均未可靠"],
        [(r["mix_pct"],r["other"],r["common"],*[fmt(r[n+"_saving_pct"]) for n in ("mean","median","min","max")],
          "/".join(r[n] for n in ("win","overlap","loss")),"/".join(r[n] for n in ("proposed_only","baseline_only","neither"))) for r in data("comparisons")])
    lines.extend(["## 两个比例下的固定样本节能率","每行仅使用本文与指定基线在两个比例下均可靠的同一组流，两列均以该组流等权汇总。"])
    sub={(r["other"],int(r["low_pct"]),int(r["high_pct"]),int(r["mix_pct"])):r for r in data("pair_subset_savings")}
    grid(lines,["基线","两个比例 %","共同流数","流编号","较低比例节能 %","较高比例节能 %"],
        [(a,f"{lo}、{hi}",sub[a,lo,hi,lo]["n"],sub[a,lo,hi,lo]["cases"] or "—",fmt(sub[a,lo,hi,lo]["mean_saving_pct"]),
          fmt(sub[a,lo,hi,hi]["mean_saving_pct"])) for a in ARMS[1:] for lo,hi in combinations(LEVELS,2)])
    lines.extend(["## 三比例固定样本节能率"])
    sub={(r["other"],int(r["mix_pct"])):r for r in data("fixed_pair_savings")}
    grid(lines,["基线","三比例共同/12","流编号",*[f"{pct}% 节能率 %" for pct in LEVELS]],
        [(a,sub[a,30]["n"],sub[a,30]["cases"] or "—",*[fmt(sub[a,p]["mean_saving_pct"]) for p in LEVELS]) for a in ARMS[1:]])
    lines.extend(["## 同法跨比例变化","总能耗为包含 301 ms 尾段的整机积分。单请求能耗为总能耗乘 1000 后除以该比例的实际请求数。较高比例相对较低比例的变化率分别对两种能耗口径计算。"])
    grid(lines,["方法","低→高 %","共同流数","共同流","总能耗均变 %","单请求均变 %","仅低/仅高/均未可靠"],
        [(r["arm"],r["low_pct"]+"→"+r["high_pct"],r["n"],r["cases"] or "—",fmt(r["mean_change_pct"]),fmt(r["mean_per_request_change_pct"]),
          "/".join(r[n] for n in ("low_only","high_only","neither"))) for r in data("mix_comparisons")])
    fixed={(r["arm"],int(r["mix_pct"])):r for r in data("fixed_mix_energy")}
    grid(lines,["方法","三比例共同流","流编号",*[f"{pct}% J / mJ每请求" for pct in LEVELS]],
        [(a,fixed[a,30]["n"],fixed[a,30]["cases"] or "—",*[fmt(fixed[a,p]["mean_J"])+" / "+fmt(fixed[a,p]["mean_mJ_per_request"]) for p in LEVELS]) for a in ARMS])
    lines.extend(["## 各流总能耗与单请求能耗","每格依次给出安全次数/3、成功能耗中位数（J）、单请求平均能耗（mJ）。"])
    fx={(int(r["mix_pct"]),r["case"],r["arm"]):r for r in data("flow_results")}
    for pct in LEVELS:
        lines.append(f"### {pct}%")
        for label,arms in (("主比较",ARMS[:5]),("辅助比较",ARMS[5:])):
            lines.append(label)
            grid(lines,["流","请求数",*arms],[(o["id"],fx[pct,o["id"],"Proposed"]["requests"],*[(
                fx[pct,o["id"],a]["safe"]+"/3 · "+fmt(fx[pct,o["id"],a]["J"])+" · "+fmt(fx[pct,o["id"],a]["mJ_per_request"])
                if int(fx[pct,o["id"],a]["started"]) else "未启动") for a in arms]) for o in CASES])
    lines.extend(["## 热约束、期限及设备频率","安全排程按成功单元计。没有完整证书的构造失败没有可解释的峰温或期限余量；不可用、超温及域外候选保留在单独表内。"])
    ok=data("safe_peaks")
    counts=[]
    for p in LEVELS:
        for a in ARMS:
            xs=[r for r in ok if int(r["mix_pct"])==p and r["arm"]==a]
            counts.append((p,a,len(xs),fmt(max((float(r["peak_C"]) for r in xs),default=None)),
                fmt(min((float(r["thermal_margin_C"]) for r in xs),default=None)),fmt(min((float(r["slack_ms"]) for r in xs),default=None))))
    grid(lines,["比例 %","方法","成功运行","最高温度上界 °C","最小热余量 °C","最小期限余量 ms"],counts)
    grid(lines,["比例 %","方法","失败候选状态","唯一运行内排程","交付数","涉及运行","最高上界 °C"],
        [(r["mix_pct"],r["arm"],r["status"],r["unique_run_plan"],r["deliveries"],r["distinct_cells"],fmt(r["max_peak_upper_C"])) for r in data("candidate_status") if int(r["deliveries"])])
    lines.extend(["设备频率由完整排程证书中的频域切换及冻结档位表复原。按包含尾段的全时域计算驻留平均频率，切换期间保持上一档至切换完成。CPU 两核共享同一调频域。下表给出典型流的本文代表排程；全部方法和流的每档驻留秒数见频率表。"])
    fq={(int(r["mix_pct"]),r["case"],r["arm"],r["domain"]):r for r in data("frequency_residency")}
    grid(lines,["比例 %","流","CPU 平均 GHz","GPU 平均 GHz","NPU 平均 GHz","CPU/GPU/NPU 切换次数"],
        [(p,c,*[fmt(fq.get((p,c,"Proposed",d),{}).get("mean_residency_GHz")) for d in ("cpu","gpu","npu")],
          "/".join(fq.get((p,c,"Proposed",d),{}).get("domain_switch_count","—") for d in ("cpu","gpu","npu"))) for p in LEVELS for c in ("N02","N09","N12")])
    lines.extend(["## 三比例典型流的五项能耗","每项以 J 和 mJ/请求并列报告。代表排程选距成功重复中位能耗最近的真实排程，同距取较小重复号。"])
    grid(lines,["比例 %","流","方法","重复","总能耗","驻留","活动","切换","温度相关","外部"],
        [(r["mix_pct"],r["case"],r["arm"],r["rep"] or "—",fmt(r["J"])+" / "+fmt(r["mJ_per_request"]),
          *[fmt(r[k])+" / "+fmt(r[k.removesuffix("_J")+"_mJ_per_request"]) for k in PARTS])
         for r in data("representatives") if r["case"] in ("N02","N09","N12")])
    lines.extend(["## 交付时间截面","每格为该时点安全次数/36 与可靠流数/12。"])
    cov={(int(r["mix_pct"]),r["arm"],int(r["seconds"])):r for r in data("coverage")}
    grid(lines,["比例 %","方法",*[f"{s} s" for s in TIMES]],
         [(p,a,*[cov[p,a,s]["safe"]+"/36 · "+cov[p,a,s]["reliable"]+"/12" for s in TIMES]) for p in LEVELS for a in ARMS])
    lines.extend(["## 逐次观察","各比例每流每法三次。能耗和峰温仅在安全首解交付后有值。"])
    ix={(r["mix_pct"],r["case"],r["arm"],r["rep"]):r for r in data("cells")}
    for p in LEVELS:
        lines.append(f"### {p}%")
        rows=[]
        for e in data("census"):
            if int(e["mix_pct"])!=p:continue
            r=ix.get((e["mix_pct"],e["case"],e["arm"],e["rep"]),{})
            rows.append((e["case"],e["arm"],e["rep"],fmt(r.get("wall_s")),fmt(r.get("first_s")),fmt(r.get("last_s")),
                         fmt(r.get("J")),fmt(r.get("mJ_per_request")),fmt(r.get("peak_C")),fmt(r.get("slack_ms")),e["reason"]))
        grid(lines,["流","方法","重复","结束 s","首解 s","最终交付 s","J","mJ/请求","峰温上界","期限余量","结果"],rows)
    lines.extend(["## 异构分配与活动能耗","每种类型以该流该类请求总数为分母。下表列出三个预定任务流的本文安全代表排程，完整七法在逐请求映射和设备表中给出。"])
    allo={(int(r["mix_pct"]),r["case"],r["kind"],r["device"]):r for r in data("device_allocation") if r["arm"]=="Proposed"}
    grid(lines,["A类 %","流","类型","总请求","GPU 请求","NPU 请求","GPU 有效 s","NPU 有效 s"],
         [(pct,c,k,allo[pct,c,k,"gpu"]["type_total"],allo[pct,c,k,"gpu"]["requests_on_device"],allo[pct,c,k,"npu"]["requests_on_device"],
           fmt(allo[pct,c,k,"gpu"]["busy_s"]),fmt(allo[pct,c,k,"npu"]["busy_s"]))
           for pct in LEVELS for c in ("N02","N09","N12") for k in "AB" if (pct,c,k,"gpu") in allo])
    lines.extend(["## 冻结来源与资源核对"])
    grid(lines,["项目","数值"],[("本次正式执行提交",b["formal"]["source"]),("原始槽位来源",OLD),
        ("正式算法","a38630d8b9e2a025e13992203e64b760b8e33870"),("正式算法登记","a3a7505ca4c40663cb0e06cccd9eb2a531a0e006"),
        ("两温运行架构及证据发布","b376f175b3eee9021ba70b28ee60bd167b09e767"),("新增登记/已执行/阻塞",f'756/{b["started"]}/{756-b["started"]}'),
        ("历史复用单元",0),("新增名义核秒/发放上限秒",f'45360/{b["issued_s"]}'),
        ("新增正式实际核秒",fmt(b["formal"]["cpu_s"])),("新增正式并行经过时间 s",fmt(b["formal"]["elapsed_parallel_s"])),
        ("公共预热核秒",fmt((b["preparation"] or {}).get("cpu_s"))),("采集与物理回读核秒",fmt(b["collection_cpu_s"])),
        ("独立表格核验核秒",fmt(v["verification_cpu_s"])),("冻结槽位与适配接口","c02cb8ce605f844657ac3cef624a874f33259806"),
        ("新增唯一排程",v.get("new_unique_plans",0)),("三比例交付/在位台阶/时间截面",f'{v["eligible_certificates"]}/{v["incumbents"]}/{v["snapshots"]}')])
    lines.extend(["## 完整数据入口",""])
    for n,title in (("cells","逐次运行"),("census","完整分母与阻塞登记"),("flow_results","逐流重复波动与能耗"),
       ("flow_pairs","同比例逐流配对"),("pair_subset_flows","两比例固定比较流"),("fixed_pair_flows","三比例固定比较流"),
       ("mix_pairs","同法跨比例逐流能耗变化"),("mix_components","同法跨比例的总量与单位请求分项差额"),
       ("device_allocation","按类型及设备的任务数量与比例"),("device_activity","节点活动能耗、计算时间和利用率"),("frequency_residency","全部实际代表排程每域各频档驻留"),("constraints","代表排程约束压力"),
       ("safe_peaks","成功排程"),("failed_candidates","失败候选"),("snapshots","计时截面"),("stage_ledger","互斥阶段开销"),
       ("failures","失败诊断"),("preflight_resources","预检资源")):
        lines.append(f"- [{title}](results/tables/{n}.csv)")
    lines.extend(["","[正式输入逐流清单](inputs/registrations.csv) · [原始证据目录](results/physical) · [完整核验](results/verification.json)"])
    (HERE/"APPENDIX_zh.md").write_text("\n".join(lines)+"\n",encoding="utf8")


if __name__=="__main__":
    main()

