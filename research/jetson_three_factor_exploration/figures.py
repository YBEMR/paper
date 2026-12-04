"""Make the bilingual release figures from archived measurements."""

from collections import defaultdict
from pathlib import Path
import csv
import gzip
import json

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.font_manager import findfont
import numpy as np

HERE=Path(__file__).resolve().parent
OUT=HERE/"results"
FIG=OUT/"figures"
COLORS=["#24618b","#b34f35","#36816d","#78558d","#ae8334","#60757d"]
ROLES=["nominal","r3","t055","freq","joint","r976"]


def data(pattern):
    rows=[]
    for path in sorted(OUT.glob(pattern)):
        opener=gzip.open if path.suffix==".gz" else open
        with opener(path,"rt",newline="",encoding="utf8") as handle:
            rows.extend(csv.DictReader(handle))
    return rows


def cook(ax,title,x,y):
    ax.set_title(title,loc="left",pad=20,fontsize=12)
    ax.set_xlabel(x)
    if y:
        ax.text(0,1.012,y,transform=ax.transAxes,fontsize=9)
    ax.grid(alpha=.2,color="#a7aeb4",linewidth=.65,axis="y")
    ax.spines[["top","right"]].set_visible(False)
    ax.set_axisbelow(True)


def save(fig,name,lang):
    for ext in ("png","svg"):
        path=FIG/f"{name}_{lang}.{ext}"
        fig.savefig(path,dpi=300,facecolor="white",metadata={"Date":None} if ext=="svg" else None)
        if ext=="svg":
            path.write_text("\n".join(x.rstrip() for x in path.read_text(encoding="utf8").splitlines())+"\n",
                            encoding="utf8",newline="\n")
    plt.close(fig)


