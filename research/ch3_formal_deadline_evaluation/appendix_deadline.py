"""Build the Chinese numeric appendix from the verified deadline-level and paired tables."""
from itertools import combinations
from statistics import mean
from deadline_data import ARMS,CASES,HERE,LEVELS,OLD,OUT,PARTS,PEAKS,TIMES,data,read_json
from appendix_ambient import fmt,grid


def main():
    b=read_json(OUT/"budget.json")
    v=read_json(OUT/"verification.json")
    assert v["passed"]
    lines=["# 请求期限正式实验数值附录","","200、300、400 ms 均来自本批次全新运行。全部温度边界为 35°C，热节点限值为 80°C。下文的百分比先在匹配的基础任务流内计算，再对任务流等权汇总。空集合留空，表中显示为“—”。","","## 安全覆盖与求解时间"]
    grid(lines,["期限 ms","方法","启动/36","安全/36","可靠流/12","成功首解中位 s","最终在位中位 s","实际结束中位 s"],
         [(r["deadline_ms"],r["arm"],r["started"],r["safe"],r["reliable"],fmt(r["first_median_s"]),fmt(r["last_median_s"]),fmt(r["wall_median_s"])) for r in data("methods")])
    lines.extend(["## 同期限配对节能率","每流至少两次安全才可靠。认证上界严格低于对方下界才判胜，区间相接或重叠计平。节能率分母为对应基线能耗。"])
    grid(lines,["期限 ms","基线","共同/12","均值 %","中位 %","最小 %","最大 %","胜/平/负","仅本文/仅基线/均未可靠"],
        [(r["deadline_ms"],r["other"],r["common"],*[fmt(r[n+"_saving_pct"]) for n in ("mean","median","min","max")],
          "/".join(r[n] for n in ("win","overlap","loss")),"/".join(r[n] for n in ("proposed_only","baseline_only","neither"))) for r in data("comparisons")])
    lines.extend(["## 两个期限下的固定样本节能率","每行仅使用本文与指定基线在两个期限下均可靠的同一组流，两列均以该组流等权汇总。"])
    sub={(r["other"],int(r["low_ms"]),int(r["high_ms"]),int(r["deadline_ms"])):r for r in data("pair_subset_savings")}
    grid(lines,["基线","两个期限 ms","共同流数","流编号","较低期限节能 %","较高期限节能 %"],
        [(a,f"{lo}、{hi}",sub[a,lo,hi,lo]["n"],sub[a,lo,hi,lo]["cases"] or "—",fmt(sub[a,lo,hi,lo]["mean_saving_pct"]),
          fmt(sub[a,lo,hi,hi]["mean_saving_pct"])) for a in ARMS[1:] for lo,hi in combinations(LEVELS,2)])
    lines.extend(["## 三期限固定样本节能率"])
    sub={(r["other"],int(r["deadline_ms"])):r for r in data("fixed_pair_savings")}
    grid(lines,["基线","三期限共同/12","流编号",*[f"{level} ms 节能率 %" for level in LEVELS]],
        [(a,sub[a,200]["n"],sub[a,200]["cases"] or "—",*[fmt(sub[a,p]["mean_saving_pct"]) for p in LEVELS]) for a in ARMS[1:]])
    lines.extend(["## 同法跨期限变化","总能耗为包含 401 ms 尾段的整机积分。单请求能耗为总能耗乘 1000 后除以该期限的实际请求数。从较严期限放宽后，逐流能耗变化率用（宽期限−严期限）/严期限，改善率取相反数，正改善表示节能。表中两次百分比均先作同流配对再等权平均。"])
    grid(lines,["方法","严→宽 ms","共同流数","共同流","总能耗改善 %","总能耗变化 %","单请求变化 %","仅低/仅高/均未可靠"],
        [(r["arm"],r["low_ms"]+"→"+r["high_ms"],r["n"],r["cases"] or "—",fmt(r["mean_improvement_pct"]),fmt(r["mean_change_pct"]),fmt(r["mean_per_request_change_pct"]),
          "/".join(r[n] for n in ("low_only","high_only","neither"))) for r in data("deadline_comparisons")])
    fixed={(r["arm"],int(r["deadline_ms"])):r for r in data("fixed_deadline_energy")}
    grid(lines,["方法","三期限共同流","流编号",*[f"{level} ms J / mJ每请求" for level in LEVELS]],
        [(a,fixed[a,200]["n"],fixed[a,200]["cases"] or "—",*[fmt(fixed[a,p]["mean_J"])+" / "+fmt(fixed[a,p]["mean_mJ_per_request"]) for p in LEVELS]) for a in ARMS])
    lines.extend(["## 各流总能耗与单请求能耗","每格依次给出安全次数/3、成功能耗中位数（J）、单请求平均能耗（mJ）。"])
    fx={(int(r["deadline_ms"]),r["case"],r["arm"]):r for r in data("flow_results")}
    for level in LEVELS:
        lines.append(f"### {level} ms")
        for label,arms in (("主比较",ARMS[:5]),("辅助比较",ARMS[5:])):
            lines.append(label)
            grid(lines,["流","请求数",*arms],[(o["id"],fx[level,o["id"],"Proposed"]["requests"],*[(
                fx[level,o["id"],a]["safe"]+"/3 · "+fmt(fx[level,o["id"],a]["J"])+" · "+fmt(fx[level,o["id"],a]["mJ_per_request"])
                if int(fx[level,o["id"],a]["started"]) else "未启动") for a in arms]) for o in CASES])
    lines.extend(["## 热约束、期限及设备频率","安全排程按成功单元计。没有完整证书的构造失败没有可解释的峰温或期限余量；不可用、超温及域外候选保留在单独表内。"])
    ok=data("safe_peaks")
    counts=[]
    for p in LEVELS:
        for a in ARMS:
            xs=[r for r in ok if int(r["deadline_ms"])==p and r["arm"]==a]
            counts.append((p,a,len(xs),fmt(max((float(r["peak_C"]) for r in xs),default=None)),
                fmt(min((float(r["thermal_margin_C"]) for r in xs),default=None)),fmt(min((float(r["slack_ms"]) for r in xs),default=None))))
    grid(lines,["期限 ms","方法","成功运行","最高温度上界 °C","最小热余量 °C","最小期限余量 ms"],counts)
    grid(lines,["期限 ms","方法","失败候选状态","唯一运行内排程","交付数","涉及运行","最高上界 °C"],
        [(r["deadline_ms"],r["arm"],r["status"],r["unique_run_plan"],r["deliveries"],r["distinct_cells"],fmt(r["max_peak_upper_C"])) for r in data("candidate_status") if int(r["deliveries"])])
    lines.append("候选超期根据真实请求绝对期限和实际完成时刻计算。60 秒求解截止、排程构造未完成、无法形成完整认证的候选单独计数；后两者没有可测的请求超期幅度。[违约及构造失败统计](results/tables/deadline_violation_summary.csv)")
    lines.extend(["设备频率由完整排程证书中的频域切换及冻结档位表复原。按包含尾段的全时域计算驻留平均频率，切换期间保持上一档至切换完成。CPU 两核共享同一调频域。下表给出典型流的本文代表排程；全部方法和流的每档驻留秒数见频率表。"])
    fq={(int(r["deadline_ms"]),r["case"],r["arm"],r["domain"]):r for r in data("frequency_residency")}
    grid(lines,["期限 ms","流","CPU 平均 GHz","GPU 平均 GHz","NPU 平均 GHz","CPU/GPU/NPU 切换次数"],
        [(p,c,*[fmt(fq.get((p,c,"Proposed",d),{}).get("mean_residency_GHz")) for d in ("cpu","gpu","npu")],
          "/".join(fq.get((p,c,"Proposed",d),{}).get("domain_switch_count","—") for d in ("cpu","gpu","npu"))) for p in LEVELS for c in ("N02","N09","N12")])
    from behavior_appendix import append_behavior
    append_behavior(lines)
    lines.extend(["## 三期限典型流的五项能耗","每项以 J 和 mJ/请求并列报告。代表排程选距成功重复中位能耗最近的真实排程，同距取较小重复号。"])
    grid(lines,["期限 ms","流","方法","重复","总能耗","驻留","活动","切换","温度相关","外部"],
        [(r["deadline_ms"],r["case"],r["arm"],r["rep"] or "—",fmt(r["J"])+" / "+fmt(r["mJ_per_request"]),
          *[fmt(r[k])+" / "+fmt(r[k.removesuffix("_J")+"_mJ_per_request"]) for k in PARTS])
         for r in data("representatives") if r["case"] in ("N02","N09","N12")])
    lines.extend(["## 交付时间截面","每格为该时点安全次数/36 与可靠流数/12。"])
    cov={(int(r["deadline_ms"]),r["arm"],int(r["seconds"])):r for r in data("coverage")}
    grid(lines,["期限 ms","方法",*[f"{s} s" for s in TIMES]],
         [(p,a,*[cov[p,a,s]["safe"]+"/36 · "+cov[p,a,s]["reliable"]+"/12" for s in TIMES]) for p in LEVELS for a in ARMS])
    lines.extend(["## 逐次观察","各期限每流每法三次。能耗和峰温仅在安全首解交付后有值。"])
    ix={(r["deadline_ms"],r["case"],r["arm"],r["rep"]):r for r in data("cells")}
    for p in LEVELS:
        lines.append(f"### {p}%")
        rows=[]
        for e in data("census"):
            if int(e["deadline_ms"])!=p:continue
            r=ix.get((e["deadline_ms"],e["case"],e["arm"],e["rep"]),{})
            rows.append((e["case"],e["arm"],e["rep"],fmt(r.get("wall_s")),fmt(r.get("first_s")),fmt(r.get("last_s")),
                         fmt(r.get("J")),fmt(r.get("mJ_per_request")),fmt(r.get("peak_C")),fmt(r.get("slack_ms")),e["reason"]))
        grid(lines,["流","方法","重复","结束 s","首解 s","最终交付 s","J","mJ/请求","峰温上界","期限余量","结果"],rows)
    lines.extend(["## 冻结来源与资源核对"])
    grid(lines,["项目","数值"],[("本次正式执行提交",b["formal"]["source"]),("历史 300 ms、301 ms 尾段独立参照",OLD),
        ("正式算法","a38630d8b9e2a025e13992203e64b760b8e33870"),("正式算法登记","a3a7505ca4c40663cb0e06cccd9eb2a531a0e006"),
        ("两温运行架构及证据发布","b376f175b3eee9021ba70b28ee60bd167b09e767"),("新增登记/已执行/阻塞",f'756/{b["started"]}/{756-b["started"]}'),
        ("历史复用单元",0),("新增名义核秒/发放上限秒",f'45360/{b["issued_s"]}'),
        ("新增正式实际核秒",fmt(b["formal"]["cpu_s"])),("新增正式并行经过时间 s",fmt(b["formal"]["elapsed_parallel_s"])),
        ("公共预热核秒",fmt((b["preparation"] or {}).get("cpu_s"))),("采集与物理回读核秒",fmt(b["collection_cpu_s"])),
        ("独立表格核验核秒",fmt(v["verification_cpu_s"])),
        ("新增唯一排程",v.get("new_unique_plans",0)),("三档期限交付/在位台阶/时间截面",f'{v["eligible_certificates"]}/{v["incumbents"]}/{v["snapshots"]}')])
    lines.extend(["## 完整数据入口",""])
    for n,title in (("cells","逐次运行"),("census","完整分母与阻塞登记"),("flow_results","逐流重复波动与能耗"),
       ("flow_pairs","同期限逐流配对"),("pair_subset_flows","两期限固定比较流"),("fixed_pair_flows","三期限固定比较流"),
       ("deadline_pairs","同法跨期限逐流能耗变化"),("deadline_components","同法跨期限的总量与单位请求分项差额"),
       ("frequency_residency","全部实际代表排程每域各频档驻留"),("constraints","代表排程约束压力"),
       ("safe_peaks","成功排程"),("failed_candidates","失败候选"),("snapshots","计时截面"),("stage_ledger","互斥阶段开销"),
       ("deadline_violation_summary","请求违约、热超限与未完成构造"),("failures","各次失败诊断"),("preflight_resources","预检资源")):
        lines.append(f"- [{title}](results/tables/{n}.csv)")
    lines.extend(["","[排程和物理证据](results/physical) · [完整核验](results/verification.json)"])
    lines.extend(["","[全部成功运行的请求级响应与等待](results/tables/run_request_metrics.csv.gz) · [全部运行实时性和调度行为](results/tables/run_constraints.csv) · [各次设备频档](results/tables/run_frequency_residency.csv) · [代表排程请求级响应与等待](results/tables/request_metrics.csv.gz) · [典型任务流逐阶段时序](results/tables/typical_stages.csv.gz) · [固定样本行为比较](results/tables/fixed_behavior.csv)"])
    (HERE/"APPENDIX_zh.md").write_text("\n".join(lines)+"\n",encoding="utf8")


if __name__=="__main__":
    main()

