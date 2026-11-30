"""Generate the Chinese report and numerical appendix for this batch."""
from collections import Counter
from statistics import mean, median

from analyze import OUT, HERE, ARMS
from formal_data import read, read_json

LABELS=dict(Ch4="第四章算法",GA="遗传算法",C2="普通快速搜索",ZQ="Zhou 窗口级适配",LQ="Li 窗口级适配",
            **{"Ch3-20":"第三章 20 秒版","Ch3-60":"第三章 60 秒版","Zhou-P1":"Zhou 逐任务适配","Li-P1":"Li 逐任务适配"})


def f(x,suffix="",digits=2):
    return "—" if x in (None,"") else f"{float(x):.{digits}f}"+suffix


def table(lines,fields,body):
    lines.extend(["","| "+" | ".join(fields)+" |","| "+" | ".join("---" for _ in fields)+" |"])
    lines.extend("| "+" | ".join(map(str,row))+" |" for row in body)
    lines.append("")


def main():
    check=read_json(OUT/"verification.json")
    assert check["passed"]
    ledger=read_json(OUT/"storage_ledger.json")
    methods={r["arm"]:r for r in read("methods")}
    energy={r["other"]:r for r in read("energy_comparisons")}
    hits={r["other"]:r for r in read("target_summary") if r["tol"]=="1"}
    lhs,rhs,long=(methods[a] for a in ("Ch4","Ch3-20","Ch3-60"))
    vs=hits["Ch3-20"]
    compared=energy["Ch3-60"]
    f4=[r for r in read("energy_pairs") if r["other"]=="Ch3-60" and r["gap_pct"]]
    worst=max(f4,key=lambda r:float(r["gap_pct"]),default=None)
    text=["# 第四章算法在 20 秒内的安全交付与能耗质量","",
          f'在同样的 20 秒预算内，第四章算法可靠完成 {lhs["reliable"]}/12 条任务流，'
          f'第三章算法可靠完成 {rhs["reliable"]}/12 条。'
          f'成功运行的首个安全解交付中位时间分别为 {f(lhs["first_median_s"])} 和 {f(rhs["first_median_s"])} 秒。'
          '每条流的三次独立运行中至少两次成功才算可靠。',"",
          f'以同批次第三章 60 秒版的最终安全证书能耗上界中位数为参照，第四章有 {lhs["hit_1"]}/36 次达到其 1% 容差范围，'
          f'第三章 20 秒版有 {rhs["hit_1"]}/36 次。在 {vs["both"]} 对共同达标观测上，'
          f'第四章的配对节时中位数为 {f(vs["median_saved_s"]," 秒")}，加速比中位数为 {f(vs["median_speedup"]," 倍")}。',"",
          f'和 60 秒版相比，第四章在 {compared["common"]} 条共同可靠流上的平均能耗变化为 '
          f'{f(compared["mean_gap_pct"],"%")}。'
          +(f'变化率最高的共同流为 {f(worst["gap_pct"],"%")}。' if worst else "")+"",""]
    for a in ("C2","GA"):
        r=energy[a]
        text.extend([f'相对{LABELS[a]}，第四章与其共同可靠的流有 {r["common"]} 条，平均能耗变化 {f(r["mean_gap_pct"],"%")}。',""])
    text.extend(["普通快速搜索和遗传算法在各自成功运行中的首解更快。第四章在本批覆盖了更多任务流，并在共同可靠的流上取得较低能耗。",""])
    text.extend([f'本轮注册 324 个实验单元，有 {check["observations"]} 个取得回执，{check["blocked"]} 个未启动。'
        f'参考能耗可从 {check["reference_flows"]} 条流的同期长预算证书得到。'
        '能耗变化为负表示第四章更省电。无共同可靠流时保留样本数，能耗差值留空。',"",
        "![可靠任务流覆盖](results/figures/zh/01_coverage.png)","",
        "配对节时只用双方均达标的同一任务流和同一次重复。覆盖率和达标率使用各法登记的 36 次作为分母。"
        "参照需要该流至少一次有按时完整安全证书，实际证书次数见附录。长预算第三章在第 20 秒的截面单独列出。",""])
    table(text,["方法","安全交付","可靠流","首个安全解中位 s","1% 达标"],
          [(LABELS[a],r["safe"]+"/36",r["reliable"]+"/12",f(r["first_median_s"]),r["hit_1"]+"/36") for a,r in methods.items()])
    text.extend(["[数值附录](APPENDIX_zh.md) · [双语核心图](results/figures) · [物理证据](results/evidence) · [存储账本](results/storage_ledger.json) · [复现说明](REPRODUCE.md)"])
    (HERE/"REPORT_zh.md").write_bytes(("\n".join(text)+"\n").encode())
    appendix=["# 第四章统一效率实验数值附录","","## 同流最终能耗"]
    table(appendix,["参照","共同可靠流","平均变化 %","最不利变化 %","胜","平","负"],
          [(LABELS[a],r["common"],f(r["mean_gap_pct"]),f(r["worst_gap_pct"]),r.get("win","") or "0",
            r.get("tie","") or "0",r.get("loss","") or "0") for a,r in energy.items()])
    appendix.append("## 共同达标时间")
    table(appendix,["参照","容差 %","双方","仅第四章","仅参照","均未达标","缺参照","节时中位 s","加速比中位"],
          [(LABELS[r["other"]],r["tol"],r["both"],r["Ch4_only"],r["other_only"],r["neither"],r["no_reference"],
            f(r["median_saved_s"]),f(r["median_speedup"])) for r in read("target_summary")])
    appendix.append("## 逐流安全与能耗")
    table(appendix,["流","方法","安全次数","可靠","中位 J","最高峰温上界 °C","最小期限余量 ms"],
          [(r["case"],r["arm"],r["safe"],r["reliable"],f(r["J"]),f(r["worst_peak_C"]),f(r["min_slack_ms"],digits=3))
           for r in read("flow_results")])
    counts=Counter((r["arm"],r["outcome"]) for r in read("cells") if r["safe"]=="0")
    appendix.append("## 失败原因")
    table(appendix,["方法","原因","次数"],[(a,b,n) for (a,b),n in sorted(counts.items())])
    appendix.append("## 资源及核验")
    table(appendix,["项目","值"],[
        ("冻结执行提交",ledger["source"]),("正式核秒",f(sum(r["cpu_s"] for r in ledger["waves"]))),
        ("并行求解经过秒",f(sum(r["wall_s"] for r in ledger["waves"]))),
        ("逐批核验证书",check["certificates"]),("在位改善",check["safe_improvements"]),
        ("时间截面",check["time_snapshots"]),("最大单批原始占用 MiB",f(ledger["raw_peak_bytes"]/2**20)),
        ("已清理原始文件 MiB",f(ledger["cleaned_raw_bytes"]/2**20))])
    appendix.extend(["[逐次运行](results/tables/cells.csv) · [认证交付索引](results/tables/certificates.csv) · "
         "[在位改善](results/tables/steps.csv) · [时点截面](results/tables/snapshots.csv) · [未启动登记](results/tables/unstarted.csv) · "
         "[规模及构成](results/tables/strata.csv) · [互斥阶段耗时](results/tables/stage_ledger.csv) · [完整核验](results/verification.json)"])
    (HERE/"APPENDIX_zh.md").write_bytes(("\n".join(appendix)+"\n").encode())


if __name__=="__main__":
    main()
