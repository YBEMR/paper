"""Bilingual figures from the archived screen, certificates, and paired runs."""
from collections import defaultdict
from statistics import median
import numpy as np
import matplotlib.pyplot as plt
from matplotlib import font_manager
from matplotlib.colors import ListedColormap
from matplotlib.patches import Patch

from data_boundary import OUT,R,read

NAMES=("01_operating_regions","02_budget_width","03_proxy_deviation","04_long_thermal",
       "05_sensitivity","06_witness_trace","07_DLA_permission")
DEST=OUT/"figures"
BLUE,ORANGE,GREEN,PURPLE="#3B6282","#B16A42","#388374","#815E9F"
COLORS=("#A8C8DD","#F0B271","#CEB5D4","#D3D3D3")

def trans(zh,c,e):
    return c if zh else e

def init(zh):
    avail={x.name for x in font_manager.fontManager.ttflist}
    cjk=next((x for x in ("Microsoft YaHei","SimSun","Noto Sans CJK SC","SimHei") if x in avail),None)
    if zh and not cjk:
        raise RuntimeError("A local CJK font is required to render these figures")
    serif="Times New Roman" if "Times New Roman" in avail else "DejaVu Serif"
    plt.rcParams.update({"font.family":[serif,cjk] if zh else [serif],"axes.spines.top":False,
        "axes.spines.right":False,"axes.unicode_minus":False,"font.size":10,"svg.fonttype":"path"})

def write(fig,k,zh):
    name=NAMES[k]+("_zh" if zh else "_en")
    for kind in ("png","svg"):
        path=DEST/(name+"."+kind)
        fig.savefig(path,dpi=300,bbox_inches="tight",pad_inches=.08)
        if kind=="svg":
            lines=path.read_text(encoding="utf8").splitlines()
            path.write_text("\n".join(l.rstrip() for l in lines)+"\n",encoding="utf8",newline="\n")
    plt.close(fig)

def region(screen,exact,zh):
    g=R["grid"]
    fig,axes=plt.subplots(1,5,figsize=(10.7,3),sharey=True,layout="constrained")
    rows=[r for r in screen if (r["route"],r["permission"],r["ambient_C"],r["limit_C"],r["stratum"],r["inlet"])==
          ("open","joint","50","80","C2_electrical","history60")]
    m={(float(r["external_K_W"]),float(r["dla_K_W"]),float(r["local_fraction"])):r["state"] for r in rows}
    exact=[r for r in exact if (r["route"],r["permission"],r["ambient_C"],r["limit_C"],r["stratum"],r["inlet"])==
          ("open","joint","50","80","C2_electrical","history60")]
    for ax,e in zip(axes,g["external_K_W"]):
        value=[["I II III U".split().index(m[(e,t,f)]) for t in g["dla_K_W"]] for f in g["local_chip_fraction"]]
        ax.imshow(value,origin="lower",aspect="auto",vmin=-.5,vmax=3.5,cmap=ListedColormap(COLORS),interpolation="nearest")
        subset=[r for r in exact if float(r["external_K_W"])==e]
        ax.scatter([g["dla_K_W"].index(float(r["dla_K_W"])) for r in subset],
                   [g["local_chip_fraction"].index(float(r["local_fraction"])) for r in subset],
                   s=8,color="#242424",marker="o",label=trans(zh,"连续判定点","Event certificates"))
        ax.set_xticks([0,2,4,6,8,10],[f"{g['dla_K_W'][i]:g}" for i in [0,2,4,6,8,10]],fontsize=8)
        ax.set_yticks(range(6),[str(round(f*100)) for f in g["local_chip_fraction"]])
        ax.set_title(f"{e:g} K/W")
    axes[0].set_ylabel(trans(zh,"DLA 邻近芯片背景比例（%）","Die background near DLA (%)"))
    fig.supxlabel(trans(zh,"DLA 热源转移响应（K/W）","DLA heat-transfer response (K/W)"),fontsize=10)
    labels=trans(zh,("Ⅰ 最低能耗安全","Ⅱ 有安全替代","Ⅲ 池内无安全候选","未决"),
                   ("I Energy minimum safe","II Safe substitute","III None safe in pool","Unresolved"))
    patch=[Patch(color=c,label=s) for c,s in zip(COLORS,labels)]
    fig.legend(patch+axes[-1].get_legend_handles_labels()[0],list(labels)+axes[-1].get_legend_handles_labels()[1],
               loc="outside upper center",ncols=5,frameon=False,fontsize=8)
    write(fig,0,zh)

