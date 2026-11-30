"""Build the Chinese paper-facing report and evidence appendix from final tables."""
from analyze import OUT, HERE, TEMPS, data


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
    reports = ["# 第四章不同环境温度下的求解效率对比","",
        "在 25、35、45 °C 下比较第四章、第三章 20 秒版和第三章 60 秒版。"
        "三种方法均从空排程开始，使用相同请求。可靠任务流指三次中至少两次取得按时交付的安全排程。"
        "安全认证同时检查连续温度上界和期限。","",
        f"登记 324 次运行，实际启动 {disk['started']} 次，未启动 {disk['unstarted']} 次。"
        "研究使用两种时间指标。首解是第一个安全排程交付的时间。等质量时间是首次交付能耗上界达到同期长预算参考值 1.01 倍以内的安全排程的时间。","",
        "## 安全覆盖和首解","",
        "| 环境温度 | 第四章可靠流／安全运行 | 第三章 20 秒版 | 第三章 60 秒版 | 第四章相对 20 秒版首解节时中位数 |",
        "|---|---:|---:|---:|---:|"]
    for t in TEMPS:
        ss = [r for r in a["safety"] if r["temperature"]==t]
        p = next(r for r in a["pairs_first"] if r["temperature"]==t and r["comparator"]=="Ch3-20")
        coverage = [f'{r["reliable_flows"]}/12 · {r["safe_runs"]}/36' for r in ss]
        reports.append(f'| {t} °C | '+" | ".join(coverage)+f' | {timed(p["median_saving_s"])}（{p["common"]} 对） |')
    cover = {r["temperature"]:r["reliable_flows"] for r in a["safety"] if r["arm"]=="Ch4"}
    saving = [r for r in a["pairs_first"] if r["comparator"]=="Ch3-20" and r["common"]]
    sooner = [str(r["temperature"])+" °C" for r in saving if r["median_saving_s"]>0]
    later = [str(r["temperature"])+" °C" for r in saving if r["median_saving_s"]<0]
    reports += ["",f"低温和高温两端，第四章可靠覆盖分别是 {cover[25]}/12 和 {cover[45]}/12。"]
    if sooner:
        reports.append("按共同成功的配对中位数，第四章在 "+"、".join(sooner)+" 更早交付首解。")
    if later:
        reports.append("同一口径下，第三章 20 秒版在 "+"、".join(later)+" 更早交付首解。")
    reports += ["","首解节时为同温、同流、同复次基线用时减第四章用时。正数表示第四章更快。只在双方成功的运行上计算。","",
        "## 达标时间与能耗质量","",
        "| 环境温度 | 第四章达标 | 第三章 20 秒版达标 | 第三章 60 秒版达标 | 相对 20 秒版等质量加速 | 相对 60 秒版等质量加速 |",
        "|---|---:|---:|---:|---:|---:|"]
    for t in TEMPS:
        rows = [r for r in a["quality"] if r["temperature"]==t and r["tolerance_pct"]==1]
        pairs = [r for r in a["paired_quality"] if r["temperature"]==t and r["tolerance_pct"]==1]
        rates = [f'{r["hits"]}/{r["with_reference"]}（{pct(r["rate"])}）' for r in rows]
        speed = [f'{num(r["median_speedup"])}×（{r["both"]} 对）' if r["both"] else '—（0 对）' for r in pairs]
        reports.append(f'| {t} °C | '+" | ".join(rates+speed)+" |")
    reports += ["", "达标率分母只包括具备可靠参照的运行。缺参照的运行仍计入安全覆盖分母。加速比在双方达标的配对内取中位数，1 倍表示用时相同。","",
        "| 环境温度 | 相对 20 秒版平均能耗变化 | 相对 60 秒版平均能耗损失 | 相对 60 秒版最大损失 |",
        "|---|---:|---:|---:|"]
    for t in TEMPS:
        s,l = [r for r in a["energy"] if r["temperature"]==t]
        reports.append(f'| {t} °C | {signed(s["mean_loss_pct"])}（{s["common_reliable"]} 流） | '
                       f'{signed(l["mean_loss_pct"])}（{l["common_reliable"]} 流） | {signed(l["max_loss_pct"])} |')
    fixed=a["fixed_common_reliable"]["Ch3-60"]
    cross=[r["fixed_mean_loss_pct"] for r in a["energy"] if r["comparator"]=="Ch3-60"]
    reports += [""]
    if fixed:
        reports.append(f"固定 {len(fixed)} 条跨温度双方共同可靠的任务流后，25、35、45 °C 的平均能耗损失依次为"+"、".join(signed(x) for x in cross)+"。")
    else:
        reports.append("三温之间没有第四章与长预算版始终共同可靠的任务流，跨温度能耗损失缺少固定样本。")
    lower=a["fixed_common_25_35"]["Ch3-60"]
    if lower:
        values=[r["fixed_25_35_mean_loss_pct"] for r in a["energy"] if r["comparator"]=="Ch3-60" and r["temperature"] in (25,35)]
        reports.append(f"仅比较 25 与 35 °C，固定双方共同可靠的 {len(lower)} 条流，平均损失分别为 {signed(values[0])} 和 {signed(values[1])}。")
    reports += ["", "能耗比较使用双方可靠流各自最终完整系统能耗的中位数。负值表示第四章更省电。"
        "上表各温度的配对集合可能不同，跨温度比较使用附录的固定共同可靠流。","",
        "## 提前调频与高温局限","",
        "| 环境温度 | 触发／完成／恢复 | 实耗中位数 | 直接节能中位数／有安全直接结果 | 首次达标来自提前调频次数 |",
        "|---|---:|---:|---:|---:|"]
    for r in a["early"]:
        reports.append(f'| {r["temperature"]} °C | {r["triggered"]}／{r["completed"]}／{r["resumed"]} | '
                       f'{timed(r["elapsed_median_s"],3)} | {num(r["direct_saving_median_J"],4)} J／{r["direct_verified"]} 次 | {r["hits_by_stage"].get("early",0)} |')
    hi = next(r for r in a["quality"] if r["temperature"]==45 and r["arm"]=="Ch4" and r["tolerance_pct"]==1)
    h60 = next(r for r in a["safety"] if r["temperature"]==45 and r["arm"]=="Ch3-60")
    reports += ["",f'45 °C 下，第三章长预算版有 {h60["reliable_flows"]} 条流达到可靠标准。'
        f'第四章的 36 次运行中有 {hi["missing_reference"]} 次缺少可靠能耗参照。'
        "有限预算内没有交付安全解只能说明本次求解未成功，无法据此判定任务在物理或理论上不可行。提前调频行为用于解释在位过程。","",
        "[详细附录](APPENDIX_zh.md) · [六组双语图](results/figures) · [结果表](results/tables) · [复现](REPRODUCE.md)",""]
    (HERE/"REPORT_zh.md").write_bytes("\n".join(reports).encode())
    app = ["# 第四章环境温度实验附录","",
        "## 冻结对象和运行核查","",
        f'- 统一算法登记主分支 `{data.read_json(HERE/"config/source_audit.json")["registry_main"]}`。',
        f'- 三温正式入口和准入冻结 `{disk["source"]}`。',
        "- 第三章正式算法 `a38630d8b9e2a025e13992203e64b760b8e33870`，第四章正式算法 `a4281f66568b7d887b3916faa6c165c74d3e9407`。",
        "- 第四章独立验证 `911f4afc63fa12e74db58b4d8faf4cac75bece8f`，第三章温度实验 `b376f175b3eee9021ba70b28ee60bd167b09e767`。",
        "- 上一轮第四章正式数据 `1e65926e2806687e14e565a1aaa133d47566fbb2`，协议 `bb351170850814cf24b4bf992a3d8fdb2a677f09`，归档修复 `9395d9f9ff9b20b8541b08da38d9144ff8d1c8b8`。",
        f'- 同流固定物理核，使用 {len(adm["cores"])} 个物理核。峰值批次原始文件为 {disk["raw_peak_bytes"]/2**20:.1f} MiB。'
        f'档案保留的实际求解批次最低 F 盘余量为 {min((w["minimum_host_free_bytes"] for w in disk["waves"]),default=0)/2**30:.2f} GiB。',
        "- 三温固定排程比较独立绝对温度积分、窗口传播和连续物理认证。末段 HOT 路径使用中性诊断分类阈值生成种子并指定提名，实际调频与后认证仍用 80 °C 模型。",
        "- 第四章、第三章 20 秒版、第三章 60 秒版对应 C、A、R。各温度仅替换环境边界，功耗参考保持 35 °C。",
        "- 预选 N02、N08、N12。代表流图画实际在位阶梯，在线交付前留空，没有安全证书的复次保留原记录。",
        "", "## 质量容差与完整分母","",
        "| 容差 | 温度 | 方法 | 登记 | 有参考 | 达标 | 未达标 | 缺参照 | 达标中位时间（s） |",
        "|---:|---:|---|---:|---:|---:|---:|---:|---:|"]
    for r in a["quality"]:
        app.append(f'| {r["tolerance_pct"]}% | {r["temperature"]} °C | {r["arm"]} | {r["registered"]} | '
                   f'{r["with_reference"]} | {r["hits"]} | {r["misses"]} | {r["missing_reference"]} | {num(r["hit_median_s"])} |')
    app+=["","## 配对达标","",
        "| 容差 | 温度 | 对比 | 双方 | 仅第四章 | 仅基线 | 均未达标 | 缺参照 | 节时中位数（s） | 加速比中位数 |",
        "|---:|---:|---|---:|---:|---:|---:|---:|---:|---:|"]
    for r in a["paired_quality"]:
        app.append(f'| {r["tolerance_pct"]}% | {r["temperature"]} °C | {r["comparator"]} | {r["both"]} | '
                   f'{r["ch4_only"]} | {r["base_only"]} | {r["neither"]} | {r["missing_reference"]} | '
                   f'{num(r["median_saving_s"])} | {num(r["median_speedup"])} |')
    app+=["", "## 安全证书及失败","",
        "| 温度 | 方法 | 最高峰温上界（°C） | 最小期限余量（ms） | 运行结果 |",
        "|---:|---|---:|---:|---|"]
    for r in a["safety"]:
        app.append(f'| {r["temperature"]} °C | {r["arm"]} | {num(r["max_peak_upper_C"],4)} | '
                   f'{num(r["min_slack_ms"],4)} | {r["outcomes"]} |')
    app+=["", "## 共同可靠流能耗","",
        "| 温度 | 对比 | 共同可靠 | 胜／平／负 | 温度内均值 | 最大损失 | 跨温度固定样本均值 |",
        "|---:|---|---:|---:|---:|---:|---:|"]
    for r in a["energy"]:
        app.append(f'| {r["temperature"]} °C | {r["comparator"]} | {r["common_reliable"]} | '
                   f'{r["win"]}／{r["tie"]}／{r["loss"]} | {signed(r["mean_loss_pct"])} | '
                   f'{signed(r["max_loss_pct"])} | {signed(r["fixed_mean_loss_pct"])} |')
    for arm,values in a["fixed_common_reliable"].items():
        app.append(f'\n对比 {arm} 的固定共同可靠流合计 {len(values)} 条。'+"、".join(values))
    for arm,values in a["fixed_common_25_35"].items():
        app.append(f"\n仅比较 25 与 35 °C 时，对比 {arm} 的固定共同可靠流为 {len(values)} 条。"+"、".join(values))
    app+=["","[输入哈希及中性准入](config/admission.json) · [版本证据](config/source_audit.json) · "
        "[三温固定排程](config/ambient_physics.json) · [HOT 预检](config/hot_preflight.json) · "
        "[归档恢复预检](config/archive_preflight.json) · [逐次和汇总统计](results/tables) · [存储账本](results/storage_ledger.json)",""]
    (HERE/"APPENDIX_zh.md").write_bytes("\n".join(app).encode())


if __name__=="__main__":
    build()
