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
    reports = ["# 第四章不同请求期限下的求解效率对比","",
        "在 200、300 和 400 ms 下比较第四章、第三章 20 秒版和第三章 60 秒版。"
        "三种方法均从空排程开始，同一期限和任务流内使用相同请求。环境温度固定 35 °C，完整能耗统一计至任务流结束后 401 ms。可靠任务流指三次中至少两次取得按时交付的安全排程。"
        "安全认证同时检查连续温度上界和期限。","",
        f"登记 324 次运行，实际启动 {disk['started']} 次，未启动 {disk['unstarted']} 次。"
        "研究使用两种时间指标。首解是第一个安全排程交付的时间。等质量时间是首次交付能耗上界达到同期长预算参考值 1.01 倍以内的安全排程的时间。","",
        "## 安全覆盖和首解","",
        "| 请求期限 | 第四章可靠流／安全运行 | 第三章 20 秒版 | 第三章 60 秒版 | 第四章相对 20 秒版首解节时中位数 |",
        "|---|---:|---:|---:|---:|"]
    for t in LEVELS:
        ss = [r for r in a["safety"] if r["deadline_ms"]==t]
        p = next(r for r in a["pairs_first"] if r["deadline_ms"]==t and r["comparator"]=="Ch3-20")
        coverage = [f'{r["reliable_flows"]}/12 · {r["safe_runs"]}/36' for r in ss]
        reports.append(f'| {t} ms | '+" | ".join(coverage)+f' | {timed(p["median_saving_s"])}（{p["common"]} 对） |')
    cover = {r["deadline_ms"]:r["reliable_flows"] for r in a["safety"] if r["arm"]=="Ch4"}
    saving = [r for r in a["pairs_first"] if r["comparator"]=="Ch3-20" and r["common"]]
    sooner = [str(r["deadline_ms"])+" ms" for r in saving if r["median_saving_s"]>0]
    later = [str(r["deadline_ms"])+" ms" for r in saving if r["median_saving_s"]<0]
    reports += ["",f"第四章在 200、300 和 400 ms 的可靠覆盖依次为 {cover[200]}/12、{cover[300]}/12、{cover[400]}/12。"]
    if sooner:
        reports.append("按共同成功的配对中位数，第四章在 "+"、".join(sooner)+" 更早交付首解。")
    if later:
        reports.append("同一口径下，第三章 20 秒版在 "+"、".join(later)+" 更早交付首解。")
    reports += ["","首解节时为同期限、同流、同复次基线用时减第四章用时。正数表示第四章更快。只在双方成功的运行上计算。","",
        "## 达标时间与能耗质量","",
        "| 请求期限 | 第四章达标 | 第三章 20 秒版达标 | 第三章 60 秒版达标 | 相对 20 秒版等质量加速 | 相对 60 秒版等质量加速 |",
        "|---|---:|---:|---:|---:|---:|"]
    for t in LEVELS:
        rows = [r for r in a["quality"] if r["deadline_ms"]==t and r["tolerance_pct"]==1]
        pairs = [r for r in a["paired_quality"] if r["deadline_ms"]==t and r["tolerance_pct"]==1]
        rates = [f'{r["hits"]}/{r["with_reference"]}（{pct(r["rate"])}）' if r['with_reference'] else '—' for r in rows]
        speed = [f'{num(r["median_speedup"])}×（{r["both"]} 对）' if r["both"] else '—（0 对）' for r in pairs]
        reports.append(f'| {t} ms | '+" | ".join(rates+speed)+" |")
    reports += ["", "达标率分母只包括具备可靠参照的运行。缺参照的运行仍计入安全覆盖分母。加速比在双方达标的配对内取中位数，1 倍表示用时相同。","",
        "| 请求期限 | 相对 20 秒版平均能耗变化 | 相对 60 秒版平均能耗损失 | 相对 60 秒版最大损失 |",
        "|---|---:|---:|---:|"]
    for t in LEVELS:
        s,l = [r for r in a["energy"] if r["deadline_ms"]==t]
        reports.append(f'| {t} ms | {signed(s["mean_loss_pct"])}（{s["common_reliable"]} 流） | '
                       f'{signed(l["mean_loss_pct"])}（{l["common_reliable"]} 流） | {signed(l["max_loss_pct"])} |')
    fixed=a["fixed_common_reliable"]["Ch3-60"]
    cross=[r["fixed_mean_loss_pct"] for r in a["energy"] if r["comparator"]=="Ch3-60"]
    reports += [""]
    if fixed:
        reports.append(f"固定 {len(fixed)} 条跨期限双方共同可靠的任务流后，200、300 和 400 ms 的平均能耗损失依次为 "+"、".join(signed(x) for x in cross)+"。")
    else:
        reports.append("三档之间没有第四章与长预算版始终共同可靠的任务流，跨期限能耗损失缺少固定样本。")
    lower=a["fixed_common_200_300"]["Ch3-60"]
    if lower:
        values=[r["fixed_200_300_mean_loss_pct"] for r in a["energy"] if r["comparator"]=="Ch3-60" and r["deadline_ms"] in (200,300)]
        reports.append(f"仅比较 200 ms 与 300 ms，固定双方共同可靠的 {len(lower)} 条流，平均损失分别为 {signed(values[0])} 和 {signed(values[1])}。")
    reports += ["", "能耗比较使用双方可靠流各自最终完整系统能耗的中位数。负值表示第四章更省电。"
        "上表各期限的配对集合可能不同，跨期限比较使用附录的固定共同可靠流。","",
        "## 提前调频与实时性","",
        "| 请求期限 | 触发／完成／恢复 | 实耗中位数 | 直接节能中位数／有安全直接结果 | 首次达标来自提前调频次数 |",
        "|---|---:|---:|---:|---:|"]
    for r in a["early"]:
        reports.append(f'| {r["deadline_ms"]} ms | {r["triggered"]}／{r["completed"]}／{r["resumed"]} | '
                       f'{timed(r["elapsed_median_s"],3)} | {num(r["direct_saving_median_J"],4)} J／{r["direct_verified"]} 次 | {r["hits_by_stage"].get("early",0)} |')
    stage_lookup={(r["deadline_ms"],r["arm"]):r for r in a["stages"]}
    construction = [f'{t} ms 下 {timed(stage_lookup[t,"Ch4"]["construct_score_median_s"])} 对 '
                    f'{timed(stage_lookup[t,"Ch3-20"]["construct_score_median_s"])}' for t in LEVELS]
    reports += ["","按阶段计时，第四章与第三章 20 秒版的构造和打分耗时中位数分别为 "
                +"、".join(construction)+"。这些时间反映整段搜索中的实际开销。"]
    main_quality=[r for r in a["quality"] if r["arm"]=="Ch4" and r["tolerance_pct"]==1]
    missing="、".join(f'{r["deadline_ms"]} ms 为 {r["missing_reference"]}/36' for r in main_quality)
    reports += ["","第四章每档缺少可靠能耗参照的运行数，"+missing+"。"
        "有限预算内没有交付安全解的任务流仍计入安全覆盖，理论可行性需单独判断。","",
        "[详细附录](APPENDIX_zh.md) · [六组双语图](results/figures) · [结果表](results/tables) · [复现](REPRODUCE.md)",""]
    behavior=[r for r in data.read("deadline_pair_summary") if r["from_ms"]=="200" and r["to_ms"]=="400"]
    shared=bool(behavior and int(behavior[0]["shared_matched"]))
    prefix="shared" if shared else "fixed"
    cohort="三种方法在三个期限都可靠的同一批任务流" if shared else "每种方法在三个期限都可靠的固定任务流"
    reports[-2:-2]=["## 放宽期限后的实际排程","",
        "下表比较 200 ms 至 400 ms 的变化，使用"+cohort+"。"
        "频率取实际认证排程在完整时域内的驻留均值。","",
        "| 方法 | 固定流数 | 能耗变化 | 平均响应变化（ms） | GPU 频率变化（GHz） | NPU 频率变化（GHz） |",
        "|---|---:|---:|---:|---:|---:|"]
    for r in behavior:
        n=int(r[prefix+"_matched"])
        def value(name,digits=2):
            v=r[prefix+"_"+name]
            return f"{float(v):+.{digits}f}" if v else "—"
        values=[str(n),value("energy_change_pct")+"%" if n else "—",value("delta_mean_response_ms"),
                value("delta_gpu_mean_GHz",3),value("delta_npu_mean_GHz",3)]
        reports.insert(len(reports)-2,f"| {r['arm']} | "+" | ".join(values)+" |")
    reports[-2:-2]=["","响应、余量、最低频档驻留比例及四节点温度上界详见附录。",""]
    (HERE/"REPORT_zh.md").write_bytes("\n".join(reports).encode())
    app = ["# 第四章请求期限实验附录","",
        "## 冻结对象和运行核查","",
        f'- 统一算法登记主分支 `{data.read_json(HERE/"config/source_audit.json")["registry_main"]}`。',
        f'- 三档期限正式入口和准入冻结 `{disk["source"]}`。',
        "- 第三章正式算法 `a38630d8b9e2a025e13992203e64b760b8e33870`，第四章正式算法 `a4281f66568b7d887b3916faa6c165c74d3e9407`。",
        "- 第三章期限实验 `92c2e22bb33481d6c36cdc6fe40a0b5ae51826ea`，输入冻结 `a683b105f4e4b62d1a281b06633039a74fbd25ee`，运行器及准入 `c6e3a232af47a28d51c1771c01084268c578df83`。",
        "- 第四章统一效率 `1e65926e2806687e14e565a1aaa133d47566fbb2`，第四章任务比例 `4c4ce0e25b19dab376847cb49b6bb8b796ed378d`。",
        f'- 同流固定物理核，使用 {len(adm["cores"])} 个物理核。峰值批次原始文件为 {disk["raw_peak_bytes"]/2**20:.1f} MiB。'
        f'档案保留的实际求解批次最低 F 盘余量为 {min((w["minimum_host_free_bytes"] for w in disk["waves"]),default=0)/2**30:.2f} GiB。',
        "- 三个期限逐请求固定原释放、顺序和类型。搜索、调频和连续认证共用对应期限和 401 ms 统计尾段。300 ms／301 ms 中性回归保留于预检。三档中性算例实跑提前调频及 SAFE 末段，HOT 使用诊断分类阈值创建种子并指定提名，实际调频与后认证使用冻结的 80 °C 模型。",
        "- 第四章、第三章 20 秒版、第三章 60 秒版对应 C、A、R。各期限只改变真实相对期限，统一核算时域为流长加 401 ms。窗口容量估计使用 1.2、1.3 和 1.4 s，内部 13 tick 预留沿用冻结值。",
        "- 预选 N02、N08、N12。代表流图画实际在位阶梯，在线交付前留空，没有安全证书的复次保留原记录。",
        "", "## 质量容差与完整分母","",
        "| 容差 | 期限 | 方法 | 登记 | 有参考 | 达标 | 未达标 | 缺参照 | 达标中位时间（s） |",
        "|---:|---:|---|---:|---:|---:|---:|---:|---:|"]
    for r in a["quality"]:
        app.append(f'| {r["tolerance_pct"]}% | {r["deadline_ms"]} ms | {r["arm"]} | {r["registered"]} | '
                   f'{r["with_reference"]} | {r["hits"]} | {r["misses"]} | {r["missing_reference"]} | {num(r["hit_median_s"])} |')
    app+=["","## 配对达标","",
        "| 容差 | 期限 | 对比 | 双方 | 仅第四章 | 仅基线 | 均未达标 | 缺参照 | 节时中位数（s） | 加速比中位数 |",
        "|---:|---:|---|---:|---:|---:|---:|---:|---:|---:|"]
    for r in a["paired_quality"]:
        app.append(f'| {r["tolerance_pct"]}% | {r["deadline_ms"]} ms | {r["comparator"]} | {r["both"]} | '
                   f'{r["ch4_only"]} | {r["base_only"]} | {r["neither"]} | {r["missing_reference"]} | '
                   f'{num(r["median_saving_s"])} | {num(r["median_speedup"])} |')
    app+=["", "## 安全证书及失败","",
        "| 期限 | 方法 | 最高峰温上界（°C） | 最小期限余量（ms） | 运行结果 |",
        "|---:|---|---:|---:|---|"]
    for r in a["safety"]:
        app.append(f'| {r["deadline_ms"]} ms | {r["arm"]} | {num(r["max_peak_upper_C"],4)} | '
                   f'{num(r["min_slack_ms"],4)} | {r["failure_detail"]} |')
    app+=["", "## 共同可靠流能耗","",
        "| 期限 | 对比 | 共同可靠 | 胜／平／负 | 同期限均值 | 最大损失 | 跨期限固定样本均值 |",
        "|---:|---|---:|---:|---:|---:|---:|"]
    for r in a["energy"]:
        app.append(f'| {r["deadline_ms"]} ms | {r["comparator"]} | {r["common_reliable"]} | '
                   f'{r["win"]}／{r["tie"]}／{r["loss"]} | {signed(r["mean_loss_pct"])} | '
                   f'{signed(r["max_loss_pct"])} | {signed(r["fixed_mean_loss_pct"])} |')
    for arm,values in a["fixed_common_reliable"].items():
        app.append(f'\n对比 {arm} 的固定共同可靠流合计 {len(values)} 条。'+"、".join(values))
    for arm,values in a["fixed_common_200_300"].items():
        app.append(f"\n仅比较 200 ms 与 300 ms 时，对比 {arm} 的固定共同可靠流为 {len(values)} 条。"+"、".join(values))
    app+=["","## 求解阶段与配额工作量","",
        "| 期限 | 方法 | 初始化（s） | 构造和打分（s） | 认证与写入（s） | 提前调频（s） | 末段调频（s） | 配额组合检查次数 |",
        "|---:|---|---:|---:|---:|---:|---:|---:|"]
    for r in a["stages"]:
        values=[num(r[n+"_median_s"],3) for n in ("init","construct_score","certify_write","early_refine","tail_refine")]
        app.append(f'| {r["deadline_ms"]} ms | {r["arm"]} | '+" | ".join(values)+f' | {num(r["quota_checks_median"],1)} |')
    app+=["","以上为已启动运行的中位数，认证计入认证阶段。逐次数据还保留其他开销、配额组数、名额与热传播次数。"
        "单请求能耗由安全排程完整系统能耗除以该流的冻结请求数。"
        "低成本配额与提前调频的观测用于描述实际求解过程。","",
        "[输入哈希及中性准入](config/admission.json) · [版本证据](config/source_audit.json) · "
        "[逐请求和构造器核查](config/input_audit.json) · [HOT 预检](config/hot_preflight.json) · "
        "[归档恢复预检](config/archive_preflight.json) · [逐次和汇总统计](results/tables) · [存储账本](results/storage_ledger.json)",""]
    app+=["## 代表排程实时性与频率","",
        "[按流代表排程](results/tables/schedule_behavior.csv) · [同方法跨期限逐流变化](results/tables/deadline_pairs.csv) · "
        "[跨期限配对汇总](results/tables/deadline_pair_summary.csv)","",
        "代表排程取最终能耗距成功复次中位数最近的实际安全证书，平局按复次和哈希。"
        "初始排队从原始释放计至第一个阶段启动，总等待包括阶段间等待和释放刻度向上取整。"
        "双 CPU 共用频率域，GPU 与 NPU 各有独立频率域。跨期配对汇总同时记录每法固定流和三法共同固定流。切换段计入切换前频档，驻留分母为含 401 ms 尾段的完整时域。","",
        "固定排程预检核对三期限相同完成时刻、完整能耗、五项分量闭合，以及真实期限外一 tick 的拒绝。",""]
    (HERE/"APPENDIX_zh.md").write_bytes("\n".join(app).encode())


if __name__=="__main__":
    build()
