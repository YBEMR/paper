"""Build traceable Chinese numerical appendices from the verified CSV outputs."""
import json
from collections import Counter
from evaluate import HERE,OUT,REG,ARMS,read
def fmt(v,d=3):return "—" if v is None or v=="" else f"{float(v):.{d}f}"
def table(lines,head,rows):
    lines.append("");lines.append("| "+" | ".join(head)+" |");lines.append("|"+"|".join("---" for h in head)+"|")
    lines.extend("| "+" | ".join(map(str,r))+" |" for r in rows);lines.append("")
def main():
    m=read("methods");energy=read("equal_budget");paired=read("matched_targets");flow=read("flow_results");budget=json.loads((OUT/"budget.json").read_bytes())
    lines=["# 附表　方法、逐流结果和交付时间","能耗单位为焦耳，时间单位为秒。空值表示没有可用的安全证书、共同达标重复或可靠参照。"]
    for group in ("main","auxiliary"):
        lines.append("## "+("主比较" if group=="main" else "辅助窗口配额适配"))
        table(lines,["方法","安全/登记","可靠流/12","成功首解中位秒","严格达标/36","容差达标/36","相对长参照均差","共同可靠流","实际墙钟中位秒"],[(r["arm"],r["safe"]+"/36",r["reliable"],fmt(r["first_success_median_s"]),r["strict_hits"],r["tol01_hits"],fmt(r["gap_to_long_pct"])+"%" if r["gap_to_long_pct"] else "—",r["common_long_flows"],fmt(r["wall_median_s"])) for r in m if r["group"]==group])
    lines+=["## 等预算比较","胜、交叠、负依据认证能耗区间。长参照在本表也只截取同次运行的前二十秒。单方与双方未成功计入完整分母。"]
    table(lines,["第四章对照","共同可靠流","等权节能率 %","最不利流","该流节能率 %","胜/交叠/负","仅第四章/仅对照/均无"],[(r["other"],r["common_reliable"],fmt(r["mean_saving_pct"]),r["worst_case"] or "—",fmt(r["worst_saving_pct"]),"/".join(r[k] for k in ("win","overlap","loss")),"/".join(r[k] for k in ("Ch4_only","other_only","neither"))) for r in energy])
    lines+=["## 达标率和配对节时","每行登记三十六对。仅共同达标对参与节时、相对节时与时间比的中位数计算。正节时表示第四章更早。长预算参照在此使用完整截止。"]
    for goal,title in (("first","首次安全交付"),("strict","严格目标"),("tol01","百分之一容差目标")):
        lines.append("### "+title)
        table(lines,["对照","共同","仅第四章","仅对照","均未达","缺参考","节时 s","相对节时 %","对照/第四章时间"],[(r["other"],r["both"],r["Ch4_only"],r["other_only"],r["neither"],r["no_reference"],fmt(r["saved_s"]),fmt(r["relative_pct"]),fmt(r["ratio"])) for r in paired if r["goal"]==goal])
    lines+=["## 逐流安全次数与成功重复能耗中位数","每格为安全次数及成功能耗中位数。每个方法每流登记三次。完整上下界、峰温与余量见逐流表。"]
    ix={(r["case"],r["arm"]):r for r in flow}
    for arms in (ARMS[:7],ARMS[7:]):
        table(lines,["输入","窗口次序","请求数",*arms],[[o["id"],o["word"],o["requests"],*[ix[o["id"],a]["safe"]+" / "+fmt(ix[o["id"],a]["J"]) for a in arms]] for o in REG])
    lines+=["## 截止与物理证据","单元总墙钟包含启动与回收。阶段表按同一时间轴记账，遗传优化中的认证已从遗传搜索独占时间扣除。构造与普通候选评价共同计时。写盘与认证共享观测边界。单独记录的连续评价内核耗时属于认证时间的子集。未分解部分保留。"]
    totals=read("stage_totals")
    table(lines,["方法","实际总墙钟","实例","构造含打分","遗传交接","遗传独占","文献调整","完成调频内核","认证含写盘","其余含交接提名¹"],[(r["arm"],fmt(r["actual_wall_s"],1),*[fmt(r[k],1) for k in ("instance","construct_and_score","ga_handoff","genetic","literature_adjustment","completed_dp","cert_and_write")],fmt(sum(float(r[k]) for k in ("map_handoff","selection","unattributed")),1)) for r in totals])
    lines+=["¹ 阶段项目加总对应封顶计费墙钟，实际总墙钟另含最后的监督回收差额。不同任务流可以并行，总墙钟为单元墙钟之和。","## 故障与失败"]
    trans={"certificate deadline":"认证开始后到达截止","HOT delivered; no SAFE":"已有超温证书，尚无安全交付","task timing construction failed":"逐任务试放后仍有阶段未排","quota pool empty":"窗口配额构造空池","construction unfinished at deadline":"截止时构造尚未完成","no legal terminal delivered":"自然结束时没有合法终端","fault":"执行故障","cpu_guard":"资源截断"}
    trans["all delivered HOT; next certificate interrupted"]="已交付候选全部超温，下一次认证到期"
    table(lines,["方法","原因","次数"],[(r["arm"],trans.get(r["outcome"],r["outcome"]),r["count"]) for r in read("failure_summary")])
    lines+=["## 宿主后台负载敏感性","下表剔除任一方运行与后台整理可能重叠的配对。能耗达标还剔除同期长参照受波及的整条流。保留样本的组成因此发生变化。完整分母主比较保留在前表。"]
    table(lines,["对照","目标","保留对数","第四章达标","对照达标","共同达标","共同配对节时中位秒"],[(r["other"],{"first":"首解","strict":"严格","tol01":"容差"}[r["goal"]],r["remaining_pairs"],r["ch4_hit"],r["other_hit"],r["both"],fmt(r["paired_median_saved_s"])) for r in read("host_sensitivity")])
    lines+=["## 资源与复核"]
    table(lines,["项目","登记"],[("正式单元",str(budget["cells"])+" / 324"),("未启动",budget["unstarted"]),("名义限额 / 实际发放秒",f'7920 / {budget["issued"]}'),("正式进程树实际 / 上限核秒",fmt(budget["formal"]["cpu_s"])+" / 8400"),("公共准备实际 / 上限核秒",fmt(budget["preparation"]["cpu_s"]+budget["preparation"]["prior"])+" / 360"),("正式批次并行历时秒",fmt(budget["formal"]["elapsed_parallel_s"])),("绑定逻辑核",budget["formal"]["cores"]),("可还原的唯一连续排程",budget["physical_plans"]),("离线物理归档核秒",fmt(budget["archive_cpu_s"]))])
    (HERE/"APPENDIX_zh.md").write_text("\n".join(lines)+"\n",encoding="utf8")
if __name__=="__main__":main()

