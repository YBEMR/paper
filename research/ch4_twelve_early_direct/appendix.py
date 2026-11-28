"""Render Chinese evidence tables from verified receipts and paired comparisons."""
from collections import Counter
from statistics import mean, median
import json
from analysis import HERE,OUT,read,number,values

GROUP={"all":"全部十二流","development":"原开发四流","remaining":"其余八流"}
ARMS={"A":"A20","B":"B20","R":"R60"}
def fmt(x,digits=3):
    return "—" if x in ("",None) else f"{float(x):.{digits}f}"
def table(lines,headers,rows):
    lines+=["","| "+" | ".join(headers)+" |","|"+"|".join("---" for _ in headers)+"|"]
    lines+=["| "+" | ".join(str(x) if x not in (None,"") else "—" for x in row)+" |" for row in rows]
    lines.append("")
def paragraph(lines,title,body):
    lines.extend(["## "+title,"",body,""])
def main():
    c=read("cells");f=read("all_flows");m=read("mechanism");p=read("paired");h=read("targets");q=read("certificates");tr=read("search_tradeoffs");sl=read("mapping_slots")
    groups=read("cohort_comparison");metrics=read("cohort_methods");targets=read("cohort_targets")
    b=json.loads((OUT/"budget.json").read_bytes())
    L=["# 完整任务流确认附表",""]
    paragraph(L,"运行口径","A20 为固定阶段，B20 为提前调频后恢复同一搜索，R60 为本次重新运行的第三章。每种方法每流 3 次。阶段时刻均自该单元独立空排程启动起算。一个任务流有至少 2 次按时安全交付，计为可靠。")
    table(L,["分组","方法","安全交付","可靠流","首解中位秒","相对 R60 平均能耗损失","严格达标","容差达标","SAFE 峰温上界最高 °C","最小期限余量 ms"],
        [(GROUP[r["group"]],ARMS[r["arm"]],r["safe"]+"/"+r["units"],r["reliable"]+"/"+str(int(r["units"])//3),fmt(r["median_first_s"]),fmt(r["mean_ref_loss_pct"])+"%",r["strict_hits"]+"/"+r["units"],r["tolerance_hits"]+"/"+r["units"],fmt(r["peak_upper_C"],5),fmt(r["min_deadline_slack_ms"],2)) for r in metrics])
    paragraph(L,"同预算最终能耗","逐次胜负用认证能耗区间判定，上界严格小于另一方下界才算胜。逐流先取最终安全证书点估计的重复中位数，再对共同可靠流的相对变化等权平均。正数表示提前方案耗能较高。")
    table(L,["分组","共同可靠流","B 胜 / 平 / A 胜 / 未配对","B 相对 A 平均变化","B 最差工况及变化","配对首解 B−A 中位秒"],
        [(GROUP[r["group"]],r["common_reliable"]+"/"+r["flows"]," / ".join(r[k] for k in ("B_win","tie","A_win","unpaired")),fmt(r["mean_B_minus_A_pct"])+"%",r["worst_case"]+" "+fmt(r["worst_B_minus_A_pct"])+"%",fmt(r["B_minus_A_first_median_s"])) for r in groups])
    paragraph(L,"共同质量目标、完整分母与实际来源","严格目标为本流同期 R60 成功证书能耗上界中位数，容差目标为其 1.01 倍。每份按时 SAFE 证书都参与首次命中判断。节时按 A 达标时间减 B 达标时间，正值表示 B 提前。每次首次达标的证书和准确来源见 targets.csv。")
    table(L,["分组","目标","A 达标","B 达标","仅 A / 仅 B / 双方 / 均未","共同中 B 更早 / 同时 / A 更早","共同节时中位秒","B 首次命中来自构造 / 提前 / 末段"],
        [(GROUP[r["group"]],"严格" if r["target"]=="strict" else "1% 容差",r["A_hits"]+"/"+r["total"],r["B_hits"]+"/"+r["total"]," / ".join(r[k] for k in ("only_A","only_B","both","neither"))," / ".join(r[k] for k in ("earlier_B","same_time","earlier_A")),fmt(-float(r["B_minus_A_median_s"])) if r["both"]!="0" else "—"," / ".join(r[k] for k in ("B_hit_search","B_hit_early","B_hit_tail"))) for r in targets])
    paragraph(L,"逐流首解、能耗与达标","表内 A / B / R 依次为 A20、B20、R60。每一方法的成功次数和目标命中均以 3 为分母；缺少安全证书或共同达标时间用空缺。")
    table(L,["流","组","安全次数 A/B/R","首解秒 A/B/R","最终能耗 J A/B/R","B 相对 A","相对 R60 损失 A/B","严格 A/B/R","容差 A/B/R","容差共同 / B早 / 节时中位秒"],
        [(r["case"],"开发" if r["group"]=="development" else "其余","/".join(r[a+"_safe"] for a in "ABR")," / ".join(fmt(r[a+"_first_s"]) for a in "ABR")," / ".join(fmt(r[a+"_median_J"],5) for a in "ABR"),fmt(r["B_minus_A_pct"])+"%", " / ".join(fmt(r[a+"_gap_percent"])+"%" for a in "AB"),"/".join(r[a+"_strict"] for a in "ABR"),"/".join(r[a+"_tolerance"] for a in "ABR"),r["tolerance_both"]+" / "+r["tolerance_B_earlier"]+" / "+(fmt(-float(r["tolerance_B_minus_A_s"])) if r["tolerance_B_minus_A_s"] else "—")) for r in f])
    paragraph(L,"提前调频、恢复搜索和映射名额","正式时钟内读取在位证书。原搜索进程保留候选池、已访问集合和当前迭代位置；每次恢复核对对象身份、大小、候选名次、束宽、进程号与绝对截止。中性准入额外逐项比对池的候选顺序和已访问集合，正式日志只保存冻结入口原有的状态摘要。")
    table(L,["分组","B 单元","触发 / 完成 / 严格改善 / 成为最终","提前占时中位秒","恢复后构造证书","A 最终映射在 B 已访问 / 已认证 / 已提名 / 已完成优化"],
        [(GROUP[r["group"]],r["pairs"]," / ".join(r[k] for k in ("triggered","completed","strictly_improved","early_final")),fmt(r["occupied_median_s"]),int(float(r["resumed_certificates"]))," / ".join(str(int(float(r[k]))) for k in ("A_winning_mapping_B_attempted","A_winning_mapping_B_certified","A_winning_mapping_B_nominated","A_winning_mapping_B_completed"))) for r in groups])
    table(L,["分组","方法","构造完成层 / 构造证书","末段提名 / 启动 / 完成","原合资格 HOT / 保留提名 / 调频恢复 SAFE"],
        [(GROUP[r["group"]],ARMS[r["arm"]],r["layers"]+" / "+r["issued_search"]," / ".join(r[k] for k in ("tail_nominated","tail_started","tail_completed"))," / ".join(r[k] for k in ("hot_eligible","hot_retained","hot_recovered"))) for r in metrics])
    bb=[r for r in m if r["arm"]=="B"]
    table(L,["流","按时触发 / 完成","提前证书成为最终","严格直接节能 J（各次）","提前占时秒（各次）","未触发或未完成原因"],
        [(case,str(sum(bool(r["pause_start_s"]) for r in case_rows))+" / "+str(sum(r["trigger_status"]=="completed" for r in case_rows)),int(sum(values(case_rows,"early_became_final")))," / ".join(fmt(r["strict_gain_J"],4) for r in case_rows)," / ".join(fmt(r["occupied_s"]) for r in case_rows),", ".join(r["rep"]+"="+r["trigger_status"] for r in case_rows if r["trigger_status"]!="completed") or "无") for case in sorted({r["case"] for r in bb}) for case_rows in [sorted((r for r in bb if r["case"]==case),key=lambda r:r["rep"])]])
    paragraph(L,"重点工况的搜索机会","“已尝试”计入实际闭合全映射的时序重放记录及已认证构造映射，排除提前调频和末段子进程。“已认证”要求出现完整构造证书。一次映射被重放并不能证明所有频率配置均已探索。")
    table(L,["工况/重复","构造完成层 A / B","构造认证 A / B","B 恢复后层 / 证书","A 最终映射在 B 尝试 / 认证 / 提名 / 完成","A−B 容差节时秒","B−A 最终能耗"],
        [(r["case"]+"/"+r["rep"],aa["layers"]+" / "+bb1["layers"],aa["search_certs"]+" / "+bb1["search_certs"],(bb1["layers_after_resume"] or "—")+" / "+(bb1["certs_after_resume"] or "—")," / ".join(bb1[k] or "—" for k in ("original_winner_attempted_B","original_winner_certified_B","original_winner_nominated_B","original_winner_completed_B")),fmt(-float(r["tolerance_B_minus_A_s"])) if r["tolerance_B_minus_A_s"] else "—",fmt(r["B_minus_A_percent"])+"%") for r in p if r["case"] in ("A02","B07","C11","C12") for aa,bb1 in [[next(i for i in m if i["case"]==r["case"] and i["rep"]==r["rep"] and i["arm"]==a) for a in "AB"]]])
    paragraph(L,"资源与物理核验","各单元限时内接受完整写出的证书。自然结束、资源保护和墙钟截止分别保留。下表的动态规划时间只包括写出返回记录的调用，截断工作的耗时留在单元墙钟。提前阶段的细项包含在其总占时内。")
    table(L,["方法","实例","搜索构造 / 构造认证","提前占时","其中交接 / 已返回调频 / 认证","末段提名 / 交接 / 已返回调频 / 认证","自然结束 / 墙钟截止 / 其他"],
        [(ARMS[arm],fmt(sum(values(part,"instance_s")))," / ".join(fmt(sum(values(part,k))) for k in ("search_construct_s","search_cert_s")),fmt(sum(values(part,"early_occupied_s"))) if arm=="B" else "—"," / ".join(fmt(sum(values(part,k))) for k in ("early_handoff_s","early_dp_completed_s","early_cert_s")) if arm=="B" else "—"," / ".join(fmt(sum(values(part,k))) for k in ("tail_selection_s","tail_handoff_s","tail_dp_completed_s","tail_cert_s")),f"{stops['natural']} / {stops['wall']} / {len(part)-stops['natural']-stops['wall']}") for arm in "ABR" for part in [[r for r in c if r["arm"]==arm]] for stops in [Counter(r["stop"] for r in part)]])
    unique=sum(len(json.loads(ix.read_bytes())["plans"]) for ix in (OUT/"physical").glob("*/index.json") if ix.parent.name!="neutral")
    table(L,["项目","记录"],[
        ("名义与实际",f"{b['units']}/108 单元；名义 {b['summed_nominal']}/3600 单核墙钟秒，单元累计计费 {b['charged']:.3f} 秒。正式进程树 {b['formal']['cpu_s']:.3f}/3800 核秒，公共预热与准入 {b['prep']['cpu_s']:.3f}/240 核秒。"),
        ("物理证据",f"共 {len(q)} 份正式交付，含 {sum(r['status']=='SAFE' for r in q)} 份 SAFE；去重后 {unique} 份正式排程、证书及连续轨迹。另列中性准入轨迹。按阶段截止排除交付数 {b['late']}。"),
        ("归档核对","验证请求哈希、计划身份、物理事件时间连接及温度连续性、期限余量、峰温和能耗界；按映射核对优化前后设备分配，逐单元核对最多四个不同名额。"),
        ("轨迹还原","在各流 physical 目录的 index.json 中按排程哈希查找 plan、certificate 所在的 tar 文件；按索引的 blocks 顺序读取并 zlib 解压字节，拼接为 shape 指定的 float64 矩阵。复核每块哈希和整条 trace_sha。相同物理内容去重，各次在线认证耗时和交付时刻保留在单元日志。"),
        ("冻结","第三章 a38630d8b9e2a025e13992203e64b760b8e33870；配额 84f6a4c64ac3fa78f6fa8f7fa651f8d36675eb95；提前调频 6ca8d3b3588625aada5039b461d574457bba4651；预热 f0e55b86a7c2edb20b7f2b7c41f96668aff516a5。")])
    table(L,["核对内容","文件"],[
        ("逐流、逐次与目标","[逐流附表](results/all_flows.csv) · [逐次配对](results/paired.csv) · [逐次目标和证书来源](results/targets.csv) · [全分母汇总](results/cohort_targets.csv)"),
        ("阶段、映射、搜索","[提前调频事件](results/early_events.csv) · [时间、恢复及访问记录](results/mechanism.csv) · [名额账本](results/mapping_slots.csv) · [配对搜索分歧](results/search_tradeoffs.csv)"),
        ("阶梯图","[原开发流](results/energy_development.png) · [其余流上图](results/energy_remaining_1.png) · [其余流下图](results/energy_remaining_2.png) · [逐次阶梯数据](results/steps.csv)"),
        ("证书和资源","[物理排程及连续轨迹](results/physical) · [认证交付](results/certificates.csv) · [单元账本](results/cells.csv) · [资源总账](results/budget.json) · [在线日志](results/logs) · [输入登记](results/registration.json) · [准入和监督记录](results/audit)")])
    (HERE/"APPENDIX_zh.md").write_bytes(("\n".join(L).rstrip()+"\n").encode("utf8"))
if __name__=="__main__":main()