def width(screen,exact,zh):
    fig,ax=plt.subplots(figsize=(5.6,3.2),layout="constrained")
    ids=(("open","joint",BLUE),("open","fixed",ORANGE),("compatible","joint",GREEN))
    for route,p,color in ids:
        tag=trans(zh,("兼容" if route=="compatible" else "开放")+("、联合调频" if p=="joint" else "、DLA 固定"),
                   ("Compatible" if route=="compatible" else "Open")+(", joint DVFS" if p=="joint" else ", fixed DLA"))
        v=[max((float(r["width_C"]) for r in exact if r["limit_C"]=="80" and r["route"]==route and
               r["permission"]==p and float(r["external_K_W"])==e and r["width_C"]),default=np.nan)
               for e in R["grid"]["external_K_W"]]
        ax.plot(R["grid"]["external_K_W"],v,marker="o",label=tag,c=color)
    ax.set(xlabel=trans(zh,"外部热阻（K/W）","External thermal resistance (K/W)"),
           ylabel=trans(zh,"连续区间最大宽度（°C）","Maximum certified interval (°C)"))
    ax.grid(axis="y",alpha=.3)
    ax.legend(frameon=False,fontsize=8)
    write(fig,1,zh)

def proxy(exact,physics,zh):
    fig,ax=plt.subplots(figsize=(5.6,3.2),layout="constrained")
    p={a["model"]:a for a in physics}
    for state,col in (("I",BLUE),("II",ORANGE),("III",PURPLE),("U",GREEN)):
        z=[r for r in exact if r["limit_C"]=="80" and r["state"]==state and r["width_C"]]
        if z:
            ax.scatter([float(p[r["model"]]["top_absolute_deviation"]) for r in z],
                 [float(r["width_C"]) for r in z],label=state,c=col,s=25,alpha=.62)
    ax.set(xlabel=trans(zh,"结至壳峰值代理的绝对偏差（K/W）","Absolute junction-to-case proxy deviation (K/W)"),
           ylabel=trans(zh,"有效温限区间宽度（°C）","Certified interval width (°C)"))
    ax.legend(frameon=False,ncols=3)
    write(fig,2,zh)

