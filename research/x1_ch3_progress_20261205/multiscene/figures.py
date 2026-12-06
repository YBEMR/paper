"""Generate vector figures and PNG previews directly from the exported data."""
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

HERE=Path(__file__).resolve().parent
PDF=HERE.parents[1]/"latex/figures/x1_multiscene"
BLUE,TEAL,GRAY="#315b7e","#37756e","#555555"
LABELS={"alternate":"负载交替","heavy":"持续重载","ratio":"两类换比","hot":"热入口交替","four_mix":"四类换比"}


def save(fig,name):
    for directory,ext in [(PDF,"pdf"),(HERE/"figures","png")]:
        directory.mkdir(parents=True,exist_ok=True)
        opts={"metadata":{"CreationDate":None}} if ext=="pdf" else {"dpi":300}
        fig.savefig(directory/(name+"."+ext),**opts)
    plt.close(fig)


def main():
    plt.rcParams.update({"font.family":["Times New Roman","SimSun"],"font.size":10,"pdf.fonttype":42,
                         "axes.spines.top":False,"axes.spines.right":False,"axes.linewidth":.7,
                         "axes.unicode_minus":False})
    f=pd.read_csv(HERE/"flows.csv")
    fig,axes=plt.subplots(2,1,figsize=(6.7,4.25),sharex=True,layout="constrained")
    for ax,arm,label in zip(axes,["CAuWS-based","CAuWS+joint"],["相对常规基线 (%)","相对同调频基线 (%)"]):
        ax.axhline(0,color=GRAY,lw=.75)
        for dx,n,mark,color in [(-.16,3,"o",BLUE),(0,4,"s",TEAL),(.16,8,"^",GRAY)]:
            g=f[(f.arm==arm)&(f.scenes==n)].set_index("profile")
            y=g.loc[list(LABELS),"proposed_saving_pct"]
            ax.scatter(np.arange(len(y))+dx,y,s=34,marker=mark,edgecolor=color,facecolor="white",label=f"{n} 场景")
        ax.set_ylabel(label)
    axes[0].legend(frameon=False,ncol=3,fontsize=9)
    axes[-1].set_xticks(range(len(LABELS)),LABELS.values())
    save(fig,"paired_energy")

    tr=pd.read_csv(HERE/"temperature.csv")
    b=pd.read_csv(HERE/"boundaries.csv")
    fig,(ax,ax2)=plt.subplots(2,1,figsize=(6.6,4.05),sharex=True,layout="constrained")
    for a in (ax,ax2):
        for t in (5,15,25,35):a.axvspan(t,t+5,color="#efefef",zorder=0)
    for name,style in [("alternate_8","--"),("hot_8","-")]:
        g=tr[tr["case"]==name]
        for node,color in [("GPU",BLUE),("DLA",TEAL)]:
            ax.plot(g.time_s,g[node+"_C"],style,color=color,lw=1.15,label=("热入口" if name=="hot_8" else "空闲入口")+" "+node)
    ax.axhline(80,color=GRAY,ls=":",lw=.8)
    ax.set_ylabel("节点温度 (°C)")
    ax.legend(frameon=False,ncol=2,fontsize=8,loc="center right")
    z=b[b["case"]=="hot_8"]
    ax2.bar(z.tick/10000,z.tail_ms,width=.65,facecolor=TEAL)
    ax2.set_ylabel("边界遗留时长 (ms)")
    ax2.set_xlabel("服务时间 (s)")
    ax2.set_xticks(np.arange(0,41,5))
    save(fig,"thermal_boundaries")

    q=pd.read_csv(HERE/"quality.csv")
    names=["ratio","four_mix"]
    fig,(ax,ax2)=plt.subplots(1,2,figsize=(6.7,2.65),layout="constrained")
    for name,marker,color in zip(names,["o","s"],[BLUE,TEAL]):
        subset=q[q.profile==name].pivot(index="scenes",columns="arm",values="final_J").sort_index()
        normal=q[(q.profile==name)&(q.arm=="Proposed")].sort_values("scenes")
        ax.plot(normal.scenes,normal.distinct_mappings,color=color,marker=marker,ls="-" if name=="ratio" else "--",label=LABELS[name])
        gain=100*(subset.Proposed-subset.Quality40)/subset.Proposed
        ax2.plot(subset.index,gain,color=color,marker=marker,ls="-" if name=="ratio" else "--")
    for a in (ax,ax2):
        a.set_xticks([3,4,8]);a.set_xlabel("场景数")
    ax.legend(frameon=False,fontsize=8)
    ax.set_yticks(range(1,5))
    ax.set_ylabel("20 个种子中的映射数")
    ax2.set_ylabel("40 种子的额外节能 (%)")
    ax2.axhline(0,color=GRAY,lw=.6,zorder=0)
    save(fig,"candidate_quality")

    jobs=pd.read_csv(HERE/"hot8_boundary_requests.csv")
    fig,ax=plt.subplots(figsize=(6.6,2.25),layout="constrained")
    for early,color in [(True,BLUE),(False,TEAL)]:
        subset=jobs[jobs.released_before==early]
        for _,row in subset.iterrows():
            for y,a,b in [(3,row.pre_start_ms,row.pre_end_ms),
                          (2 if row.device=="GPU" else 1,row.device_start_ms,row.device_end_ms),
                          (0,row.device_end_ms,row.post_end_ms)]:
                ax.barh(y,b-a,left=a,height=.46,color=color,edgecolor="white",linewidth=.2)
        ax.plot([],[],color=color,lw=4,label="边界前释放" if early else "边界后释放")
    ax.axvline(0,color=GRAY,ls=":",lw=1)
    ax.set_xlim(-25,40)
    ax.set_ylim(-.65,4.15)
    ax.set_yticks([0,1,2,3],["CPU 后处理","DLA","GPU","CPU 前处理"])
    ax.set_xlabel("距第 10 秒场景边界的时间 (ms)")
    ax.legend(frameon=False,ncol=2,fontsize=8,loc="upper right")
    save(fig,"boundary_schedule")


if __name__=="__main__":
    main()
