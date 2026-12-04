"""Bilingual research figures using only archived experiment values."""
from collections import defaultdict
import json
from statistics import median

import matplotlib.pyplot as plt
from matplotlib import font_manager
import numpy as np

from io_heat import OUT,R,read

destination=OUT/"figures"
palette=("#335F87","#AD643F","#488678","#856C97")
FIGS=(("01_mapping","设备配额选择","Device mapping"),
      ("02_background","背景热源与空闲温度","Background heat and idle temperatures"),
      ("03_response","非对称转移热响应","Asymmetric transfer response"),
      ("04_window","DLA 聚热与有效温限","DLA localization and effective limits"),
      ("05_task_power","活动能耗与整机能耗交叉","Activity and SOM energy crossovers"),
      ("06_tradeoff","认证能耗与连续峰温","Certified energy and peak temperatures"),
      ("07_algorithm","机制对照与可靠交付","Mechanism comparison and safe delivery"))

def words(zh,z,e):
    return z if zh else e

def ui(zh):
    families={f.name for f in font_manager.fontManager.ttflist}
    serif="Times New Roman" if "Times New Roman" in families else "DejaVu Serif"
    chinese=next((f for f in ("Microsoft YaHei","SimSun","Noto Sans CJK SC","SimHei") if f in families),None)
    if zh and not chinese:
        raise RuntimeError("A locally installed CJK font is needed for the requested Chinese figures")
    plt.rcParams.update({"font.family":[serif,chinese] if zh else [serif],
          "font.size":10,"axes.spines.top":False,"axes.spines.right":False,
          "axes.unicode_minus":False,"svg.fonttype":"path","figure.facecolor":"white"})

def emit(fig,n,zh):
    key=FIGS[n][0]+("_zh" if zh else "_en")
    for fmt in ("png","svg"):
        path=destination/(key+"."+fmt)
        fig.savefig(path,dpi=300,bbox_inches="tight",pad_inches=.08)
        if fmt=="svg":
            raw=path.read_text(encoding="utf8").splitlines()
            path.write_text("\n".join(line.rstrip() for line in raw)+"\n",encoding="utf8",newline="\n")
    plt.close(fig)

def mapping(rows,metadata,zh):
    groups=defaultdict(dict)
    for r in rows:
        if (r["pool"],r["s"],r["ambient_C"],r["entry"],r["limit_C"])!=("common","16","50","cold","80"):
            continue
        if r["setting"] not in ("symmetric","old_aligned"):
            continue
        rct=metadata[r["energy_id"]]
        totals=json.loads(rct["phases"])
        seq=json.loads(r["min_action"])
        jobs=sum(sum(rates)*seconds for rates,seconds in totals)
        fraction=sum(sum(a[2:])*seconds for a,(_,seconds) in zip(seq,totals))/jobs
        groups[r["pair"],r["permission"],r["flow"]][r["setting"]]=fraction
    fig,ax=plt.subplots(figsize=(4.9,3.7),layout="constrained")
    for i,name in enumerate(R["pairs"]):
        v=[g for key,g in groups.items() if key[0]==name and len(g)==2]
        ax.scatter([g["old_aligned"] for g in v],[g["symmetric"] for g in v],s=25,c=palette[i],
                   marker=("o","s","^")[i],alpha=.8,label=name)
    ax.plot([0,1],[0,1],":",color="#444444",linewidth=1.)
    ax.set(xlim=(0,1),ylim=(0,1),xlabel=words(zh,"旧画像 DLA 任务比例","DLA task share, old profile"),
           ylabel=words(zh,"新画像 DLA 任务比例","DLA task share, estimator profile"))
    ax.legend(frameon=False,loc="lower right")
    emit(fig,0,zh)

def background(zh):
    a=read(OUT/"background_idle.csv")
    names=("chip0","original","chip1","cpu0.5","gpu0.5","dla0.5","mixed")
    labels=words(zh,("全 PCB","原布局","全芯片","CPU 邻近","GPU 邻近","DLA 邻近","混合"),
                ("PCB","Original","Die","Near CPU","Near GPU","Near DLA","Mixed"))
    fig,ax=plt.subplots(1,2,figsize=(7.0,3.4),sharey=True,layout="constrained")
    for j,model in enumerate(("dla_local","dla8_t0.55")):
        points={x["background"]:x for x in a if (x["model"],x["ambient_C"],x["permission"])==(model,"50","joint")}
        for i,d in enumerate(("CPU","GPU","DLA")):
            ax[j].scatter(np.arange(len(names))+.13*(i-1),[float(points[n][d+"_C"]) for n in names],
                       marker=("o","s","^")[i],s=27,color=palette[i],label=d)
        ax[j].set_xticks(range(len(names)),labels,rotation=32,ha="right")
        ax[j].set_title(words(zh,"DLA 聚热兼容" if j==0 else "开放 8 K/W",
                                   "Compatible DLA model" if j==0 else "Open 8 K/W model"))
        ax[j].grid(axis="y",color="#d8d8d8",linewidth=.6)
    ax[0].set_ylabel(words(zh,"空闲平衡温度（°C）","Idle equilibrium temperature (°C)"))
    ax[1].legend(frameon=False)
    emit(fig,1,zh)

