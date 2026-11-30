"""Write the Chinese report and full numerical appendix from verified observations."""
from collections import Counter, defaultdict
from pathlib import Path
from statistics import mean, median
import sys

from settings import GROUPS, SETTINGS

HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/"ch3_formal_energy_evaluation"))
import formal_data as data

OUT = HERE/"results"
data.TABLES = OUT/"tables"
NAMES = {
    "Default":"默认配置", "Window-1000-Control":"1 秒窗口，250 ms 信息更新",
    "Window-500-Control":"500 ms 窗口，250 ms 信息更新", "Window-250-Control":"250 ms 窗口，250 ms 信息更新",
    "Quota-4":"每频档组合最多 4 个候选", "Quota-6":"每频档组合最多 6 个候选",
    "Beam-8":"初始束宽 8", "Beam-16":"初始束宽 16", "Heat-125":"125 ms 热预测网格",
    "Heat-500":"500 ms 热预测网格", "Map-2":"最多提名 2 个映射", "Map-6":"最多提名 6 个映射",
    "Time-57-3":"57 秒搜索分界，3 秒调频", "Time-50-10":"50 秒搜索分界，10 秒调频",
}
GROUP_NAMES = {"window":"规划窗口及信息更新","quota":"配额候选上限","beam":"初始束宽",
               "heat":"热预测网格","maps":"映射提名数","time":"时间分配","overview":"相对默认配置"}


def fmt(x, decimals=2, suffix=""):
    return "—" if x in (None,"") else f"{float(x):.{decimals}f}"+suffix


def group(rows):
    result=defaultdict(list)
    for r in rows:
        result[r["arm"]].append(r)
    return result


def stat(rows,k,fn=mean):
    xs=[float(r[k]) for r in rows if r.get(k) not in ("",None)]
    return fn(xs) if xs else None


def grid(lines, columns, rows):
    lines.extend(["","| "+" | ".join(columns)+" |", "| "+" | ".join(["---"]*len(columns))+" |"])
    for row in rows:
        assert len(row)==len(columns),row
        lines.append("| "+" | ".join(str(x) for x in row)+" |")
    lines.append("")


