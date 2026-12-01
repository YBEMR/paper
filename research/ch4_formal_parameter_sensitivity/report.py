"""Produce the Chinese report and numerical appendix from verified formal data."""
from analyze import BUDGETS, CAP_ARMS, HERE, OUT, data
from parameters import CLOCKS


def f(v,places=2,signed=False):
    return "—" if v is None else format(v,f"{'+' if signed else ''}.{places}f")


def table(head,body):
    rows=[head,["---"]*len(head),*body]
    return "\n".join("| "+" | ".join(str(x) for x in row)+" |" for row in rows)


def save(name,sections):
    (HERE/name).write_text("\n\n".join(sections)+"\n",encoding="utf-8",newline="\n")


def main():
    a=data.read_json(OUT/"analysis.json")
    release=data.read_json(OUT/"archive_verification.json")
    storage=data.read_json(OUT/"storage_ledger.json")
    admission=data.read_json(HERE/"config/admission.json")
    sources=data.read_json(HERE/"config/source_audit.json")
    by_arm={r["arm"]:r for r in a["arms"]}
    by_work={(r["left"],r["right"]):r for r in a["work"]}
    by_energy={(r["left"],r["right"]):r for r in a["energy"]}
    by_quality={(r["arm"],r["tolerance_pct"]):r for r in a["quality"]}
    by_pair={(r["left"],r["right"],r["tolerance_pct"]):r for r in a["paired_quality"]}
    by_early={r["arm"]:r for r in a["early"]}
    fixed={(r["cohort"],r["arm"]):r for r in a["fixed_cohorts"]}
    cap_rows=[]
    for t in BUDGETS:
        x,y=by_arm[f"A{t}"],by_arm[f"C{t}"]
        w=by_work[f"C{t}",f"A{t}"]
        q=by_pair[f"C{t}",f"A{t}",1]
        cap_rows.append([t,f"{x['reliable']}/12",f"{y['reliable']}/12",f"{x['safe']}/36",f"{y['safe']}/36",
            w["jointly_safe"],f(w["first_s_saving_median"],3,True),q["both"],
            f(q["median_saving_s"],3,True),f(q["median_speedup"])])
    reference=by_arm["R60"]
    b10=by_work["C10","A10"]
    q10=by_pair["C10","A10",1]
    ref20=by_energy["C20","R60"]
    intro=(f"第四章算法在10秒预算下覆盖 {by_arm['C10']['reliable']}/12 条任务流，第三章覆盖 "
           f"{by_arm['A10']['reliable']}/12 条。两者都能交付安全排程的 {b10['jointly_safe']} 次配对中，"
           f"第三章时间减第四章时间的中位数为 {f(b10['first_s_saving_median'],3,True)} 秒。"
           f"1%能耗目标下共同达标 {q10['both']} 次，配对加速比中位数为 {f(q10['median_speedup'])} 倍。"
           f"20秒正式版与60秒参照有 {ref20['common']} 条共同可靠流，平均能耗变化 "
           f"{f(ref20['mean_change_pct'],3,True)}%，最大变化 {f(ref20['max_change_pct'],3,True)}%。")
    energy_rows=[]
    for t in BUDGETS:
        aa,cc=f"A{t}",f"C{t}"
        eq,ar,cr=(by_energy[k] for k in ((cc,aa),(aa,"R60"),(cc,"R60")))
        energy_rows.append([t,eq["common"],f(eq["mean_change_pct"],3,True),
            f"{eq['win']}/{eq['tie']}/{eq['loss']}",
            ar["common"],f(ar["mean_change_pct"],3,True),cr["common"],
            f(cr["mean_change_pct"],3,True),f(cr["max_change_pct"],3,True)])
    trend=[]
    for m,n in (("A","第三章"),("C","第四章")):
        same=[fixed["all_budgets",f"{m}{t}"] for t in BUDGETS]
        trend.append(f"{n}10、20、30秒各档相对参照的平均变化为"+
            "、".join(f(r["mean_change_pct"],3,True)+"%" for r in same))
    fixed_text=(f"跨预算比较固定使用 {fixed['all_budgets','A10']['n']} 条三章、四章各档和60秒参照都可靠的流。"
                +"。".join(trend)+"。逐次最终安全能耗先在流内取中位数，再对流等权计算差值。")
    short=by_arm["C10"]
    standard=by_arm["C20"]
    long=by_arm["C30"]
    time_trend=(f"第四章的可靠覆盖随预算增至 {short['reliable']}/12、{standard['reliable']}/12、{long['reliable']}/12。"
                f"1%目标的达标次数为 {by_quality['C10',1]['hit']}、{by_quality['C20',1]['hit']}、"
                f"{by_quality['C30',1]['hit']}（各36次）。从20秒增至30秒，多稳定解决一条任务流，"
                "1%目标的达标次数持平。20秒档的第四章首解更早，可靠覆盖比同档第三章少一条流。")
    early_rows=[]
    for arm in CAP_ARMS:
        r=by_early[arm]
        q=by_quality[arm,1]
        early_rows.append([r["limit_s"],r["early_started"],r["early_completed"],r["early_timeout"],r["early_resumed"],
            r["early_clipped"],f(r["early_available_s_median"],3),f(r["early_elapsed_s_median"],3),
            f(r["early_direct_saving_J_median"],4),f"{q['hit']}/{q['with_reference']}",
            f(fixed["early_cap",arm]["mean_change_pct"],3,True)])
    one,three,five=(by_early[arm] for arm in CAP_ARMS)
    default_quality=by_pair["C20E1","C20",1]
    cap_readout=(f"1秒上限的 {one['early_started']} 次触发中有 {one['early_timeout']} 次超时。"
        f"与3秒上限共同达标的 {default_quality['both']} 次配对中，3秒上限快 "
        f"{f(-default_quality['median_saving_s'],2)} 秒（中位数）。"
        f"3秒与5秒上限的实际耗时中位数分别为 {f(three['early_elapsed_s_median'],3)} 和 "
        f"{f(five['early_elapsed_s_median'],3)} 秒。两组最终能耗在共同可靠的 "
        f"{by_energy['C20E5','C20']['common']} 条流上逐流持平。")
    short_loss=by_energy["C20E1","C20"]
    long_timing=by_pair["C20E5","C20",1]
    cap_text=(f"在共同可靠流上，1秒上限相对3秒上限的最大能耗退化为 "
        f"{f(short_loss['max_change_pct'],3)}%。5秒上限与3秒上限共同达标 "
        f"{long_timing['both']} 次，5秒上限快 {f(long_timing['median_saving_s'],3)} 秒（中位数）。")
    work_rows=[]
    for arm in ("C10","C20","C30",*CAP_ARMS[::2]):
        r=by_early[arm]
        w=by_arm[arm]
        work_rows.append([arm,f(w["quota_checks_median"],0),f(w["full_window_expansions_median"],0),
            f(w["construct_score_median"],3),f(w["certify_write_median"],3),f(r["post_resume_checks_median"],0),
            f(r["post_resume_certificates_median"],0),r["early_final_incumbent"],
            f"{r['tail_completed']}/{r['tail_started']}"])
    missing=by_quality["C20",1]["missing_reference"]
    save("REPORT_zh.md",[
        "# 求解预算与提前调频上限对效率的影响",
        intro,
        "## 求解预算从10秒增至30秒",
        table(["预算（秒）","第三章可靠流","第四章可靠流","第三章安全运行","第四章安全运行",
               "共同安全次数","首解节时（秒）","1%共同达标次数","达标节时（秒）","加速比（倍）"],cap_rows),
        f"60秒参照安全运行 {reference['safe']}/36 次，可靠覆盖 {reference['reliable']}/12 条流。"
        f"每组有 {missing} 次登记缺少可靠能耗参照。首解和达标节时统计均取各次配对差的中位数。"
        "正节时表示第四章更早，加速比取第三章达标时间除以第四章达标时间再取中位数。",
        table(["预算（秒）","两章共同流","第四章相对第三章均值（%）","第四章胜/平/负",
               "第三章与参照共同流","第三章相对参照均值（%）","第四章与参照共同流",
               "第四章相对参照均值（%）","第四章相对参照最大变化（%）"],energy_rows),
        fixed_text,
        time_trend,
        "## 20秒内提前调频用多久",
        table(["上限（秒）","触发","完成","超时","恢复","截断","可用时间中位数（秒）","实际耗时中位数（秒）",
               "直接节能中位数（J）","1%达标","固定共同流相对参照（%）"],early_rows),
        cap_readout,
        cap_text,
        "实际可用时间从调频开始算到所选截止时刻。搜索分界可以截短可用时间，调频完成后立即交还搜索。"
        "直接节能按调频前安全证书减去提前阶段安全输出的能耗计算。未交付安全输出的记录保留为空。"
        "实际耗时包含子进程启动及收尾，可能略高于子进程执行上限。",
        "## 搜索机会与适用范围",
        table(["配置","配额检查中位数","完成窗口扩展中位数","构造与评分（秒）","认证与写入（秒）",
               "恢复后检查中位数","恢复后交付认证中位数","提前结果成为最终解","末段完成/启动"],work_rows),
        "调频占用搜索预算。恢复后的配额检查、候选访问及认证次数记录在附表，可与末段映射使用及最终解来源一起核对。"
        "结论适用于标准工况、冻结算法与固定的阶段预算分配。有限预算下未获得安全解只说明本次未交付。",
        f"本轮共登记 {release['registered']} 个实验单元，签发 {release['started']} 个，资源阻塞 {release['blocked']} 个。"
        "逐次数据、计算口径及技术证据见数值附录。",
    ])
    clocks=[]
    for arm,c in CLOCKS.items():
        clocks.append([arm,c.chapter,c.total,c.split,c.trigger if c.trigger is not None else "—",
                       c.early if c.early is not None else "—",c.tail])
    rates=[]
    for arm in CLOCKS:
        for tol in (0,1,2,3,5):
            r=by_quality[arm,tol]
            rates.append([arm,tol,r["registered"],r["with_reference"],r["hit"],r["miss"],
                          r["missing_reference"],f(r["hit_median_s"],3)])
    pairs=[[r["left"],r["right"],r["tolerance_pct"],r["both"],r["left_only"],r["right_only"],r["neither"],
            r["missing_reference"],f(r["median_saving_s"],3,True),f(r["median_speedup"],3)]
           for r in a["paired_quality"] if r["tolerance_pct"] in (0,1)]
    clip=admission["diagnostics"]["clipped"]["pause"][0]
    timeout=admission["diagnostics"]["timeout"]["pause"]
    save("APPENDIX_zh.md",[
        "# 实验七数值附录",
        "## 配置和版本",
        table(["标识","章","硬预算（秒）","搜索分界（秒）","触发截止（秒）","提前上限（秒）","末段预留（秒）"],clocks),
        f"算法登记主分支 `{sources['remote_main']}`。第三章正式算法 `{sources['chapter3']['algorithm_commit']}`，"
        f"第四章正式算法 `{sources['chapter4']['refs']['mechanism']}`，本轮运行冻结 `{storage['source']}`。"
        "输入采用既有12条标准流，环境35°C，温度上限80°C，期限300 ms，完整系统能耗计至请求流结束后301 ms。",
        "搜索分界沿用冻结语义。搜索分界前拿到安全解的运行在分界收住搜索，为末段留出时间。"
        "此时仍无安全解的运行允许搜索至总预算，已认证的安全结果在实际交付后方可计入。"
        "提前调频截止为开始时刻加上限与搜索分界两者的较早者。一次触发使用一个映射名额，失败和超时也占名额。",
        f"中性预检覆盖九个真实入口。20秒通用适配与原正式入口的首个安全证书、配额入口及搜索恢复分界一致。"
        f"长提前上限诊断在 {clip['start_s']:.3f} 秒开始，截止于 {clip['until']:.3f} 秒。"
        f"独立短超时诊断在 {timeout[1]['t']:.3f} 秒恢复同一个搜索进程。"
        "预检同时核对迟于触发截止的情况、硬截止后的子进程回收及九种配置的归档恢复。",
        "## 达标分母和时间",
        "每流每法至少2/3次安全成功，才纳入共同可靠流的合法能耗比较。"
        "统一参照为该流同期R60成功证书能耗上界中位数。R60不足2/3次时该流全部重复标记缺参照。"
        "达标率以有可靠参照的登记运行为分母，另列缺参照和登记总数。实际配对加速只在双方均有达标时刻时计算。",
        table(["配置","容差（%）","登记","有效参照","达标","未达标","缺参照","达标时间中位数（秒）"],rates),
        "## 关键容差下的配对结果",
        table(["比较配置","对照","容差（%）","共同达标","仅比较配置","仅对照","均未达标",
               "缺参照","中位节时（秒）","加速比（倍）"],pairs),
        "## 可复核数据",
        table(["数据表","内容"],[
            ["cells / unstarted","逐次结局、时间配置、安全证书指标及未签发原因"],
            ["certificates / steps / snapshots","认证交付索引、严格区间改善及预算内时间截面"],
            ["stage_ledger / paired_work / work_summary","互斥阶段计时及构造、认证、恢复后的配对工作量"],
            ["flow_summary / energy_pairs / fixed_cohorts","能耗代表值、共同可靠流及固定跨预算子集"],
            ["quality_rates / targets / target_pairs / target_summary","0%、1%、2%、3%、5%达标判断及配对统计"],
            ["early_behavior / early_summary","实际调频可用时间、消耗、结果来源、恢复与映射名额"],
        ]),
        "逐次回执位于 `results/audit/`，压缩排程和证书位于 `results/evidence/`。"
        "典型流保留真实轨迹。其余保留排程可由同一物理认证器恢复。"
        f"三卷实测监控与逐批清理见存储账本。峰值原始批次占用 {storage['raw_peak_bytes']/2**20:.1f} MiB，"
        f"已按索引复核 {release['verified_steps']} 条在位改善与 {release['verified_early']} 条提前认证。",
    ])


if __name__=="__main__":
    main()