def response(zh):
    d={r["model"]:r for r in read(OUT/"physical.csv")}
    names=R["base_networks"]
    labels=words(zh,("对称兼容","综合兼容","DLA 兼容","开放 GPU","开放 DLA","开放对称"),
                    ("Symmetric","Composite","DLA-compatible","Open GPU","Open DLA","Open symmetric"))
    fig,ax=plt.subplots(figsize=(5.8,3.3),layout="constrained")
    y=np.arange(len(names))
    for j,dev in enumerate(("gpu","dla")):
        ax.barh(y+(-.17 if j==0 else .17),[float(d[n][dev+"_transfer"]) for n in names],
                height=.32,color=palette[j],label=dev.upper())
    ax.set_yticks(y,labels)
    ax.invert_yaxis()
    ax.set_xlabel(words(zh,"等功率转移响应（K/W）","Equal-power transfer response (K/W)"))
    ax.legend(frameon=False)
    emit(fig,2,zh)

def windows(rows,zh):
    refs=[x for x in rows if (x["pair"],x["flow"],x["permission"],x["s"],x["entry"],x["ambient_C"],x["pool"],x["limit_C"])==
          ("ResNet34-SSD","load_40_78","joint","16","history60","50","common","80")]
    d={r["setting"]:r for r in refs}
    fig,ax=plt.subplots(figsize=(5.5,3.5),layout="constrained")
    for x in R["transfer_K_W"]:
        p=d[f"dla{x:g}_t0.55"]
        a,b=float(p["cool_C"]),float(p["min_hot_C"])
        ax.plot([x,x],[a,b],color=palette[0],linewidth=2.4)
        ax.scatter([x],[a],marker="o",facecolors="white",edgecolors=palette[0],zorder=3)
        ax.scatter([x],[b],marker="s",color=palette[0],zorder=3)
        n=f"dla{x:g}_t0.55_all"
        if n in d:
            q=d[n]
            u,v=float(q["cool_C"]),float(q["min_hot_C"])
            ax.plot([x+.12,x+.12],[u,v],color=palette[1],linewidth=2.4)
            ax.scatter([x+.12],[u],marker="o",facecolors="white",edgecolors=palette[1],zorder=3)
            ax.scatter([x+.12],[v],marker="s",color=palette[1],zorder=3)
    ax.plot([],[],color=palette[0],label=words(zh,"单因素","DLA only"))
    ax.plot([],[],color=palette[1],label=words(zh,"联合变化","Combined"))
    ax.plot([],[],marker="o",linestyle="",color="#222222",markerfacecolor="white",
            label=words(zh,"最低峰温","Coolest"))
    ax.plot([],[],marker="s",linestyle="",color="#222222",label=words(zh,"最低能耗","Lowest energy"))
    ax.axhline(80,ls=":",c="#555555",linewidth=1)
    ax.set(xlabel=words(zh,"DLA 转移响应（K/W）","DLA transfer response (K/W)"),
           ylabel=words(zh,"峰温（°C）","Peak temperature (°C)"))
    ax.legend(frameon=False,ncols=2,loc="upper left")
    emit(fig,3,zh)

def gamma(zh):
    a=read(OUT/"task_activity_crossovers.csv.gz")
    names=["ResNet50","UNet","ResNet34-SSD","MobileNet-SSD","MobileNetV2"]
    tests=("equal","supported_split","Ad_1.5","Bg_0.5")
    labels=words(zh,("统一活动","档位支持","A 类 DLA ×1.5","B 类 GPU ×0.5"),
                       ("Equal","Category-backed","A on DLA ×1.5","B on GPU ×0.5"))
    fig,ax=plt.subplots(1,2,figsize=(7.4,3.0),layout="constrained")
    for j,field in enumerate(("DLA_GPU_active","DLA_GPU_som")):
        points={}
        for r in a:
            if (r["gpu_MHz"],r["dla_MHz"])==("765","614.4") and (r["task"]!="ResNet50" or r["pair"]=="UNet"):
                points[r["gamma"],r["task"]]=float(r[field])
        y=np.arange(len(names))
        for k,g in enumerate(tests):
            ax[j].scatter([points[g,n] for n in names],y+.12*(k-1.5),s=24,color=palette[k],
                          marker=("o","s","^","D")[k],label=labels[k])
        ax[j].set_yticks(y,names if j==0 else [""]*len(names))
        ax[j].invert_yaxis()
        ax[j].axvline(1,color="#555555",ls=":",linewidth=1)
        ax[j].set_xlabel(words(zh,"DLA/GPU 活动能耗比" if j==0 else "DLA/GPU 整机能耗比",
                                  "DLA/GPU activity energy" if j==0 else "DLA/GPU SOM energy"))
    ax[1].legend(frameon=False,loc="best",fontsize=8)
    emit(fig,4,zh)

