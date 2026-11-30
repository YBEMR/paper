"""Build the Chinese paper-facing report and evidence appendix from final tables."""
from analyze import OUT, HERE, LEVELS, data


def num(value, digits=2):
    return "—" if value is None else f"{value:.{digits}f}"


def timed(value,digits=2):
    return "—" if value is None else f"{value:.{digits}f} s"


def signed(value):
    return "—" if value is None else f"{value:+.2f}%"


def pct(value):
    return "—" if value is None else f"{value:.1%}"


def build():
    a = data.read_json(OUT/"analysis.json")
    disk = data.read_json(OUT/"storage_ledger.json")
    adm = data.read_json(HERE/"config/admission.json")
    reports = ["# 第四章不同任务类型比例下的求解效率对比","",
        "在 30%、50%、70% 下比较第四章、第三章 20 秒版和第三章 60 秒版。"
        "三种方法均从空排程开始，同一比例和任务流内使用相同请求。环境温度固定 35 °C。三档请求数相同，实际类型和计算需求可变。可靠任务流指三次中至少两次取得按时交付的安全排程。"
        "安全认证同时检查连续温度上界和期限。","",
        f"登记 324 次运行，实际启动 {disk['started']} 次，未启动 {disk['unstarted']} 次。"
        "研究使用两种时间指标。首解是第一个安全排程交付的时间。等质量时间是首次交付能耗上界达到同期长预算参考值 1.01 倍以内的安全排程的时间。","",
        "## 安全覆盖和首解","",
        "| A 类占比 | 第四章可靠流／安全运行 | 第三章 20 秒版 | 第三章 60 秒版 | 第四章相对 20 秒版首解节时中位数 |",
        "|---|---:|---:|---:|---:|"]
    for t in LEVELS:
        ss = [r for r in a["safety"] if r["mix_pct"]==t]
        p = next(r for r in a["pairs_first"] if r["mix_pct"]==t and r["comparator"]=="Ch3-20")
        coverage = [f'{r["reliable_flows"]}/12 · {r["safe_runs"]}/36' for r in ss]
        reports.append(f'| {t}% | '+" | ".join(coverage)+f' | {timed(p["median_saving_s"])}（{p["common"]} 对） |')
    cover = {r["mix_pct"]:r["reliable_flows"] for r in a["safety"] if r["arm"]=="Ch4"}
    saving = [r for r in a["pairs_first"] if r["comparator"]=="Ch3-20" and r["common"]]
    sooner = [str(r["mix_pct"])+"%" for r in saving if r["median_saving_s"]>0]
    later = [str(r["mix_pct"])+"%" for r in saving if r["median_saving_s"]<0]
    reports += ["",f"A 类占比从 30% 到 50% 再到 70%，第四章可靠覆盖依次为 {cover[30]}/12、{cover[50]}/12、{cover[70]}/12。"]
    if sooner:
        reports.append("按共同成功的配对中位数，第四章在 "+"、".join(sooner)+" 更早交付首解。")
    if later:
        reports.append("同一口径下，第三章 20 秒版在 "+"、".join(later)+" 更早交付首解。")
    reports += ["","首解节时为同组成、同流、同复次基线用时减第四章用时。正数表示第四章更快。只在双方成功的运行上计算。","",
        "## 达标时间与能耗质量","",
        "| A 类占比 | 第四章达标 | 第三章 20 秒版达标 | 第三章 60 秒版达标 | 相对 20 秒版等质量加速 | 相对 60 秒版等质量加速 |",
        "|---|---:|---:|---:|---:|---:|"]
    for t in LEVELS:
        rows = [r for r in a["quality"] if r["mix_pct"]==t and r["tolerance_pct"]==1]
        pairs = [r for r in a["paired_quality"] if r["mix_pct"]==t and r["tolerance_pct"]==1]
        rates = [f'{r["hits"]}/{r["with_reference"]}（{pct(r["rate"])}）' if r['with_reference'] else '—' for r in rows]
        speed = [f'{num(r["median_speedup"])}×（{r["both"]} 对）' if r["both"] else '—（0 对）' for r in pairs]
        reports.append(f'| {t}% | '+" | ".join(rates+speed)+" |")
    reports += ["", "达标率分母只包括具备可靠参照的运行。缺参照的运行仍计入安全覆盖分母。加速比在双方达标的配对内取中位数，1 倍表示用时相同。","",
        "| A 类占比 | 相对 20 秒版平均能耗变化 | 相对 60 秒版平均能耗损失 | 相对 60 秒版最大损失 |",
        "|---|---:|---:|---:|"]
    for t in LEVELS:
        s,l = [r for r in a["energy"] if r["mix_pct"]==t]
        reports.append(f'| {t}% | {signed(s["mean_loss_pct"])}（{s["common_reliable"]} 流） | '
                       f'{signed(l["mean_loss_pct"])}（{l["common_reliable"]} 流） | {signed(l["max_loss_pct"])} |')
    fixed=a["fixed_common_reliable"]["Ch3-60"]
    cross=[r["fixed_mean_loss_pct"] for r in a["energy"] if r["comparator"]=="Ch3-60"]
    reports += [""]
    if fixed:
        reports.append(f"固定 {len(fixed)} 条跨比例双方共同可靠的任务流后，30%、50%、70% 的平均能耗损失依次为 "+"、".join(signed(x) for x in cross)+"。")
    else:
        reports.append("三档之间没有第四章与长预算版始终共同可靠的任务流，跨比例能耗损失缺少固定样本。")
    lower=a["fixed_common_30_50"]["Ch3-60"]
    if lower:
        values=[r["fixed_30_50_mean_loss_pct"] for r in a["energy"] if r["comparator"]=="Ch3-60" and r["mix_pct"] in (30,50)]
        reports.append(f"仅比较 30% 与 50%，固定双方共同可靠的 {len(lower)} 条流，平均损失分别为 {signed(values[0])} 和 {signed(values[1])}。")
    reports += ["", "能耗比较使用双方可靠流各自最终完整系统能耗的中位数。负值表示第四章更省电。"
        "上表各比例的配对集合可能不同，跨比例比较使用附录的固定共同可靠流。","",
        "## 提前调频与覆盖局限","",
        "| A 类占比 | 触发／完成／恢复 | 实耗中位数 | 直接节能中位数／有安全直接结果 | 首次达标来自提前调频次数 |",
        "|---|---:|---:|---:|---:|"]
    for r in a["early"]:
        reports.append(f'| {r["mix_pct"]}% | {r["triggered"]}／{r["completed"]}／{r["resumed"]} | '
                       f'{timed(r["elapsed_median_s"],3)} | {num(r["direct_saving_median_J"],4)} J／{r["direct_verified"]} 次 | {r["hits_by_stage"].get("early",0)} |')
    stage_lookup={(r["mix_pct"],r["arm"]):r for r in a["stages"]}
    construction = [f'{t}% 下 {timed(stage_lookup[t,"Ch4"]["construct_score_median_s"])} 对 '
                    f'{timed(stage_lookup[t,"Ch3-20"]["construct_score_median_s"])}' for t in LEVELS]
    reports += ["","按阶段计时，第四章与第三章 20 秒版的构造和打分耗时中位数分别为 "
                +"、".join(construction)+"。这些时间反映整段搜索中的实际开销。"]
    hi = next(r for r in a["quality"] if r["mix_pct"]==70 and r["arm"]=="Ch4" and r["tolerance_pct"]==1)
    h60 = next(r for r in a["safety"] if r["mix_pct"]==70 and r["arm"]=="Ch3-60")
    reports += ["",f'70% A 类占比下，第三章长预算版有 {h60["reliable_flows"]} 条流达到可靠标准。'
        f'第四章的 36 次运行中有 {hi["missing_reference"]} 次缺少可靠能耗参照。'
        "有限预算内没有交付安全解只能说明本次求解未成功，理论可行性仍需单独判断。","",
        "[详细附录](APPENDIX_zh.md) · [六组双语图](results/figures) · [结果表](results/tables) · [复现](REPRODUCE.md)",""]
    allocation={(int(r["mix_pct"]),r["kind"],r["device"]):r for r in data.read("device_type_pair_summary")}
    utilization={(int(r["mix_pct"]),r["device"]):r for r in data.read("device_busy_pair_summary")}
    reports[-2:-2]=["## GPU／NPU 分配","",
        "每条流选取最接近该方法能耗中位数的真实安全排程。下表按共同可靠流对比第四章与第三章 20 秒版，"
        "各类型分配占比使用该类型请求数，利用率使用含 301 ms 尾段的完整时域。","",
        "| A 类占比 | 共同可靠流 | A 分给 NPU，第四章／第三章 | B 分给 NPU，第四章／第三章 | GPU 利用率 | NPU 利用率 |",
        "|---|---:|---:|---:|---:|---:|"]
    insert_at=len(reports)-2
    for t in LEVELS:
        x,y=(allocation.get((t,k,"NPU")) for k in ("A","B"))
        g,n=(utilization.get((t,k)) for k in ("GPU","NPU"))
        def rates(row,name):
            return "—" if row is None else f'{float(row["ch4_"+name]):.1%}／{float(row["ch3_20_"+name]):.1%}'
        values=[str(x["common_reliable"]) if x else "0",rates(x,"share"),rates(y,"share"),
                rates(g,"utilization"),rates(n,"utilization")]
        reports.insert(insert_at,f"| {t}% | "+" | ".join(values)+" |")
        insert_at+=1
    common=a["fixed_common_reliable"]["Ch3-20"]
    notes=[""]
    if common:
        rates=[f'{float(allocation[t,"A","NPU"]["fixed_ch4_share"]):.1%}' for t in LEVELS]
        notes.append(f"固定三个比例下与第三章 20 秒版始终共同可靠的 {len(common)} 条流，第四章将 A 类分配给 NPU 的比例依次为 "
                     +"、".join(rates)+"。")
    notes+=["设备分配和计时用于描述运行表现。能耗对比无法单独识别低成本配额的因果影响。",""]
    reports[insert_at:insert_at]=notes
    (HERE/"REPORT_zh.md").write_bytes("\n".join(reports).encode())
    app = ["# 第四章A 类占比实验附录","",
        "## 冻结对象和运行核查","",
        f'- 统一算法登记主分支 `{data.read_json(HERE/"config/source_audit.json")["registry_main"]}`。',
        f'- 三档负载正式入口和准入冻结 `{disk["source"]}`。',
        "- 第三章正式算法 `a38630d8b9e2a025e13992203e64b760b8e33870`，第四章正式算法 `a4281f66568b7d887b3916faa6c165c74d3e9407`。",
        "- 第三章任务类型比例实验 `c9bbaf8c50306e01bd648610bdc446bd639d111b`，输入冻结 `c02cb8ce605f844657ac3cef624a874f33259806`，运行器和准入 `b1be25a65743ae05f1315bab364d990733705d11`。",
        "- 第四章统一效率 `1e65926e2806687e14e565a1aaa133d47566fbb2`，第四章环境温度 `b6b7171a671ed2f594a964b8795eb9626afd2cd2`。",
        f'- 同流固定物理核，使用 {len(adm["cores"])} 个物理核。峰值批次原始文件为 {disk["raw_peak_bytes"]/2**20:.1f} MiB。'
        f'档案保留的实际求解批次最低 F 盘余量为 {min((w["minimum_host_free_bytes"] for w in disk["waves"]),default=0)/2**30:.2f} GiB。',
        "- 逐请求身份、类型、相位和期限通过闭式验证，搜索与调频构造器使用同一份注册表。三档中性算例实跑提前调频及 SAFE 末段，HOT 使用诊断分类阈值创建种子并指定提名，实际调频与后认证使用冻结的 80 °C 模型。",
        "- 第四章、第三章 20 秒版、第三章 60 秒版对应 C、A、R。各比例固定到达槽位，stream 保留原顺序，kind 决定实际执行和功耗。环境和功耗参考均为 35 °C。",
        "- 预选 N02、N08、N12。代表流图画实际在位阶梯，在线交付前留空，没有安全证书的复次保留原记录。",
        "", "## 质量容差与完整分母","",
        "| 容差 | 负载 | 方法 | 登记 | 有参考 | 达标 | 未达标 | 缺参照 | 达标中位时间（s） |",
        "|---:|---:|---|---:|---:|---:|---:|---:|---:|"]
    for r in a["quality"]:
        app.append(f'| {r["tolerance_pct"]}% | {r["mix_pct"]}% | {r["arm"]} | {r["registered"]} | '
                   f'{r["with_reference"]} | {r["hits"]} | {r["misses"]} | {r["missing_reference"]} | {num(r["hit_median_s"])} |')
    app+=["","## 配对达标","",
        "| 容差 | 负载 | 对比 | 双方 | 仅第四章 | 仅基线 | 均未达标 | 缺参照 | 节时中位数（s） | 加速比中位数 |",
        "|---:|---:|---|---:|---:|---:|---:|---:|---:|---:|"]
    for r in a["paired_quality"]:
        app.append(f'| {r["tolerance_pct"]}% | {r["mix_pct"]}% | {r["comparator"]} | {r["both"]} | '
                   f'{r["ch4_only"]} | {r["base_only"]} | {r["neither"]} | {r["missing_reference"]} | '
                   f'{num(r["median_saving_s"])} | {num(r["median_speedup"])} |')
    app+=["", "## 安全证书及失败","",
        "| 负载 | 方法 | 最高峰温上界（°C） | 最小期限余量（ms） | 运行结果 |",
        "|---:|---|---:|---:|---|"]
    for r in a["safety"]:
        app.append(f'| {r["mix_pct"]}% | {r["arm"]} | {num(r["max_peak_upper_C"],4)} | '
                   f'{num(r["min_slack_ms"],4)} | {r["failure_detail"]} |')
    app+=["", "## 共同可靠流能耗","",
        "| 负载 | 对比 | 共同可靠 | 胜／平／负 | 同组成均值 | 最大损失 | 跨比例固定样本均值 |",
        "|---:|---|---:|---:|---:|---:|---:|"]
    for r in a["energy"]:
        app.append(f'| {r["mix_pct"]}% | {r["comparator"]} | {r["common_reliable"]} | '
                   f'{r["win"]}／{r["tie"]}／{r["loss"]} | {signed(r["mean_loss_pct"])} | '
                   f'{signed(r["max_loss_pct"])} | {signed(r["fixed_mean_loss_pct"])} |')
    app.append("\n三种方法均可靠的流数按 30%、50%、70% 顺序为"+"、".join(str(a["common_all_three"][str(t)]) for t in LEVELS)+"。")
    for arm,values in a["fixed_common_reliable"].items():
        app.append(f'\n对比 {arm} 的固定共同可靠流合计 {len(values)} 条。'+"、".join(values))
    for arm,values in a["fixed_common_30_50"].items():
        app.append(f"\n仅比较 30% 与 50% 时，对比 {arm} 的固定共同可靠流为 {len(values)} 条。"+"、".join(values))
    app+=["","## 求解阶段与配额工作量","",
        "| 负载 | 方法 | 初始化（s） | 构造和打分（s） | 认证与写入（s） | 提前调频（s） | 末段调频（s） | 配额组合检查次数 |",
        "|---:|---|---:|---:|---:|---:|---:|---:|"]
    for r in a["stages"]:
        values=[num(r[n+"_median_s"],3) for n in ("init","construct_score","certify_write","early_refine","tail_refine")]
        app.append(f'| {r["mix_pct"]}% | {r["arm"]} | '+" | ".join(values)+f' | {num(r["quota_checks_median"],1)} |')
    app+=["","以上为已启动运行的中位数，认证计入认证阶段。逐次数据还保留其他开销、配额组数、名额与热传播次数。"
        "单请求能耗由安全排程完整系统能耗除以该流的冻结请求数。"
        "低成本配额与提前调频的观测用于描述实际求解过程。","",
        "[输入哈希及中性准入](config/admission.json) · [版本证据](config/source_audit.json) · "
        "[逐请求和构造器核查](config/input_audit.json) · [HOT 预检](config/hot_preflight.json) · "
        "[归档恢复预检](config/archive_preflight.json) · [逐次和汇总统计](results/tables) · [存储账本](results/storage_ledger.json)",""]
    app += ["## 异构设备数值表","",
        "[按流类型分配](results/tables/device_type_flows.csv) · [按流设备利用率](results/tables/device_busy_flows.csv) · "
        "[同预算配对类型分配](results/tables/device_type_pairs.csv) · [同预算配对设备占用](results/tables/device_busy_pairs.csv) · "
        "[设备分配配对均值](results/tables/device_type_pair_summary.csv) · [利用率配对均值](results/tables/device_busy_pair_summary.csv)","",
        "GPU 和 NPU 各有一台，设备有效计算时间取所认证主任务在实际频档的时长之和。配对均值对共同可靠流等权。设备汇总中的 fixed 列使用三个比例下始终共同可靠的固定流。"
        "每个类型的 GPU 与 NPU 比例之和为 1。排程选取以代表能耗距离为第一排序键，之后按重复编号和排程哈希确定。",""]
    (HERE/"APPENDIX_zh.md").write_bytes("\n".join(app).encode())


if __name__=="__main__":
    build()