def long_fig(exact,evol,zh):
    fig,axs=plt.subplots(1,2,figsize=(8.0,3.15),layout="constrained")
    r=[a for a in exact if (a["topology"],a["flow"],a["duration_s"],a["ambient_C"],a["inlet"],a["limit_C"],a["pair"],a["external_K_W"])==
       ("composite","constant_90","300","50","history60","80","MobileNet-SSD","2.2")][0]
    for i,k in enumerate((.6,1.4,2.2)):
        z=sorted([a for a in evol if a["candidate"]==r["minimum"] and a["topology"]=="composite" and float(a["sink_K_W"])==k],
                key=lambda a:float(a["at_s"]))
        axs[0].plot([float(a["at_s"]) for a in z],
           [max(float(a[x]) for x in ("cpu_C","gpu_C","dla_C")) for a in z],c=(BLUE,ORANGE,GREEN)[i],label=f"{k:g} K/W")
    axs[0].set_xlabel(trans(zh,"执行时间（s）","Execution time (s)"))
    axs[0].legend(frameon=False,fontsize=8)
    for i,p in enumerate(R["long"]["pairs"]):
        group=[a for a in exact if (a["pair"],a["flow"],a["ambient_C"],a["inlet"],a["limit_C"],a["external_K_W"])==
               (p,"constant_90","50","history60","80","2.2")]
        xy=[(t,max(float(a["minimum_hot_hi_C"]) for a in group if int(a["duration_s"])==t)) for t in R["long"]["durations_s"]]
        axs[1].plot(*zip(*xy),label=p,c=(BLUE,ORANGE,GREEN)[i],marker="o")
    axs[1].set_xlabel(trans(zh,"持续负载时长（s）","Sustained load duration (s)"))
    axs[1].legend(frameon=False,fontsize=8)
    for ax in axs:
        ax.axhline(80,ls=":",c="#555555",lw=1.)
    axs[0].set_ylabel(trans(zh,"最高节点瞬时温度（°C）","Instantaneous hotspot (°C)"))
    axs[1].set_ylabel(trans(zh,"计算节点峰温（°C）","Peak compute-node temperature (°C)"))
    write(fig,3,zh)

def sensitive(rob,zh):
    fig,axes=plt.subplots(1,3,figsize=(8.4,3.2),sharey=True,layout="constrained")
    names=("DLA_response","local_background","external_thermal")
    labels=trans(zh,("DLA 响应","局部背景","外部热阻"),("DLA response","Local background","External resistance"))
    for ax,name,label in zip(axes,names,labels):
        for h,anchor in enumerate(("C2","nearest_proxy")):
            ys=[r for r in rob if r["anchor"]==anchor and r["factor"] in (name,"reference")
                 and r["limit_C"]=="80" and r["inlet"]=="history60"]
            for r in ys:
                if not r["budget_from_C"] or not r["budget_to_C"]:
                    continue
                x=float(r["relative"])*100+(-.6 if h==0 else .6)
                lo,hi=float(r["budget_from_C"]),float(r["budget_to_C"])
                if hi>=lo:
                    ax.vlines(x,lo,hi,color=(BLUE,ORANGE)[h],linewidth=1.5)
                ax.scatter(x,(hi if hi<lo else lo),s=19,c=(BLUE,ORANGE)[h],
                           marker="x" if r["state"]!="II" else "o")
        ax.axhline(80,ls=":",c="#555555",lw=1.)
        ax.set_title(label)
        ax.set_xticks((-10,-5,0,5,10))
    handles=[Patch(color=BLUE,label="C2"),Patch(color=ORANGE,label=trans(zh,"最小代理偏差见证","Nearest-proxy witness"))]
    fig.legend(handles=handles,loc="outside upper center",ncols=2,frameon=False,fontsize=8)
    fig.supxlabel(trans(zh,"相对扰动（%）","Relative perturbation (%)"),fontsize=10)
    axes[0].set_ylabel(trans(zh,"有效温限区间（°C）","Effective budget interval (°C)"))
    write(fig,4,zh)

def trace(zh):
    data=read(OUT/"C2_beam_trace.csv")
    fig,ax=plt.subplots(figsize=(6.1,2.6),layout="constrained")
    units=[[(0 if r["arrived"]=="False" else 2 if r["retained"]=="True" else 1) for r in data if r["repeat"]==str(i)]
           for i in (1,2,3)]
    fixed=read(OUT/"C2_binding_trace.csv")
    units.append([(0 if r["arrived"]=="False" else 2 if r["retained"]=="True" else 1) for r in fixed])
    cols=["#D7D7D7",ORANGE,BLUE]
    ax.imshow(units,cmap=ListedColormap(cols),aspect="auto",interpolation="nearest",vmin=-.5,vmax=2.5)
    ax.set_xticks(range(16),range(1,17))
    ax.set_yticks(range(4),[1,2,3,trans(zh,"修正","Corrected")])
    ax.set(xlabel=trans(zh,"一秒规划窗口","One-second planning window"),
           ylabel=trans(zh,"重复编号","Replicate"))
    labels=trans(zh,("前缀未到达","首次淘汰","前缀保留"),("Prefix absent","First pruning","Prefix retained"))
    fig.legend(handles=[Patch(color=c,label=l) for c,l in zip(cols,labels)],
               loc="outside upper center",frameon=False,ncols=3)
    write(fig,5,zh)

