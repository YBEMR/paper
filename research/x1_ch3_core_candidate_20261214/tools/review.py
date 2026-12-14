"""Inventory published design evidence and regenerate the four review figures."""
from pathlib import Path
import sys,statistics,xml.etree.ElementTree as ET,html
sys.path.insert(0,str(Path(__file__).resolve().parent))
from evidence import *

def review():
    result=[]
    def add(k,claim,category,path,n,reason,scope,version=BASE):
        result.append(dict(experiment=k,claim=claim,category=category,archive=version,source=path,
                      rows=n,reason=reason,minimum_action=scope))
    for name in ("comprehensive/physics","comprehensive/thermal_audit","design_basis/micro_exact",
                 "design_basis/grid_cost","design_basis/quota_pairs","design_basis/proxy_summary",
                 "design_basis/proxy_candidates","design_basis/formal_drop9800","design_basis/mixed_regression",
                 "synthesis/retention","synthesis/route_features","synthesis/routing_comparison",
                 "mapping_diversity/forecast","mapping_diversity/nominations","mapspace/mapping_panel",
                 "mapspace/matched_calls","deadline_quota/summary","prefinal_quality/bounds",
                 "compact/holdout","compact/regression","confirmation/diagnosis","freeze/four_cuts_regression"):
        f=REF/(name+".csv")
        if f.exists():
            add(name,"物理、参数或设计演进","A",name+".csv",len(rows(f)),
                "保留原实验的执行版本、工况、约束和预算。只用于解释设计依据","引用原表并注明实验阶段")
    for path in ("design_basis/factors","release/factor_controls","synthesis/ablation","compact/screen",
                 "confirmation/screen","confirmation/combinations","confirmation/regression","comprehensive/runs"):
        g=collections.defaultdict(list)
        for r in rows(REF/(path+".csv")):g[r.get("arm") or r["factor"]].append(r)
        for arm,rr in sorted(g.items()):
            note="参数选择或历史对照"
            if arm.startswith(("Phase","Template","Cluster")):note="交织、相位及模板"
            if arm.startswith(("Capacity","Drop","OneCapacity")):note="负载切片"
            if arm.startswith(("Grid","FixedFinish","NPUFirst","ReferenceDVFS")):note="调频实现与时间网格"
            if arm.startswith(("Check","Pool","Seed","Map","Recipe")):note="候选池、检查或映射预算"
            if arm.startswith(("Quota","Integer","Energy","Load")):note="整数配额的筛选依据"
            tags=sorted(set(r.get("case") or r.get("tag","") for r in rr))
            add(arm,note,"A",path+".csv#"+arm,len(rr),"历史设定可追溯。定量因果主张另见 C 类条目",
                "保留原始版本标注。适用登记项 "+", ".join(tags[:8])+(" 等" if len(tags)>8 else ""))
    for name in ("confirmation/timing_summary","release/timing_summary","compact/timing_summary","design_basis/timing","synthesis/timing_medians"):
        add(name,"原流程时间","A",name+".csv",len(rows(REF/(name+".csv"))),"编译、计时边界或算法版本不同","只作同批历史对比")
    add("历史 Core","109 项登记结果","B","results/prior_109.csv",109,"回执逐项一致且通过静态迁移和分支验收","保留研究变体来源",SIM)
    add("入口验收","有序路径、回放、提名与证书","B","results/acceptance.csv",14,"8 类代表工况，含 6 次重复","可报告覆盖范围内的一致性",HYBRID)
    add("受控引用","同物理输入与请求日历","B","results/control_links.csv",10,"按完整输入匹配","不可作为额外独立样本")
    add("独立受控","四个环境入口、两项比例、两项规模","B","results/controls.csv",8,"已补跑，mix60 保留容量见证","同时引用原受控回执","candidate")
    add("安全证书","最终排程、整机能耗、认证上界","B","results/temperature.csv",121,"每个安全行独立复积分","替换上界，区分真实事件与数值包络","candidate")
    add("历史配对","共同安全和节能比例","B","baseline_review.csv",669,"保留历史认证和原预算，不能声称内部均用新认证器","缺排程的 58 行另列")
    add("独立适配","独立 CAuWS、Niknafs","B","results/adaptations.csv",176,"共同安全重算，130 份安全记录复核","与共同候选对照分开","552d6c7010bcc61d7cb65f245b76e1e6aacaa23e")
    add("入口时间","三种分支的本机冷进程","B","results/cold.csv",9,"三次串行，限定 records 边界","不外推到全矩阵","candidate")
    for k,title,src,action in [
        ("C1","有序搜索效率及联选收益","synthesis/ablation.csv, release/factor_controls.csv","heavy_3、heavy_8 仅替换下界，four_mix_8、ratio6_new 仅关闭联选"),
        ("C2","潜力提名收益","release/factor_controls.csv#NoPotential","D1_25、ratio6_new、four_mix_8、PLMI 只按实测整机能耗提名"),
        ("C3","负载折减收益","design_basis/factors.csv#SlackFull","C2 同组，保留潜力项，只取消负载折减"),
        ("C4","全流热感知调频收益","release/factor_controls.csv#NoDVFS","沿用 6 个受控工况，比较构造最优与调频最优，单独去温敏代价"),
        ("C5","检查预算取舍","confirmation/check384_regression.csv","PLLI、heavy_8、four_mix_8、H1_25 各做 384 和 1536，保留其余上限"),
        ("C6","新版相对求解速度","confirmation/timing_summary.csv","仅需声称相对加速时，同机同批 Base 和独立 Core，三分支各三次交错冷进程"),
        ("C7","全种子失败时的恢复贡献","release/factor_controls.csv#NoRecovery","PHLI@48.32、PHHI@49.6、PHHI@49.55、alternate_8@52.9 只关闭恢复"),
        ("C8","新认证器下的基线原生搜索结论","results/missing_baseline_plans.csv","先取回相应时序，仅缺失者按原配置补跑，若主张内部认证一致再逐候选复核")]:
        add(k,title,"C",src,"","仅当论文主张新版机制的净贡献或原生同口径结果时需要。尚未执行",action,"proposed")
    write(ROOT/"experiment_review.csv",result)
    figs=[]
    for r in rows(REF/"freeze/figure_sources.csv"):
        name=Path(r["figure"]).stem
        new={"conditions":"results/temperature.csv + migration.csv","baselines":"results/baseline_summary.csv + results/adaptation_summary.csv",
             "timing":"results/cold.csv"}.get(name,"")
        figs.append(dict(r,candidate_source=new if r["scope"]=="frozen" else "",
             decision="分批展示，原图保留历史标签" if name=="timing" else "更新数据及口径" if new else "保留历史设计版本"))
    write(OUT/"figure_review.csv",figs)
    print("review",collections.Counter(r["category"] for r in result))


