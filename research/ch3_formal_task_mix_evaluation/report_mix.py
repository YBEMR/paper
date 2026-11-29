"""Produce paired numerical tables and a plain-language report from verified observations."""
from statistics import mean
from mix_data import ARMS,HERE,LEVELS,OUT,PARTS,data,read_json
from appendix_ambient import fmt,grid

NAMES=dict(Proposed="本文算法",Zhou="逐任务周氏适配",Li="逐任务李氏适配",GA="遗传算法",
           C2="普通快速搜索",ZQ="窗口级周氏适配",LQ="窗口级李氏适配")

def val(x,s=2):
    return f"{float(x):.{s}f}" if x not in (None,"") else "—"

def sequence(values,s=2):
    return "、".join(val(x,s) for x in values)

def main():
    v=read_json(OUT/"verification.json");assert v["passed"]
    meth={(int(r["mix_pct"]),r["arm"]):r for r in data("methods")}
    pairs={(int(r["mix_pct"]),r["other"]):r for r in data("comparisons")}
    fixed={(r["scope"],r["arm"],int(r["mix_pct"])):r for r in data("fixed_device_summary")}
    fixed_energy={(r["arm"],int(r["mix_pct"])):r for r in data("fixed_mix_energy")}
    changes={(r["arm"],int(r["low_pct"]),int(r["high_pct"])):r for r in data("fixed_mix_comparisons")}
    savings={(r["other"],int(r["mix_pct"])):r for r in data("fixed_pair_savings")}
    lines=["# 任务类型组成如何影响异构调度与系统能耗",""]
    cov=[int(meth[p,"Proposed"]["reliable"]) for p in LEVELS]
    lines.append("在每秒请求数、到达时刻和期限均相同的条件下，将 A 类任务占比依次设为 30%、50%、70%，"
                 f"本文算法在 12 条任务流中分别可靠完成 **{cov[0]}、{cov[1]}、{cov[2]} 条**。"
                 "可靠完成要求三次独立求解中至少两次在限时内交付整条流的安全排程。")
    prop=[fixed["method","Proposed",p] for p in LEVELS]
    if int(prop[0]["n"]):
        lines.extend(["",f'固定三个比例下本文算法都能可靠完成的 {prop[0]["n"]} 条流，平均系统能耗依次为 '
            f'**{sequence([fixed_energy["Proposed",p]["mean_J"] for p in LEVELS])} J**。这是同一批基础流随任务组成变化的表现。'])
    text=[]
    for a in ("GA","C2"):
        rows=[savings[a,p] for p in LEVELS]
        if int(rows[0]["n"]):
            vals=[float(r["mean_saving_pct"]) for r in rows]
            p=LEVELS[vals.index(max(vals))]
            text.append(f'与{NAMES[a]}在三个比例都可靠的 {rows[0]["n"]} 条流上，本文算法平均节能率依次为 '
                        f'{sequence(vals)}%，其中 {p}% 最高。')
        else:
            text.append(f'本文算法与{NAMES[a]}缺少三个比例均可靠的同一组流，因此只能按各比例的已有配对报告节能率。')
    lines.extend(["","".join(text)+"三个比例在固定可比流上均有节能收益，节能率最高的任务组成随对照算法而变。"])
    if int(prop[0]["n"]):
        x,y=prop[0],prop[-1]
        lines.extend(["","在本文算法的同一组可靠流上，A 类任务分给 GPU 的比例从 "
            f'{val(100*float(x["A_gpu_share"]))}% 变为 {val(100*float(y["A_gpu_share"]))}%，B 类从 '
            f'{val(100*float(x["B_gpu_share"]))}% 变为 {val(100*float(y["B_gpu_share"]))}%。GPU 有效计算时间从 '
            f'{val(x["gpu_busy_s"])} s 变为 {val(y["gpu_busy_s"])} s，NPU 从 {val(x["npu_busy_s"])} s 变为 '
            f'{val(y["npu_busy_s"])} s。分配比例按各类型自身的请求数计算。A 类增多后，GPU 承担了更大比例的 A 类推理，同时仍执行多数 B 类请求。两种加速器的有效计算时长接近，任务计数的变化幅度大于计算时长的变化。'])
        lines.extend(["",f'两端任务组成下，GPU 的全时域驻留平均频率为 {val(x["gpu_mean_GHz"],3)}、{val(y["gpu_mean_GHz"],3)} GHz，'
           f'NPU 为 {val(x["npu_mean_GHz"],3)}、{val(y["npu_mean_GHz"],3)} GHz。各流连续峰温上界取等权平均后，'
           f'GPU 为 {val(x["gpu_peak_upper_C"])}、{val(y["gpu_peak_upper_C"])}°C，NPU 为 {val(x["npu_peak_upper_C"])}、{val(y["npu_peak_upper_C"])}°C。'])
    new=[(a,p,int(pairs[p,a]["common"])) for a in ("Zhou","Li") for p in LEVELS if int(pairs[p,a]["common"])]
    lit=("逐任务文献适配产生了新的可靠配对，"+"，".join(f'{NAMES[a]}在 {p}% 有 {n} 条' for a,p,n in new)+"。") if new else "两种逐任务文献适配在三个比例均未产生与本文算法共同可靠的对照流。"
    lines.extend(["",lit+"两种窗口级文献适配在 30% 和 50% 各有可比较的流，70% 时均无安全交付。这些观察仅覆盖本次十二条固定到达序列和 60 秒限时。分配、频率、温度和能耗之间的关联不能替代机制消融。"])
    lines.extend(["","## 安全覆盖和同流节能","","每格依次为安全次数 / 36、可靠流数 / 12。热限 80°C，所有请求期限 300 ms。"])
    grid(lines,["方法",*[f"A占比 {p}%" for p in LEVELS]],
         [(NAMES[a],*[f'{meth[p,a]["safe"]}/36，{meth[p,a]["reliable"]}/12' for p in LEVELS]) for a in ARMS])
    grid(lines,["基线",*[f"{p}% 共同流数，平均节能率" for p in LEVELS],"三比例固定流数"],
         [(NAMES[a],*[f'{pairs[p,a]["common"]} 条，'+(val(pairs[p,a]["mean_saving_pct"])+"%" if pairs[p,a]["mean_saving_pct"] else "—") for p in LEVELS],savings[a,30]["n"]) for a in ARMS[1:]])
    wins,overlaps,losses=(sum(int(r[k]) for r in pairs.values()) for k in ("win","overlap","loss"))
    common=sum(int(r["common"]) for r in pairs.values())
    assert wins+overlaps+losses==common
    lines.extend([f"按任务流、任务比例和对照方法逐项配对，共 {common} 项。按登记的能耗比较规则，本文算法胜 {wins} 项、能耗区间重叠 {overlaps} 项、负 {losses} 项。同一条流可与多个对照方法配对。",""])
    lines.extend(["![三个比例下的安全交付与可靠覆盖](results/figures/zh/03_coverage_main.png)","","## 固定样本上的能耗和设备行为",""])
    grid(lines,["方法","固定流数",*[f"{p}% 平均 J" for p in LEVELS],"30%→70% 逐流平均变化"],
         [(NAMES[a],fixed["method",a,30]["n"],*[val(fixed_energy[a,p]["mean_J"]) for p in LEVELS],val(changes[a,30,70]["mean_change_pct"])+"%" if changes[a,30,70]["mean_change_pct"] else "—") for a in ARMS])
    lines.append("遗传算法和普通搜索在三种组成都可靠的同一组流上，系统能耗也随 A 类占比升高而增加。两种窗口级适配在 70% 缺少安全解，其三比例能耗趋势留空。表中的能耗先取每流成功重复中位数，再跨固定任务流等权平均。")
    rows=[fixed["C2",a,p] for p in LEVELS for a in ("Proposed","C2")]
    grid(lines,["本文与普通搜索固定配对","A占比","流数","A派GPU %","B派GPU %","GPU利用率 %","NPU利用率 %","计算活动 J","温度相关 J"],
        [(NAMES[r["arm"]],r["mix_pct"],r["n"],*[val(100*float(r[k])) if r[k] else "—" for k in ("A_gpu_share","B_gpu_share","gpu_utilization","npu_utilization")],
          val(r["activity_J"]),val(r["temperature_J"])) for r in rows])
    lines.extend(["![按任务类型统计的 GPU 与 NPU 分配比例](results/figures/zh/04_allocation_fixed.png)","",
      "冻结画像给出了计算时间和功耗随类型、设备与频档的差异。在 GPU 最低档，A、B 两类主推理分别需 33.8、24.7 ms；在 NPU 最低档，分别需 39.6、42.0 ms。最高档时对应的 GPU 时间为 14.4、13.4 ms，NPU 为 28.4、26.4 ms。因此，同样一个请求在两种设备上的计算时长和成本会随类型与频档改变。按次计数、有效计算时间和认证排程活动能耗应结合解读。[冻结画像](config/diagnostic_profiles.csv)","",
      "## 时限和适用范围",""])
    grid(lines,["A占比","本文首个安全解中位 s","最终在位解交付中位 s","实际结束中位 s"],
         [(p,*[val(meth[p,"Proposed"][k]) for k in ("first_median_s","last_median_s","wall_median_s")]) for p in LEVELS])
    lines.append("A 类占 30% 时，最长的 16 秒重载为主流三次均未交付安全解。占 50% 时，该流三次中有两次安全成功，一次仅交付超温候选，因此仍达到可靠标准。占 70% 时，12 秒和 16 秒的均衡及重载为主流共四条均在三次 60 秒预算内未取得完整安全证书，8 秒和 10 秒的同类流仍可完成。任务类型比例与流长、重载场景组合共同限定了本次观测的覆盖范围。")
    lines.extend(["三个比例使用同一批次、同一设备画像和同一热模型。每个比例在每个一秒场景内精确成立。原 stream 决定的槽位次序保留，kind 决定新的任务画像。这是隔离到达时序的合成对照；重分配后的类型子流不再各自按原独立周期释放。有限预算下未取得安全排程的流不参与能耗比较。","",
      "[完整数值附录](APPENDIX_zh.md) · [逐次账本](results/tables/cells.csv) · [逐请求分配](results/assignments) · [中文图件](results/figures/zh) · [英文图件](results/figures/en) · [物理证据](results/physical) · [复现说明](REPRODUCE.md)"])
    (HERE/"REPORT_zh.md").write_text("\n".join(lines)+"\n",encoding="utf8")

if __name__=="__main__":main()