def run(lang):
    zh=lang=="zh"
    label=lambda a,b:a if zh else b
    font="SimSun" if zh else "Times New Roman"
    findfont(font,fallback_to_default=False)
    plt.rcParams.update({"font.family":font,"svg.fonttype":"none","axes.unicode_minus":False,
                         "font.size":10,"legend.frameon":False,"figure.constrained_layout.use":True})
    phys=data("physics.csv")
    waves=data("unit_response.csv.gz")
    ref=json.loads((OUT/"reference_scales.json").read_text(encoding="utf8"))
    for idx,dim,target in [(1,"target_r","single_resistance"),(2,"target_half_s","single_time")]:
        select=[r for r in phys if r["mode"]=="maxn" and r["ambient_C"]=="50" and r["f_mhz"]=="408.0"
                and r["source"] in ({"nominal",target} if idx==1 else {target,"archived_small"})
                or (idx==2 and r["mode"]=="maxn" and r["ambient_C"]=="50" and r["f_mhz"]=="408.0"
                    and r["id"] in {"R0.96_T0.033_zero","R0.96_T0.55_zero","R0.96_T1.01_zero"})]
        select.sort(key=lambda r:float(r["gpu_transfer" if idx==1 else "gpu_t50_s"]))
        fig,ax=plt.subplots(figsize=(6.7,3.7))
        for i,m in enumerate(select):
            if idx==1:
                legend=f"{float(m[dim]):.2f} K/W"
            else:
                legend=f"{float(m['gpu_t50_s']):.3f} s"
                if m["source"]=="archived_small":
                    legend+=label("（小热容对照）"," (small-C reference)")
            d=[r for r in waves if r["id"]==m["id"]]
            ax.plot([float(r["time_s"]) for r in d],[float(r["gpu"]) for r in d],
                    label=legend,color=COLORS[i%len(COLORS)],linestyle="--" if i>=len(COLORS) else "-",lw=1.6)
        cook(ax,label("GPU → DLA 热源转移","GPU-to-DLA heat-source transfer") if idx==1
             else label("局部热容与 GPU 瞬态响应","Local capacitance and GPU response"),
             label("时间（秒）","Time (s)"),label("GPU 降温（°C）","GPU cooling (°C)"))
        ax.set_xscale("log")
        ax.set_xticks([.01,.1,1,10],["0.01","0.1","1","10"])
        ax.legend(ncol=2,loc="lower right")
        save(fig,f"0{idx}_transfer" if idx==1 else "02_response_time",lang)
    curves=data("feedback_curves.csv")
    fig,axes=plt.subplots(1,2,figsize=(8.5,3.8),sharey=True)
    T=np.linspace(35,97,101)
    for ax,model in zip(axes,("u008","resnet_mean008")):
        values=[r for r in curves if r["mode"]=="maxn" and r["feedback"]==model]
        for i,r in enumerate(values):
            if model=="u008" and i:
                continue
            legend=label("全部频档","All frequencies") if model=="u008" else f"{float(r['mhz']):.0f} MHz"
            ax.plot(T,float(r["beta_w_k"])*(T-70),label=legend,color=COLORS[i],lw=1.7)
        ax.axvline(70,color="#80858a",ls=":",lw=.9)
        cook(ax,label("统一反馈","Uniform feedback") if model=="u008"
             else label("等均值频档反馈","Frequency-dependent, matched mean"),
             label("GPU 温度（°C）","GPU temperature (°C)"),label("相对 70 °C 的增量（W）","Power change from 70 °C (W)"))
        ax.legend(loc="upper left")
    save(fig,"03_frequency_feedback",lang)
    probes=data("dp_fixtures.csv")
    rows=[r for r in probes if r["beta"] in {"zero","u008","resnet_mean008","resnet_strong"}
          and r.get("ordinary_energy_j") and r.get("thermal_energy_j") and r["fixture"] in {"tight","medium"}]
    fig,axes=plt.subplots(1,2,figsize=(8.8,3.9),sharey=True)
    for ax,(pair,title) in zip(axes,[("frozen",label("原 Orin 任务","Original Orin tasks")),
                                    ("unet_match",label("扩展计算块","Multi-inference blocks"))]):
        for j,b in enumerate(("zero","u008","resnet_mean008","resnet_strong")):
            sub=[r for r in rows if r["pair"]==pair and r["beta"]==b]
            for i,r in enumerate(sub):
                pc=(float(r["ordinary_energy_j"])-float(r["thermal_energy_j"]))/float(r["ordinary_energy_j"])*100
                ax.scatter(j+(i-.5)*.12,pc,marker="o" if r["fixture"]=="tight" else "s",color=COLORS[i])
        cook(ax,title,label("反馈模型","Feedback model"),label("热感知 DP 实测复放节能率（%）","Replay energy saved by thermal DP (%)"))
        ax.set_xticks(range(4),[label("零反馈","Zero"),"0.008",label("等均值","Matched"),label("强反馈","Strong")])
        ax.axhline(0,color="#686d72",lw=.8)
        ax.scatter([],[],marker="o",color=COLORS[0],label=label("紧期限","Tight deadline"))
        ax.scatter([],[],marker="s",color=COLORS[1],label=label("中规模","Medium"))
        ax.legend(loc="best")
    save(fig,"04_dp_energy",lang)
    screens=data("screen_*.csv.gz")
    steady=not screens
    screens=screens or data("steady_enumeration.csv.gz")
    if screens:
        fig,axes=plt.subplots(2,4,figsize=(10.7,5.9))
        levels={"r":[.96,3,9.76],"half":[.033,.55,1.01],"beta":["zero","u008","u020","resnet_mean008"]}
        titles=[label("零反馈","Zero"),"0.008 W/K","0.020 W/K",label("等均值频档","Matched by OPP")]
        for i,temp in enumerate((50,35)):
            for j,b in enumerate(levels["beta"]):
                ax=axes[i,j]
                estimates=np.zeros((3,3))
                for k,r in enumerate(levels["r"]):
                    for l,t in enumerate(levels["half"]):
                        id=f"R{r:g}_T{t:g}_{b}"
                        subset=[g for g in screens if g["ambient_C"]==str(temp) and g["model"]==id]
                        denominator=sum(int(row["admissible" if steady else "deadline_pass"]) for row in subset)
                        estimates[k,l]=sum(int(row["safe"]) for row in subset)/denominator*100 if denominator else np.nan
                img=ax.imshow(estimates,cmap="Blues",vmin=0,vmax=100,aspect="auto")
                for y,x in np.ndindex(estimates.shape):
                    v=estimates[y,x]
                    ax.text(x,y,f"{v:.1f}" if np.isfinite(v) else "—",ha="center",va="center",
                            color="white" if v>55 else "#193744")
                ax.set_title(f"{temp} °C · {titles[j]}",fontsize=10)
                ax.set_xticks(range(3),levels["half"])
                ax.set_yticks(range(3),levels["r"] if j==0 else [""]*3)
                if i==1:
                    ax.set_xlabel(label("半响应时间（秒）","Half-response (s)"))
                if j==0:
                    ax.text(0,1.15,label("转移响应（K/W）","Transfer (K/W)"),transform=ax.transAxes,fontsize=9)
        bar=fig.colorbar(img,ax=axes,shrink=.82)
        bar.ax.set_title(label("安全比例（%）","Safe candidates (%)"),fontsize=9,pad=10)
        if steady:
            fig.suptitle(label("常量配额的稳态筛查","Steady-state screening of constant quotas"),fontsize=12)
        save(fig,"05_joint_safety",lang)
    alg=data("algorithm_*.csv.gz")
    if alg:
        fig,(l,r)=plt.subplots(1,2,figsize=(9.8,3.8))
        methods=["full","no_heat_guidance","ordinary_dp"]
        names=[label("完整结构","Complete"),label("关闭热搜索引导","No thermal search guide"),
               label("普通调频","Ordinary DP")]
        role_abbr=[label("基准","Baseline"),"R 3.00","t 0.55",label("频档","OPP"),
                   label("联合","Joint"),"R 9.76"]
        for j,arm in enumerate(methods):
            for i,role in enumerate(ROLES):
                rows=[x for x in alg if (x["role"],x["arm"])==(role,arm)]
                if not rows:
                    continue
                x=i+(j-1)*.23
                safe=[a for a in rows if a["safe"]=="True"]
                l.bar(x,(len(safe)/len(rows))*100,width=.20,color=COLORS[j],label=names[j] if i==0 else None)
                l.text(x,len(safe)/len(rows)*100+1,f"{len(safe)}/{len(rows)}",fontsize=7,ha="center")
                same=[]
                for a in safe:
                    pool=[b for b in alg if (b["role"],b["pair"],b["flow"],b["repeat"])==
                          (a["role"],a["pair"],a["flow"],a["repeat"])]
                    if len(pool)==3 and all(b["safe"]=="True" for b in pool):
                        ref=next(b for b in pool if b["arm"]=="full")
                        same.append((float(a["energy_j"])/float(ref["energy_j"])-1)*100)
                if same:
                    r.scatter(x,np.mean(same),c=COLORS[j],s=30)
        for ax in (l,r):
            ax.set_xticks(range(len(ROLES)),role_abbr,rotation=12)
        cook(l,label("安全交付","Safe delivery"),label("模型","Model"),label("安全交付占比（%）","Safe runs (%)"))
        cook(r,label("共同安全样本能耗","Energy on jointly safe samples"),label("模型","Model"),
             label("相对完整结构能耗差（%）","Energy relative to complete (%)"))
        l.set_ylim(0,116)
        l.legend(loc="lower left",fontsize=8)
        save(fig,"06_algorithm_ablation",lang)
    trajectory=data("trajectories_*.csv.gz")
    if trajectory:
        flow="load_forward" if any(r["flow"]=="load_forward" for r in trajectory) else "mix_forward"
        fig,axes=plt.subplots(1,2,figsize=(8.8,4),sharey=True)
        for ax,role in zip(axes,("nominal","joint")):
            sample=[r for r in trajectory if r["pair"]=="frozen" and r["mode"]=="maxn"
                    and r["flow"]==flow and r["role"]==role]
            for j,k in enumerate(("gpu","dla","plate")):
                ax.plot([float(x["time_s"]) for x in sample],[float(x[k]) for x in sample],
                        lw=1.5,label=label("导热板","Transfer plate") if k=="plate" else k.upper(),color=COLORS[j])
            ax.axvline(8,color="#777e83",ls=":",lw=1)
            ax.axhline(97,color="#ac473a",ls="--",lw=.9)
            ax.axhline(80,color="#3b806d",ls="--",lw=.9)
            cook(ax,label("冻结模型","Frozen model") if role=="nominal" else label("三因素联合配置","Three-factor combination"),
                 label("时间（秒）","Time (s)"),label("温度（°C）","Temperature (°C)"))
            ax.legend(loc="best")
        save(fig,"07_transition_trace",lang)


if __name__=="__main__":
    FIG.mkdir(exist_ok=True)
    for lang in ("zh","en"):
        run(lang)