def chart(name,title,labels,series,unit,maxval,step,fmt,description):
    width=724
    h=91+len(labels)*34
    left=180;right=634;bottom=h-43
    g=lambda x:left+(right-left)*x/maxval
    svg=[f'<svg xmlns="http://www.w3.org/2000/svg" role="img" width="{width}" height="{h}" viewBox="0 0 {width} {h}">',
         f'<title>{title}</title><desc>{description}</desc>',
         '<rect width="100%" height="100%" fill="white"/>',
         '<g font-family="Times New Roman, SimSun, serif" font-size="15" fill="#162b3c">']
    def txt(x,y,s,anchor="start"):
        svg.append(f'<text x="{x:.2f}" y="{y}" text-anchor="{anchor}">{html.escape(str(s))}</text>')
    def line(x,y,x1,y1,col,w=1):
        svg.append(f'<path d="M{x:.3f} {y}L{x1:.3f} {y1}" stroke="{col}" stroke-width="{w}" />')
    for i in range(round(maxval/step)+1):
        x=g(i*step)
        line(x,10,x,bottom,"#d3dbe0");txt(x,bottom+17,f"{i*step:g}","middle")
    line(left,bottom,right,bottom,"#273641")
    txt((left+right)/2,bottom+37,unit,"middle")
    for k,label in enumerate(labels):
        val=series[k]
        y=31+k*34
        txt(left-12,y+5,label,"end")
        if isinstance(val,tuple):
            val,low,high=val
            line(g(low),y,g(high),y,"#274d68",2)
            for x in (g(low),g(high)):line(x,y-6,x,y+6,"#274d68",1.5)
        else:
            line(left,y,g(val),y,"#547c94",4)
        assert 0<=val<=maxval
        svg.append(f'<circle cx="{g(val):.3f}" cy="{y}" r="4.8" fill="#963c19"/>')
        txt(706,y+5,format(val,fmt),"end")
    svg+=["</g>","</svg>"]
    file=OUT/(name+".svg")
    file.write_text("\n".join(svg)+"\n","utf8",newline="\n")
    ET.parse(file)

def figures():
    b=rows(OUT/"temperature.csv")
    a=[r for r in b if r["panel"]!="controlled" and float(r["margin_C"])<.1]
    chart("margin","认证余量最小的登记工况",[r["tag"] for r in a],
          [float(r["margin_C"]) for r in a],"温限与 Core 连续上界之差（℃）",.1,.02,".5f","109 项登记中余量小于 0.1 ℃ 的全部安全工况，按余量排序。")
    a=sorted((r for r in b if r["panel"]!="controlled"),key=lambda r:-float(r["delta_C"]))[:8]
    chart("width","认证上界增量最大的八个登记工况",[r["tag"] for r in a],
          [float(r["delta_C"]) for r in a],"Core 上界减原上界（℃）",7,1,".4f","同一最终排程。差值仅表示认证保守程度的变化。")
    t=rows(OUT/"cold.csv")
    chart("cold","Core 独立入口串行计时（Linux）",[r["tag"] for r in t],
          [tuple(float(r[k]) for k in ("median_s","min_s","max_s")) for r in t],"求解时间（s）",20,4,".3f","点表示中位数，线段表示三个冷进程的最小值和最大值。")
    a=rows(OUT/"adaptation_summary.csv")
    chart("common","独立适配共同样本",["Zhou","Li","CAuWS","Niknafs"],
          [float(r["common_mean_pct"]) for r in a],"共同安全工况上平均配对节能率（%）",20,4,".3f","所有方法共同交付的 59 个工况，分母为各适配方法的整机能耗。")

if __name__=="__main__":
    review()
    figures()
