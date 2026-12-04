"""Bilingual scientific figures from verified paired trials and witness traces."""
from statistics import median
import json
import matplotlib.pyplot as plt
from matplotlib import font_manager, ticker
from nx_trial import OUT, read

BLUE, GREEN, ORANGE = "#355D80", "#478477", "#A75A31"
CASES=("A1","L1","L2","A2","A3","A4","A5")
ARMS=("full","no_search_guide","ordinary_dp")
LIMITS=(80,79.9,79.5,79,78)
DEST=OUT/"figures"

def labels(zh, c, e):
    return c if zh else e

def theme(zh):
    fonts={f.name for f in font_manager.fontManager.ttflist}
    cn=next((name for name in ("SimSun","Noto Serif CJK SC","Microsoft YaHei") if name in fonts),None)
    if zh and cn is None:
        raise RuntimeError("A CJK font is required")
    en="Times New Roman" if "Times New Roman" in fonts else "DejaVu Serif"
    plt.rcParams.update({"font.family":[en,cn] if zh else [en],"axes.unicode_minus":False,
        "font.size":10,"axes.spines.top":False,"axes.spines.right":False,
        "pdf.fonttype":42,"svg.fonttype":"path","svg.hashsalt":"nx-correctness"})

def save(fig,name,zh):
    tag="zh" if zh else "en"
    for ext in ("pdf","png","svg"):
        file=DEST/f"{name}_{tag}.{ext}"
        metadata={"CreationDate":None,"ModDate":None} if ext=="pdf" else ({"Date":None} if ext=="svg" else {})
        fig.savefig(file,dpi=300,bbox_inches="tight",pad_inches=.08,metadata=metadata)
        if ext=="svg":
            svg=file.read_text(encoding="utf8").splitlines()
            file.write_text("\n".join(line.rstrip() for line in svg)+"\n",encoding="utf8",newline="\n")
    plt.close(fig)

def efficacy(zh):
    paired=read(OUT/"paired_effects.csv")
    fig,ax=plt.subplots(figsize=(7.2,3.1),layout="constrained")
    for i,case in enumerate(CASES):
        rr=[r for r in paired if r["case"]==case and float(r["limit_C"])==80]
        for k,(col,marker,offset,caption) in enumerate((
            (BLUE,"o",-.15,labels(zh,"相对取消热搜索","vs. no thermal guidance")),
            (GREEN,"s",.15,labels(zh,"相对普通频率 DP","vs. ordinary frequency DP")))):
            field=("full_vs_no_search_saved_pct","full_vs_ordinary_saved_pct")[k]
            data=[float(r[field]) for r in rr if r[field]]
            if data:
                lo,mid,hi=min(data),median(data),max(data)
                ax.errorbar(i+offset,mid,yerr=[[mid-lo],[hi-mid]],fmt=marker,color=col,capsize=3,label=caption if i==0 else None)
    ax.axhline(0,color=".35",linewidth=.8)
    names=labels(zh,("兼容固定","轻→重固定","轻→重联合","持续固定","持续联合","重→轻固定","重→轻联合"),
                     ("Control\nFixed","Light→heavy\nFixed","Light→heavy\nJoint","Sustained\nFixed","Sustained\nJoint",
                      "Heavy→light\nFixed","Heavy→light\nJoint"))
    ax.set_xticks(range(len(CASES)),names,fontsize=9)
    ax.set_ylabel(labels(zh,"配对节能率（%）","Paired energy saving (%)"))
    ax.grid(axis="y",alpha=.2)
    h,l=ax.get_legend_handles_labels()
    fig.legend(h,l,loc="outside upper center",ncols=2,frameon=False,fontsize=9)
    save(fig,"01_confirmation_effect",zh)