def permission(zh):
    a=read(OUT/"algorithm_summary.csv")
    a=[r for r in a if r["model_kind"]=="C2"]
    repaired=read(OUT/"binding_diagnostic_runs.csv")
    repaired=[r for r in repaired if r["case"] in ("A2","A3","A4","A5")]
    fig,axs=plt.subplots(1,3,figsize=(9.6,3.1),layout="constrained")
    groups=[(f,p) for f in ("constant_78","load_78_40") for p in ("fixed","joint")]
    labels=trans(zh,("重载\n固定","重载\n联合","重到轻\n固定","重到轻\n联合"),
                   ("Heavy\nFixed","Heavy\nJoint","Heavy-light\nFixed","Heavy-light\nJoint"))
    for i,arm in enumerate(("full","no_search_guide","ordinary_dp")):
        rows={(r["flow"],r["permission"]):r for r in a if r["arm"]==arm}
        coords=np.arange(len(groups))+.21*(i-1)
        counts=[int(rows[k]["safe"]) if k in rows else 0 for k in groups]
        c=(BLUE,ORANGE,GREEN)[i]
        label=trans(zh,("完整","取消热搜索","普通调频 DP"),("Full","No thermal search","Ordinary DP"))[i]
        axs[0].bar(coords,counts,width=.19,color=c,label=label)
        for x,z in zip(coords,counts):
            axs[0].text(x,z+.05,f"{z}/3",ha="center",fontsize=7)
        axs[1].scatter(coords,[float(rows[k]["median_J"]) if k in rows and rows[k]["median_J"] else np.nan
                       for k in groups],s=22,color=c,marker=("o","s","^")[i])
        if i<2:
            rr={(r["flow"],r["permission"]):r for r in repaired if r["arm"]==arm}
            axs[2].scatter(coords,[float(rr[k]["energy_J"]) if k in rr and rr[k]["energy_J"] else np.nan
                           for k in groups],s=22,color=c,marker=("o","s")[i])
    axs[0].set(ylim=(0,3.4),yticks=[0,1,2,3],title=trans(zh,"冻结适配安全交付次数","Frozen adapter safe deliveries"))
    axs[1].set_title(trans(zh,"冻结适配能耗中位数（J）","Frozen median safe energy (J)"))
    axs[2].set_title(trans(zh,"字段修正单次能耗（J）","Corrected single-run energy (J)"))
    for ax in axs:
        ax.set_xticks(range(len(groups)),labels)
    handles,labels=axs[0].get_legend_handles_labels()
    fig.legend(handles,labels,loc="outside upper center",ncols=3,frameon=False)
    write(fig,6,zh)

def main(preview=False):
    DEST.mkdir(exist_ok=True)
    screen=read(OUT/"region_screen.csv.gz")
    exact=read(OUT/"region_exact.csv.gz")
    phy=read(OUT/"physics.csv")
    lt=read(OUT/"long_exact.csv.gz")
    evo=read(OUT/"long_evolution.csv.gz")
    robust=read(OUT/"robustness.csv.gz")
    for zh in (True,False):
        init(zh)
        region(screen,exact,zh)
        width(screen,exact,zh)
        proxy(exact,phy,zh)
        long_fig(lt,evo,zh)
        sensitive(robust,zh)
        trace(zh)
        if not preview:
            permission(zh)

if __name__=="__main__":
    import sys
    main("--preview" in sys.argv)
