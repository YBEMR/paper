"""Summarize the archived diagnostics without reopening the search."""
import ast
from collections import Counter

from audit import lines
from base import HERE, REG, read, write

BNAMES={"gpu_hot_B":"GPU 聚热 B","symmetric_B":"对称 B","dla_hot_B":"DLA 聚热 B"}
OLD={"gpu_hot_B":493.90,"symmetric_B":500.98,"dla_hot_B":507.74}
METHODS=("Mixed-Ref","Mixed-Energy","Mixed-Thermal")
CAPS=("2","4","8","unrestricted")
STATUS={"safe":"安全","hot":"超温","unresolved":"未决","":"无安全见证"}


def summarize():
    policies=lines("mixed_results.csv")
    excluded=lines("excluded.csv")
    replay=lines("replay_600s.csv")
    verification=read("verification.json")
    relaxation=read("integer_relaxation.json")
    effort=lines("search_efficiency.csv")
    assert set(int(r["rate"]) for r in policies)==set(REG["mixed_rates"])
    by={}
    for row in replay:
        by.setdefault((row["model"],row["digest"]),[]).append(row)
    duration={}
    choices={}
    cap_periodic={}
    cap_entry={}
    for m in BNAMES:
        for seconds in REG["periods_s"]:
            z=[r for r in policies if r["model"]==m and int(r["seconds"])==seconds and r["status"]=="safe"]
            duration[m,seconds]=max((int(r["rate"]) for r in z),default=None)
        for method in METHODS:
            choices[m,method]=max((int(r["rate"]) for r in policies if
                  (r["model"],r["seconds"],r["method"],r["status"])==(m,"1",method,"safe")),default=None)
        for cap in CAPS:
            cap_periodic[m,cap]=max((int(r["rate"]) for r in policies if
                     (r["model"],r["seconds"],r["cap_per_s"],r["status"])==(m,"1",cap,"safe")),default=None)
            cap_entry[m,cap]=max((int(z[0]["rate"]) for (name,_),z in by.items() if name==m and
                z[0]["seconds"]=="1" and len(z)==2 and all(r["finite_status"]==r["tail_status"]=="safe"
                and (cap=="unrestricted" or max(ast.literal_eval(r["entry_switch_by_second"])+
                    ast.literal_eval(r["period_switch_by_second"]))<=int(cap)) for r in z)),default=None)
    ctab=["| 散热模型 | 固定频率见证 | 1 秒混合周期见证 | 两种历史均可进入 | 1 秒整数上界 | 原长期松弛上界 |",
          "| --- | ---: | ---: | ---: | ---: | ---: |"]
    for m,zh in BNAMES.items():
        upper=max(r["integer_service_upper_rps"] for r in relaxation if r["model"]==m
                  and r["rate"] is None and r["seconds"]==1)
        ctab.append(f"| {zh} | 468 | {duration[m,1]} | {cap_entry[m,'unrestricted']} | "
                    f"{upper:.0f} | {OLD[m]:.2f} |")
    mix=["| 模型 | 470 | 480 | 490 | 500 |",
         "| --- | --- | --- | --- | --- |"]
    for m,zh in {**BNAMES,"symmetric_A":"对称 A"}.items():
        states=[]
        for rate in REG["mixed_rates"]:
            one=[r for r in policies if (r["model"],int(r["rate"]),r["seconds"],r["seed"],r["cap_per_s"])
                  ==(m,rate,"1","0","unrestricted")]
            states.append(" / ".join(STATUS[r["status"]] for r in one) if one else "解析排除")
        mix.append(f"| {zh} | "+" | ".join(states)+" |")
    sf=len(effort)
    screen_work=sum(int(r.get("mean_excluded_before_safe",0)) for r in effort)
    probe=next(r for r in effort if (r["model"],r["rate"],r["cap_per_s"])==("gpu_hot_B","470","unrestricted"))
    dcycles=", ".join(f"{BNAMES[m]} "+"/".join(str(duration[m,s] or "—") for s in REG["periods_s"])
                      for m in BNAMES)
    mix_text=("表按 **Mixed-Ref / Mixed-Energy / Mixed-Thermal** 顺序，使用种子 0 的 1 秒不限档诊断。"
              "DLA 聚热 B 在 480 请求/秒时三次配对的普通完整能耗最优都安全，每秒 4 次换档，"
              "周期完整能耗 14.804391 J，最高温度 79.57550°C。2 次版本在同样速率也可实现周期安全,"
              "其周期能耗为 14.923641 J。对称 B 在 470 请求/秒普通能耗优化已安全。"
              "1/2/4 秒各自的最高周期安全见证为 "+dcycles+" 请求/秒。"
              "候选池未发现 490 或 500 的条件 B 安全解，解析排除之外的完整混合排程域仍未裁定。")
    swaps=[]
    for cap in CAPS:
        label=cap if cap!="unrestricted" else "不限"
        fields=[f"{cap_periodic[m,cap] or '—'} / {cap_entry[m,cap] or '—'}" for m in BNAMES]
        swaps.append("| "+label+" | "+" | ".join(fields)+" |")
    histories=("| 每秒实际切换上限 | GPU 聚热 B | 对称 B | DLA 聚热 B |\n"
               "| --- | ---: | ---: | ---: |\n"+"\n".join(swaps)+
               "\n\n表为 1 秒周期的最高安全速率与可由两种历史均合法进入的最高速率（请求/秒）。"
               "横线表示在已检查方案中无相应长期见证。")
    status=Counter((r.get("finite_status"),r.get("tail_status")) for r in replay)
    bad=sum(v for pair,v in status.items() if pair!=("safe","safe"))
    histories+=f" 共复核 {len(replay)} 份入口条件证书，{bad} 份未同时达到 600 秒安全和后续不变温限。"
    actual=verification["formal_attributed_single_core_s"]
    qc=verification["interrupted_validation_upper_s"]
    maximum=verification["strict_combined_accounting_upper_s"]
    budget=(f"核查 {verification['fixed_cells']} 个固定频率单元、{verification['analytic_cells']} 个解析单元，"
            f"归档 {len(policies)} 个带切换限制的正式方法结果，独立复算 "
            f"{verification['independently_replayed_model_and_plans']} 个模型—排程证书。"
            f"正式求解按同池工作量对每种方法分摊 {actual:.1f} 单核秒，单次上限 60 秒。"
            f"以墙钟保守计入停止的技术验证 {qc:.1f} 单核秒后，总上界 {maximum:.1f} 单核秒，低于 7200。"
            "技术验证中修正了超周期按整周期合计次数放行的实现，正式结果逐秒限制。完成的 470 配对检查点原样续跑，未进行针对空结果的算法重复。")
    effort_message=(f"同样以找首份安全为目标的证书工作量诊断覆盖 {sf} 个初始配对条目。"
                    f"在关键 470 工况，完整能耗顺序需检查 {probe['until_safe_pure_energy_order']} 份，"
                    f"加入平均热筛查后需 {probe['until_safe_mean_screen']} 份。所有条目检查首份安全前共省 "
                    f"{screen_work} 次连续认证。本轮未证明热感知搜索具有独立求解效率收益。")
    report=HERE/"REPORT_zh.md"
    s=report.read_text(encoding="utf-8")
    fills={"__CAPACITY_TABLE__":"\n".join(ctab)+"\n\n容量单位为请求/秒。",
           "__MIX_SUMMARY__":"\n".join(mix)+"\n\n"+mix_text.replace("安全,","安全，"),
           "__EFFORT__":effort_message,"__REPLAY_SUMMARY__":histories,"__RUN_SUMMARY__":budget}
    for tag,text in fills.items():
        s=s.replace(tag,text)
    report.write_text(s,encoding="utf-8",newline="\n")
    write("decision_summary.json",{"models":[{"model":m,"fixed":468,
             "periodic_witnesses_rps":{str(t):duration[m,t] for t in REG["periods_s"]},
             "methods_1s_rps":{k:choices[m,k] for k in METHODS},
             "switch_periodic_rps":{k:cap_periodic[m,k] for k in CAPS},
             "switch_inherited_rps":{k:cap_entry[m,k] for k in CAPS}} for m in BNAMES],
             "excluded_cells":len(excluded),"replay_rows":len(replay),"incomplete_replay_rows":bad,
             "total_accounted_upper_cpu_s":maximum})


if __name__=="__main__":
    summarize()