def margin(zh):
    rr=read(OUT/"algorithm_summary.csv")
    candidates=read(OUT/"margin_candidates.csv")
    fig,axes=plt.subplots(1,2,figsize=(7.3,3.05),sharex=True,layout="constrained")
    legend=labels(zh,("完整与普通 DP（重合）","取消热搜索","候选池安全最小值"),
                     ("Full and ordinary DP (overlap)","No thermal guidance","Safe pool minimum"))
    colors=(BLUE,ORANGE,".4"); style=("-","--",":"); markers=("o","^","D")
    x=range(len(LIMITS))
    for ax,case,cn,en in zip(axes,("L1","A2"),("轻载→重载","持续重载"),("Light→heavy","Sustained load")):
        for limit in LIMITS:
            common=[r["median_energy_J"] for r in rr if r["case"]==case and float(r["limit_C"])==limit
                    and r["arm"] in ("full","ordinary_dp")]
            assert (not common) or (len(common)==2 and common[0]==common[1])
        for i,arm in enumerate(ARMS[:2]):
            by_limit={float(r["limit_C"]):r for r in rr if r["case"]==case and r["arm"]==arm}
            ys=[float(by_limit[t]["median_energy_J"]) if t in by_limit and by_limit[t]["median_energy_J"] else float("nan")
                for t in LIMITS]
            ax.plot(x,ys,linestyle=style[i],marker=markers[i],color=colors[i],label=legend[i],markersize=4)
        pool={float(r["limit_C"]):r for r in candidates if r["case"]==case}
        ys=[float(pool[t]["safe_energy_J"]) if pool[t]["safe_energy_J"] else float("nan") for t in LIMITS]
        ax.plot(x,ys,linestyle=style[2],marker=markers[2],color=colors[2],label=legend[2],markersize=4)
        ax.axvspan(3.72,4.28,color=".9")
        ax.text(4,.035,labels(zh,"历史\n超温","History\nhot"),ha="center",va="bottom",
                transform=ax.get_xaxis_transform(),fontsize=9,color=".25")
        ax.set_title(labels(zh,cn,en),fontsize=10)
        ax.set_xticks(x,[f"{80-t:.1f}" for t in LIMITS])
        ax.grid(axis="y",alpha=.2)
        ax.set_xlim(-.2,4.28)
    axes[0].set_ylabel(labels(zh,"安全能耗中位数（J）","Median safe energy (J)"))
    fig.supxlabel(labels(zh,"预留温度余量档位（°C）","Reserved margin settings (°C)"),fontsize=10)
    h,l=axes[0].get_legend_handles_labels()
    fig.legend(h,l,loc="outside upper center",ncols=3,frameon=False,fontsize=8)
    save(fig,"02_safety_margin",zh)

def trace(zh):
    trace_rows=read(OUT/"C2_trace.csv")
    paths=read(OUT/"C2_path_summary.csv")
    groups=(("archived",True),("archived",False),("rebuilt",True),("rebuilt",False))
    names=list(labels(zh,("原菜单 · 完整","原菜单 · 取消热搜索","重建菜单 · 完整","重建菜单 · 取消热搜索"),
                        ("Original · Full","Original · No guidance","Rebuilt · Full","Rebuilt · No guidance")))
    counts=[]
    for menu,guided in groups:
        match=lambda r:r["menu"]==menu and (r["guided"]=="True")==guided
        trial=[r for r in paths if match(r)]
        n=len(trial)
        survived=[sum(match(r) and int(r["window"])==w and r["retained"]=="True" for r in trace_rows)
                  for w in (1,2)]
        counts.append([(n,n),(survived[0],n),(survived[1],n),
                       (sum(r["nominated_same_mapping"]=="True" for r in trial),
                        sum(bool(r["nominated_same_mapping"]) for r in trial))])
    intervention=json.loads((OUT/"mechanism_diagnostic.json").read_text(encoding="utf8"))
    if intervention.get("intervention")=="beam":
        case=intervention["case"]
        before=[r for r in read(OUT/"persistent_witness_traces.csv")
                if r["case"]==case["case"] and float(r["limit_C"])==case["limit_C"]]
        after=intervention["change"]["new_trace"]
        for rows in (before,after):
            lost=[int(r["first_loss"]) if r["first_loss"] else 17 for r in rows]
            n=len(lost)
            counts.append([(n,n),(sum(x>1 for x in lost),n),(sum(x>2 for x in lost),n),(0,n)])
        names.extend(labels(zh,("较优见证 · 原束","较优见证 · 增宽"),
                            ("Better witness · baseline beam","Better witness · widened beam")))
    fig,ax=plt.subplots(figsize=(6.45,3.05),layout="constrained")
    xlabels=labels(zh,("进入菜单","窗口 1 后保留","窗口 2 后保留","进入提名"),
                      ("In menu","Kept after window 1","Kept after window 2","Nominated"))
    for y,row in enumerate(counts):
        for x,(num,den) in enumerate(row):
            ax.scatter(x,y,marker="o" if num else "x",s=34,color=BLUE if num else ".57")
            ax.annotate(f"{num}/{den}",(x,y),xytext=(8,0),textcoords="offset points",
                        va="center",fontsize=9)
    ax.set_xticks(range(4),xlabels,fontsize=9)
    ax.set_yticks(range(len(names)),names)
    ax.set_xlim(-.3,3.44)
    ax.set_ylim(len(names)-.5,-.5)
    ax.tick_params(length=0)
    ax.grid(axis="y",alpha=.18)
    save(fig,"03_witness_retention",zh)


if __name__=="__main__":
    DEST.mkdir(parents=True,exist_ok=True)
    for zh in (True,False):
        theme(zh)
        efficacy(zh)
        margin(zh)
        trace(zh)