def tradeoff(rows,certs,selection,zh):
    combo=[r for r in selection if r["selected_family"]=="combined"]
    if combo:
        sel=combo[0]
    else:
        sel=max((r for r in rows if r["family"]=="combined" and r["pool"]=="common"
                 and r["entry"]=="history60" and r["s"]=="16"),key=lambda r:float(r["window_C"]))
    keys=("pair","flow","permission","ambient_C","s")
    data=[r for r in certs if all(r[k]==sel[k] for k in keys) and r["entry"]==sel["entry"] and
          r["common"]=="True" and r["setting"] in ("symmetric",sel["setting"])]
    fig,ax=plt.subplots(figsize=(5.2,3.5),layout="constrained")
    for j,name in enumerate(("symmetric",sel["setting"])):
        subset=[r for r in data if r["setting"]==name]
        label=words(zh,"对称参考" if j==0 else "联合变化","Symmetric reference" if j==0 else "Combined changes")
        ax.scatter([float(r["energy_J"]) for r in subset],[float(r["hot_hi_C"]) for r in subset],
                   s=21,c=palette[j],alpha=.78,marker=("o","s")[j],label=label)
    ax.axhline(int(sel["limit_C"]),color="#555555",ls=":",linewidth=1)
    ax.set(xlabel=words(zh,"完整能耗（J）","Full energy (J)"),
           ylabel=words(zh,"连续峰温上界（°C）","Certified peak bound (°C)"))
    ax.legend(frameon=False)
    emit(fig,5,zh)

def algorithms(zh):
    d=read(OUT/"algorithm_runs.csv")
    cases=sorted({r["case"] for r in d})
    arms=("full","no_search_guide","ordinary_dp")
    labels=words(zh,("完整适配","取消热搜索","普通调频 DP"),("Full","No thermal search","Ordinary DP"))
    fig,ax=plt.subplots(1,3,figsize=(7.8,3.1),layout="constrained")
    x=np.arange(len(cases))
    for j,arm in enumerate(arms):
        buckets=[[r for r in d if r["case"]==c and r["arm"]==arm] for c in cases]
        cov=[sum(r["safe"]=="True" for r in rr) for rr in buckets]
        z=x+.24*(j-1)
        ax[0].bar(z,cov,width=.21,color=palette[j],label=labels[j])
        for a,b,rr in zip(z,cov,buckets):
            ax[0].text(a,b+.05,f"{b}/{len(rr)}",ha="center",va="bottom",fontsize=8)
        time=[median([float(r["first_s"]) for r in rr if r["safe"]=="True"]) if c else np.nan
              for rr,c in zip(buckets,cov)]
        energy=[median([float(r["energy_J"]) for r in rr if r["safe"]=="True"]) if c else np.nan
              for rr,c in zip(buckets,cov)]
        ax[1].scatter(z,time,color=palette[j],marker=("o","s","^")[j],s=22)
        ax[2].scatter(z,energy,color=palette[j],marker=("o","s","^")[j],s=22)
    ax[0].set(ylim=(0,3.4),yticks=[0,1,2,3],title=words(zh,"安全交付次数","Safe deliveries"))
    ax[1].set_title(words(zh,"首个安全解中位时间（s）","Median first safe delivery (s)"))
    ax[2].set_title(words(zh,"完整能耗中位数（J）","Median full energy (J)"))
    for axis in ax:
        axis.set_xticks(x,cases)
    handles,_=ax[0].get_legend_handles_labels()
    fig.legend(handles,labels,frameon=False,loc="outside upper center",ncols=3,fontsize=9)
    emit(fig,6,zh)

def run():
    destination.mkdir(exist_ok=True)
    ranks=read(OUT/"rankings.csv.gz")
    metadata={r["id"]:r for r in read(OUT/"new_candidates.csv.gz")}
    certs=read(OUT/"certificates.csv.gz")
    cases=json.loads((OUT/"algorithm_selection.json").read_text(encoding="utf8"))["cases"]
    for zh in (True,False):
        ui(zh)
        mapping(ranks,metadata,zh)
        background(zh)
        response(zh)
        windows(ranks,zh)
        gamma(zh)
        tradeoff(ranks,certs,cases,zh)
        algorithms(zh)

if __name__=="__main__":
    run()