def reports():
    audit=data.read_json(OUT/"verification.json")
    budget=data.read_json(OUT/"budget.json")
    assert audit["passed"]
    comparisons=data.read("comparisons")
    fixed=data.read("fixed_samples")
    methods={row["arm"]:row for row in data.read("coverage") if row["seconds"]=="60"}
    per_run=group(data.read("cells"))
    search=group(data.read("search_metrics"))
    stage=group(data.read("stage_ledger"))
    map_rows=group(data.read("map_metrics"))
    retries=group(data.read("retry_metrics"))
    thermal=data.read("thermal_error_summary")
    by_pair={r["arm"]:r for r in comparisons if r["group"]=="overview"}
    default=methods["Default"]
    content=["# 搜索与调频参数对能耗和安全覆盖的影响","",
        f'在 35°C、每条请求期限 300 ms、每次求解 60 秒的条件下，默认算法登记 36 个单元，取得 {default["started"]} 个有效回执，其中安全交付 {default["safe"]} 次。可靠完成 {default["reliable"]} 条任务流。每条流三次中至少两次安全交付才计为可靠。',""]

    if audit["blocked"]:
        content.extend([f'存储故障造成 {audit["blocked"]} 个已签发单元缺少有效结束回执。恢复前已有 '
            f'{budget["formal"]["pre_reboot_receipts"]} 份有效回执，恢复后续跑 {budget["formal"]["resumed_receipts"]} 个未签发单元。'
            '受影响单元保留在预登记分母，单元缺失按故障登记。', ""])
    paired_window=next(r for r in fixed if r["group"]=="window" and r["arm"]=="Window-250-Control")
    if int(paired_window["n"]):
        short=methods["Window-250-Control"]
        shared=methods["Window-1000-Control"]
        content.extend([f'提前降频信息均每 250 ms 更新时，把规划窗口从 1 秒缩到 250 ms，可靠覆盖从 '
            f'{shared["reliable"]} 条降至 {short["reliable"]} 条。同一组 {paired_window["n"]} 条可靠流的平均能耗变化 '
            f'{fmt(paired_window["mean_change_pct"],suffix="%")}。',""])
    beams=[methods[a]["reliable"] for a in GROUPS["beam"]]
    build_rows=group(data.read("beam_metrics"))
    initial_times=[]
    for arm in GROUPS["beam"]:
        widths=[float(r["end_s"])-float(r["start_s"]) for r in build_rows[arm]
                if r["width"]==str(SETTINGS[arm].initial_width) and r["complete"]=="1"]
        initial_times.append(fmt(median(widths) if widths else None,1))
    content.extend([f'初始束宽为 4、8、16 时，可靠覆盖分别为 {"、".join(beams)} 条。已完成的初始构造耗时中位数分别为 '
        f'{"、".join(initial_times)} 秒。仅统计三种束宽都可靠的固定任务流时，扩大初始束宽的节能优势消失。',""])
    quota=next(r for r in fixed if r["group"]=="quota" and r["arm"]=="Quota-4")
    if quota["n"]!="0":
        content.extend([f'每个频档组合最多评价 4 个配额候选，可靠覆盖仍为 {methods["Quota-4"]["reliable"]} 条。'
            f'在 {quota["n"]} 条共同可靠流上，平均能耗相对默认变化 {fmt(quota["mean_change_pct"],suffix="%")}。'
            f'首解中位时间为 {fmt(stat(per_run["Quota-4"],"first_s",median))} 秒，默认值为 {fmt(stat(per_run["Default"],"first_s",median))} 秒。'
            f'逐次已记录的重放均时从 {fmt(stat(search["Default"],"replay_s"))} 秒降到 {fmt(stat(search["Quota-4"],"replay_s"))} 秒。'
            '截断发生在原候选生成之后。',""])
    content.extend([f'每次平均完成的映射数在上限 2、4、6 时分别为 '
        f'{"、".join(fmt(stat(search[a],"maps_completed")) for a in GROUPS["maps"])}。'
        '提名上限从 4 增到 6 后，固定调频时间内的平均完成数量与平均能耗均未改善。',""])
    if thermal:
        values=[]
        for grid_ms in (125,250,500):
            sub=[r for r in thermal if r["grid_ms"]==str(grid_ms)]
            values.append(fmt(stat(sub,"mae_C"),3))
        content.extend([f'用同一条完整排程和同一物理观察时点比较，125、250、500 ms 网格的温度平均绝对误差分别为 '
            f'{"、".join(values)}°C。误差评估使用 {len(thermal)//3} 条三个网格均可靠的任务流。',""])
    improvements=[r for r in comparisons if r["group"]=="overview" and int(r["win"])>0 and r["arm"]!="Default"]
    if improvements:
        choices=sorted(improvements,key=lambda r:(-int(r["win"]),float(r["min"])))[:3]
        examples=[f'{NAMES[r["arm"]]}在 {r["win"]}/{r["common"]} 条共同可靠流上更省电' for r in choices]
        content.extend(["替代配置的逐流收益并不均匀。"+"，".join(examples)+"。",""])
    dominates=[NAMES[a] for a,r in by_pair.items() if a!="Default" and int(r["common"])>=int(default["reliable"])
        and int(r["baseline_only"])==0 and int(r["loss"])==0 and int(r["win"])>0]
    if dominates:
        message="在本批覆盖原默认可靠流且逐流能耗区间未出现劣势的设置为"+"、".join(dominates)+"。比较其首解和计算开销仍需结合下表。"
    else:
        message="默认的 1 秒规划窗口、初始束宽 4 和 55 秒正常分界在本批取得完整可靠覆盖。4 候选上限在该覆盖下缩短首解并略省电。热网格加粗可减少传播开销，同时增大同排程预测误差。"
    content.extend([message,
        "结论覆盖当前 12 条任务流、单因素梯度和每次 60 秒预算。时间分配在分界前已有安全解时生效。提名上限仅在存在足量映射且预算允许时形成完整比较。","",
        "## 同流对照与计算代价","",
        "下表以原生默认配置作分母。能耗先取每条流成功重复的中位数，再在两组共同可靠流上等权汇总。能耗变化为负时表示变体节能。"])
    grid(content,["配置","安全交付","可靠流","配对数","平均能耗变化","首解中位 s","实际结束中位 s"],
         [(NAMES[a],r["safe"]+"/36",r["reliable"]+"/12",by_pair[a]["common"],fmt(by_pair[a]["mean"],suffix="%"),
           fmt(stat(per_run[a],"first_s",median)),fmt(stat(per_run[a],"wall_s",median))) for a,r in methods.items()])

    content.extend(["![默认配置与变体综合对比](results/figures/zh/07_overview.png)","",
       "窗口主对照以同为 250 ms 信息更新的 1000 ms 组作分母。候选上限采用原生有序前缀，完整生成后才截断，生成开销仍计入预算。"
       "映射按提名顺序执行，各设置合用同一每次求解截止。60 秒内的无安全结果保留在覆盖分母内。","",
       "[完整数值附录](APPENDIX_zh.md) · [图件说明](FIGURE_GUIDE.md) · [中英文图件](results/figures) · "
       "[逐次结果](results/tables/cells.csv) · [物理排程、热轨迹及证书](results/physical) · [复现说明](REPRODUCE.md)"])
    (HERE/"REPORT_zh.md").write_bytes(("\n".join(content)+"\n").encode())

    appendix=["# 参数敏感性实验数值附录","","## 逐组可靠配对","",
              "胜、平、负按成功重复的能耗认证区间是否分离判定。相对变化采用成功重复中位数。"]
    grid(appendix,["因素","变体","分母","配对数","均值 %","中位数 %","最小 %","最大 %","胜/平/负","仅变体/仅参照/均失败"],
         [(GROUP_NAMES[r["group"]],r["arm"],r["baseline"],r["common"],*(fmt(r[k]) for k in ("mean","median","min","max")),
          "/".join(r[k] for k in ("win","tie","loss")),"/".join(r[k] for k in ("variant_only","baseline_only","neither"))) for r in comparisons])
    appendix.append("## 固定共同可靠样本")
    grid(appendix,["因素","设置","共同流","固定流数","平均 J","相对变化 %"],
      [(GROUP_NAMES[r["group"]],r["arm"],r["cases"] or "—",r["n"],fmt(r["mean_J"]),fmt(r["mean_change_pct"])) for r in fixed if r["group"]!="overview"])
    appendix.append("## 搜索规模及时间")
    grid(appendix,["配置","初始构造完成","完成最大束宽中位","平均实际候选","平均生成 s","平均重放 s","平均预测 s","平均认证交付 s","平均调频 s","启动/完成映射","超温转安全"],
         [(a,sum(int(r["initial_complete"]) for r in search[a]),fmt(stat(search[a],"max_width_completed",median),1),
           *(fmt(stat(search[a],k)) for k in ("actual_candidates_per_group","candidates_s","replay_s","heat_s")),
           fmt(stat(stage[a],"cert_and_write")),fmt(stat(stage[a],"completed_dp")),
           "/".join(str(sum(int(r[k]) for r in map_rows[a])) for k in ("started","completed")),
           sum(int(r["hot_to_safe"]) for r in map_rows[a])) for a in SETTINGS])
    appendix.append("## 期限预留重试")
    retry_columns=("first_timing_failure","completed_retry_dp","legal_after_retry","safe_after_retry","improved_on_retry")
    grid(appendix,["配置","首轮时序失败","完成重试 DP","合法时序","安全交付","在位改善","重试 DP 秒","重试物理认证秒"],
          [(a,*(sum(int(r[k]) for r in retries[a]) for k in retry_columns),
            *(fmt(sum(float(r[k]) for r in retries[a]),3) for k in ("retry_completed_dp_s","retry_physical_s"))) for a in SETTINGS])
    appendix.extend(["首轮时序失败后在循环内进入 13 tick 重试。完成重试 DP 记录仅统计实际返回者，可能受硬截止截断。","",
        "## 成功重复的波动与能耗"])
    grid(appendix,["流","配置","安全次数","可靠","中位 J","极差 J","MAD J","单请求 mJ","最小期限余量 ms","最高连续上界 °C"],
        [(r["case"],r["arm"],r["safe"],r["reliable"],fmt(r["J"],5),fmt(r["range_J"],6),fmt(r["mad_J"],6),
          fmt(r["mJ_per_request"],4),fmt(r["min_slack_ms"],4),fmt(r["max_peak_C"],4)) for r in data.read("flow_results")])
    appendix.append("## 未取得完整安全排程的原因")
    failures=Counter((r["arm"],r["outcome"]) for r in data.read("failures"))
    grid(appendix,["配置","原因","单元数"],[(a,status,n) for (a,status),n in sorted(failures.items())])
    appendix.extend(["存储故障中断单列于阻塞登记，保留可读取原始文件。能耗比较采用有有效结束回执且证书按时交付的单元。",""])
    appendix.append("## 资源和来源")
    grid(appendix,["项目","值"],[
        ("正式执行冻结提交",budget["formal"]["source"]),
        ("原始输入提交","b7998513e9712775dfe8e26723ff00dd37eac2d9"),
        ("正式算法提交","a38630d8b9e2a025e13992203e64b760b8e33870"),
        ("版本登记","a3a7505ca4c40663cb0e06cccd9eb2a531a0e006"),
        ("登记/执行/阻塞",f'{audit["registered"]}/{audit["observations"]}/{audit["blocked"]}'),
        ("可核对的正式求解 CPU 核秒",fmt(budget["formal"]["cpu_s"],3)),
        ("回执缺失单元占用的已签发预算上限秒",budget["formal"].get("interrupted_reserved_s",0)),
        ("求解并行经过秒",fmt(budget["formal"]["elapsed_parallel_s"],3)),
        ("预检 CPU 核秒",fmt(data.read_json(HERE/"config"/"admission_pass.json")["cpu_s"],3)),
        ("物理证据采集和回读 CPU 核秒",fmt(budget["archive_cpu_s"],3)),
        ("不同物理排程/证书记录",f'{audit["distinct_plans"]}/{audit["logged_certificates"]}'),
    ])
    appendix.extend(["[逐次运行与交付分母](results/tables/cells.csv) · [阻塞登记](results/tables/blocked.csv) · "
       "[同流配对与负收益](results/tables/flow_pairs.csv) · [五项能耗差值](results/tables/paired_components.csv) · "
       "[时间截面](results/tables/snapshots.csv) · [分阶段核算](results/tables/stage_ledger.csv) · "
       "[搜索层](results/tables/layer_metrics.csv) · [束宽尝试](results/tables/beam_metrics.csv) · "
       "[热预测与连续认证](results/tables/forecast_vs_certificate.csv) · [同排程同物理时点误差](results/tables/thermal_same_schedule.csv) · "
       "[映射位置和收益](results/tables/map_metrics.csv) · [期限预留重试](results/tables/retry_metrics.csv) · "
       "[全量核验](results/verification.json)"])
    (HERE/"APPENDIX_zh.md").write_bytes(("\n".join(appendix)+"\n").encode())


if __name__=="__main__":
    reports()
