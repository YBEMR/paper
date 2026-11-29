"""Chinese summary tables and paginated system-energy staircases for the independent cohort."""
import json
from pathlib import Path
from collections import Counter
from statistics import median
from evaluate import HERE,OUT,load
def fmt(v,d=3):return "—" if v in (None,"") else f"{float(v):.{d}f}"
def table(lines,head,data):
    lines+=["","| "+" | ".join(head)+" |","|"+"|".join("---" for s in head)+"|"]
    lines+=["| "+" | ".join(str(x) for x in row)+" |" for row in data];lines.append("")
def run():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.lines import Line2D
    from matplotlib import font_manager
    for font in ("Microsoft YaHei","Noto Sans CJK SC","SimHei"):
        if font in {f.name for f in font_manager.fontManager.ttflist}:
            plt.rcParams["font.family"]=font;break
    plt.rcParams["axes.unicode_minus"]=False
    flow=load("flows");points=load("steps");pairs=load("pairs");contrast=load("contrasts");targets=load("target_contrasts");m=load("mechanism")
    items=json.loads((HERE/"registration/cases.json").read_bytes())["cases"]
    arms=dict(A="解析配额·固定调频",B="低成本配额·固定调频",C="低成本配额·提前调频",R="长预算参照")
    colors=dict(A="#626975",B="#3769a3",C="#007757",R="#a05122")
    idx={(r["case"],r["arm"]):r for r in flow}
    for n in (8,10,12,16):
        fig,axes=plt.subplots(3,2,figsize=(12,8.4))
        fig.subplots_adjust(left=.08,right=.98,bottom=.07,top=.86,hspace=.47,wspace=.22)
        fig.suptitle(f"{n} 个窗口的新任务流：按时交付的安全总能耗",y=.98,fontsize=16)
        legend=[Line2D([],[],color=colors[a],label=arms[a],lw=2) for a in arms]+[Line2D([],[],color="#6f6691",ls=ls,label=lab) for ls,lab in (("--","严格目标"),(":","1% 容差目标"))]
        fig.legend(handles=legend,loc="upper center",bbox_to_anchor=(.5,.947),ncol=6,frameon=False,fontsize=8)
        for i,o in enumerate(x for x in items if x["windows"]==n):
            c=o["id"];caption={"light":"轻载多数","balanced":"均衡","heavy":"重载多数"}[o["group"]]
            for j,subset in enumerate(("ABC","R")):
                ax=axes[i,j];target=idx[c,"R"]["ref_upper"]
                if target:
                    for factor,style in ((1,"--"),(1.01,":")):ax.axhline(float(target)*factor,color="#6f6691",ls=style,lw=.85)
                cap=60 if j else 20
                for arm in subset:
                    for rep,style in enumerate(("-","--",":"),1):
                        cr=[r for r in points if (r["case"],r["arm"],r["rep"])==(c,arm,str(rep))]
                        if cr:ax.step([float(r["t"]) for r in cr]+[cap],[float(r["J"]) for r in cr]+[float(cr[-1]["J"])],where="post",ls=style,color=colors[arm],lw=1.2)
                ax.set(xlim=(0,cap),title=f"{c} · {caption} · {o['requests']} 请求",ylabel="系统能耗（J）")
                ax.ticklabel_format(axis="y",useOffset=False);ax.grid(alpha=.17)
                if i==2:ax.set_xlabel("自空排程启动起的秒数")
        fig.savefig(OUT/f"energy_{n}.png",dpi=150);plt.close(fig)
    lines=["# 独立任务流完整附表","","A、B、C 均为 20 秒；R 为 60 秒。A 和 R 使用第三章解析配额，B 和 C 使用第四章低成本配额，只有 C 提前调频。各流各方法独立重复 3 次。以下全部统计仅使用本轮新任务流。"]
    lines+=["","## 输入、安全覆盖与能耗"]
    table(lines,["流","窗","负载","请求","超过1280","成功次数 A/B/C/R","首解中位秒 A/B/C/R","最终能耗中位 J A/B/C/R","C 相对 R 损失"],
        [(o["id"],o["windows"],{"light":"轻载多数","heavy":"重载多数","balanced":"均衡"}[o["group"]],o["requests"],"是" if o["over_1280"] else "否","/".join(idx[o["id"],a]["safe"] for a in arms)," / ".join(fmt(idx[o["id"],a]["median_first_s"]) for a in arms)," / ".join(fmt(idx[o["id"],a]["median_J"],5) for a in arms),fmt(idx[o["id"],"C"]["ref_gap_pct"])+"%") for o in items])
    lines+=["## 两项机制的独立贡献与完整算法比较","","差值按逐流成功中位数的相对变化等权平均；负值表示测试方法能耗较低。下表的节时、相对节时和时间比是逐次计算后取中位数。"]
    table(lines,["基线→测试","共同可靠流","等权能耗变化","最差流及变化","测试胜/平/负/未配对","共同首解中测试较早","首解节时秒 / 百分比 / 时间比"],
        [(r["base"]+"→"+r["test"],r["common_reliable"]+"/12",fmt(r["avg_pct"])+"%",r["max_degradation_case"]+" "+fmt(r["max_pct"])+"%","/".join(r[k] for k in ("wins","ties","losses","unpaired")),r["first_faster"]+"/"+r["common_first"],fmt(r["first_saved_s"])+" / "+fmt(r["first_saved_pct"])+"% / "+fmt(r["first_ratio"])) for r in contrast])
    lines+=["## 共同目标与完整分母","","用同期可靠 R 的最终认证上界中位数建立目标，容差取其 1.01 倍。成功指截止内任一完整 SAFE 证书上界首次达到目标。空缺表示无相应测量。"]
    table(lines,["基线→测试","目标","基线/测试达标（各36）","共同/仅基线/仅测试/均未/无参照","共同中测试较早","共同节时秒 / 百分比 / 时间比"],
        [(r["base"]+"→"+r["test"],"严格" if r["target"]=="strict" else "1% 容差",r["base_hits"]+"/"+r["test_hits"],"/".join(r[k] for k in ("both","base_only","test_only","neither","no_reference")),r["test_faster"]+"/"+r["both"],fmt(r["median_saved_s"])+" / "+fmt(r["median_saved_pct"])+"% / "+fmt(r["median_time_ratio"])) for r in targets])
    table(lines,["流","严格目标 J","严格达标 A/B/C/R","容差达标 A/B/C/R","C 提前触发 / 完成 / 直接节能","C 成为最终的提前证书"],
        [(o["id"],fmt(idx[o["id"],"R"]["ref_upper"],8),"/".join(idx[o["id"],a]["strict"] for a in arms),"/".join(idx[o["id"],a]["tol"] for a in arms),f"{sum(bool(r['early_start']) for r in s)} / {sum(r['early_status']=='complete' for r in s)} / {sum(bool(r['early_gain_J']) for r in s)}",sum(int(r["early_winner"]) for r in s)) for o in items for s in [[r for r in m if r["case"]==o["id"] and r["arm"]=="C"]]])
    lines+=["## 物理证据、停止与名额"]
    table(lines,["方法","安全交付","可靠流","最高 SAFE 峰温上界 °C","最小 SAFE 期限余量 ms","搜索证书","末段提名/完成","合格超温映射/保留/恢复","结束原因"],
        [(a,sum(int(r["safe"]) for r in sub),sum(int(r["reliable"]) for r in flow if r["arm"]==a),fmt(max((float(r["max_safe_peak_C"]) for r in sub if r["max_safe_peak_C"]),default=None),5),fmt(min((float(r["min_safe_slack_ms"]) for r in sub if r["min_safe_slack_ms"]),default=None),2),sum(int(r["search_certs"] or 0) for r in sub),"/".join(str(sum(int(r[k]) for r in sub)) for k in ("tail_nominated","tail_completed")),"/".join(str(sum(int(r[k]) for r in sub)) for k in ("hot_eligible","hot_retained","hot_recovered")),str(dict(Counter(r["process_stop"] for r in sub)))) for a in arms for sub in [[r for r in m if r["arm"]==a]]])
    bounds=[]
    for o in items:
        sub=[r for r in m if r["case"]==o["id"]]
        def extreme(arm,field,fn):
            return fmt(fn((float(r[field]) for r in sub if r["arm"]==arm and r[field]),default=None),3)
        failed=[r["arm"]+r["rep"]+"="+r["outcome"] for r in sub if r["safe"]=="0"]
        bounds.append((o["id"]," / ".join(extreme(a,"max_safe_peak_C",max) for a in arms)," / ".join(extreme(a,"min_safe_slack_ms",min) for a in arms),", ".join(failed) or "全部按时交付"))
    table(lines,["新流","各自 SAFE 最高峰温上界 °C A/B/C/R","各自 SAFE 最小期限余量 ms A/B/C/R","失败单元与停止阶段"],bounds)
    lines+=["","原始输入、排程、连续证书与温度轨迹按哈希索引。能耗阶梯首次 SAFE 之前留白，交付后的阶梯保留到截止。重复运行用不同线型表示；不同方法用颜色表示。"]
    table(lines,["证据","文件"],[
        ("登记","[预登记协议](PROTOCOL.md) · [新输入登记](registration/cases.json) · [历史分支](registration/branches.csv) · [历史排除项](registration/exclusion_words.csv) · [历史请求指纹](registration/historical_request_files.csv) · [排序和选择](registration/selection.csv)"),
        ("比较","[各流结果](results/flows.csv) · [逐次配对](results/pairs.csv) · [全部达标和未达标](results/targets.csv) · [两项机制及完整算法](results/contrasts.csv)"),
        ("交付过程","[能耗阶梯](results/steps.csv) · [8窗](results/energy_8.png) · [10窗](results/energy_10.png) · [12窗](results/energy_12.png) · [16窗](results/energy_16.png)"),
        ("机制与物理","[触发、失败和恢复](results/mechanism.csv) · [提前事件](results/early_events.csv) · [映射名额](results/mapping_slots.csv) · [全部交付证书](results/certificates.csv) · [连续轨迹](results/physical) · [在线日志](results/logs)"),
        ("资源","[正式及预热总账](results/budget.json) · [单元明细](results/cells.csv) · [独立准备与离线核对](resources)")])
    (HERE/"APPENDIX_zh.md").write_bytes(("\n".join(lines).rstrip()+"\n").encode())
if __name__=="__main__":run()
