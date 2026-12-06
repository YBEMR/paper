"""Generate print-size vector figures, preview PNGs and an editable booktabs table."""
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

HERE=Path(__file__).resolve().parent
OUT=HERE/"figures"
OUT.mkdir(exist_ok=True)
PDF=HERE.parents[1]/"latex/figures/x1_ch3_release"
PDF.mkdir(parents=True,exist_ok=True)
plt.rcParams.update({"font.family":["Times New Roman","SimSun"],"font.size":10,"pdf.fonttype":42,
                     "axes.unicode_minus":False,"axes.spines.right":False,"axes.spines.top":False})
BLUE="#315c79"
GREEN="#277268"
BROWN="#925432"
ARMS=["Zhou-based","Li-based","CAuWS-based","Niknafs-based","CAuWS+joint","Niknafs+joint","Random median"]
LABELS=["Zhou","Li","CAuWS","Niknafs","CAuWS + 调频","Niknafs + 调频","随机搜索中位数"]


def save(fig,name):
    fig.savefig(PDF/(name+".pdf"), metadata={"CreationDate":None,"ModDate":None})
    fig.savefig(OUT/(name+".png"),dpi=300)
    plt.close(fig)


def baselines():
    s=pd.read_csv(HERE/"baseline_summary.csv")
    s=s[(s.scope=="formal")&(s.family=="all")].set_index("arm").loc[ARMS]
    fig,(a,b)=plt.subplots(1,2,figsize=(6.7,3.15),width_ratios=[1.12,1],layout="constrained")
    y=np.arange(len(s))
    a.barh(y,s.mean_saving_pct,height=.48,color=BLUE)
    for i,v in enumerate(s.mean_saving_pct):
        a.text(v+.45,i,f"{v:.2f}",va="center",fontsize=9)
    a.set_xlim(0,28);a.set_yticks(y,LABELS);a.invert_yaxis()
    a.set_xlabel("共同安全工况平均节能率 (%)")
    for ax in (a,b):ax.set_axisbelow(True);ax.grid(axis="x",alpha=.2)
    b.set_xlim(80,104);b.set_yticks(y,[]);b.set_ylim(a.get_ylim())
    for i,r in enumerate(s.itertuples()):
        for off,num,mark,col in [(-.13,r.safe,"o",BLUE),(.13,r.baseline_safe,"x",BROWN)]:
            x=100*num/r.n
            b.scatter(x,i+off,marker=mark,color=col,s=25,zorder=3)
        b.text(80.1,i,f"{r.baseline_safe}/{r.n}",va="center",fontsize=9)
    b.set_xlabel("安全交付率 (%)")
    b.plot([],[],"o",color=BLUE,label="正式算法");b.plot([],[],"x",color=BROWN,label="对照")
    b.legend(loc="lower center",bbox_to_anchor=(.54,1.01),ncol=2,frameon=False,fontsize=9,handletextpad=.2)
    save(fig,"baselines")
    lines=[r"\begin{tabular}{lrrrrrr}",r"\toprule",
           r"对照方法 & 工况数 & 对照安全 & 正式安全 & 配对数 & 节能率 (\%) & 峰温差 ($^\circ$C) \\",r"\midrule"]
    for label,r in zip(LABELS,s.itertuples()):
        lines.append(f"{label} & {r.n} & {r.baseline_safe} & {r.safe} & {r.paired} & {r.mean_saving_pct:.3f} & {r.mean_peak_C-r.baseline_mean_peak_C:+.3f} "+r"\\")
    lines += [r"\bottomrule",r"\end{tabular}"]
    (HERE/"baseline_table.tex").write_bytes(("\n".join(lines)+"\n").encode())


def conditions():
    q=pd.read_csv(HERE/"conditions.csv").set_index("tag")
    fig,axs=plt.subplots(3,2,figsize=(6.7,6.35),layout="constrained")
    def draw(ax,xx,tags,label=None,second=False):
        yy=q.loc[tags,"J"]
        ax.plot(xx,yy,"s--" if second else "o-",lw=1.35,ms=4,color=GREEN if second else BLUE,label=label)
    ax=axs[0,0]
    for hist,label,other in [("None","空闲入口",False),("2600","有负载热史",True)]:
        draw(ax,[25,35,40],[f"PHHI_{hist}_{t}_80_Proposed_1" for t in [25,35,40]],label,other)
    ax.set_xlabel("环境温度 (°C)");ax.legend(frameon=False,fontsize=9)
    ax=axs[0,1]
    for d,other in [("D1",False),("D2",True)]:
        draw(ax,[25,30,35,40],[f"{d}_{t}" for t in [25,30,35,40]],d,other)
    ax.set_xlabel("两任务截止期限 (ms)");ax.legend(frameon=False,fontsize=9)
    ax=axs[1,0];draw(ax,[80,120,160],["PLLI","PMMI","PHHI"])
    ax.set_xlabel("恒定到达率 (请求/s)");ax.set_xticks([80,120,160])
    ax=axs[1,1];draw(ax,[60,88,100],["mix60_None_35_80_Proposed_1","PHHI","mix100_None_35_80_Proposed_1"])
    ax.set_xlim(57,103);ax.text(60,.5,"容量\n不可行",transform=ax.get_xaxis_transform(),ha="center",va="center",fontsize=9)
    ax.set_xticks([60,88,100]);ax.set_xlabel("第一类到达率 (总计 160 请求/s)")
    ax=axs[2,0];draw(ax,[640,1600,2560],["size2_None_35_80_Proposed_1","PHHI","size8_None_35_80_Proposed_1"])
    ax.set_xlabel("两场景请求总数");ax.set_xticks([640,1600,2560])
    ax=axs[2,1]
    for prefix,label,other in [("ratio","两任务换比",False),("four_mix","四任务换比",True)]:
        draw(ax,[3,4,8],[f"{prefix}_{i}" for i in [3,4,8]],label,other)
    ax.set_xlabel("连续场景数");ax.set_xticks([3,4,8]);ax.legend(frameon=False,fontsize=9)
    for ax in axs.flat:ax.set_ylabel("整机能耗 (J)");ax.grid(axis="y",alpha=.2)
    save(fig,"conditions")


def factors():
    data=pd.read_csv(HERE/"factor_controls.csv")
    tags=["D1_25","PHHI@49.6","ratio6_new","four_mix_8"]
    arms=["NoDVFS","NoRecovery","RecipeOnly","NoLink","NoPotential","NoRepresentatives","FixedFinish","ReferenceDVFS",
          "OneCapacity","Quota11","Recipe1","Recipe5","Map1","Map2"]
    labels=["关闭全流调频","关闭超温恢复","全部使用配方池","关闭重复联选","关闭潜力提名","取消映射优先",
            "固定执行结束时刻","参考温度调频","单容量切片","两类配额端点","每频档对 1 条","每频档对 5 条","调频 1 个映射","调频 2 个映射"]
    fig,ax=plt.subplots(figsize=(5.85,4.6),layout="constrained")
    mat=np.full((len(arms),len(tags)),np.nan);notes={}
    for i,arm in enumerate(arms):
        for j,tag in enumerate(tags):
            g=data[(data.tag==tag)&(data.arm==arm)]
            if g.empty:notes[i,j]="—";continue
            v=g.iloc[0]
            if v.status=="safe":
                mat[i,j]=v.increase_pct;notes[i,j]=f"{v.increase_pct:+.2f}" if abs(v.increase_pct)>=.005 else "0.00"
            else:notes[i,j]="未交付"
    ax.imshow(np.nan_to_num(np.maximum(mat,0)),aspect="auto",cmap="Blues",vmin=0,vmax=max(1,np.nanmax(mat)))
    for (i,j),s in notes.items():
        ax.text(j,i,s,va="center",ha="center",color="white" if mat[i,j]>np.nanmax(mat)*.6 else "#222")
    ax.set_yticks(range(len(arms)),labels);ax.set_xticks(range(4),["D1 · 25 ms","PHHI · 49.6 °C","两任务六场景","四任务八场景"])
    ax.tick_params(length=0);ax.set_xlabel("相对正式配置的能耗增幅 (%)；— 表示未设该对照")
    save(fig,"factors")


def timeplot():
    df=pd.read_csv(HERE/"timing_summary.csv")
    df=df[(df.batch=="release")&(df.tag=="PHHI")].set_index("arm").loc[["Zhou-based","Random","CAuWS+joint","MixedPrefix"]]
    fig,ax=plt.subplots(figsize=(5.6,2.35),layout="constrained")
    for i,r in enumerate(df.itertuples()):
        ax.hlines(i,r.min_s,r.max_s,color=BLUE,lw=1.7)
        ax.scatter(r.wall_s,i,marker="o",color=BLUE,zorder=4)
        ax.scatter(r.first_safe_s,i,marker="x",color=BROWN,zorder=4)
    ax.plot([],[],"o",color=BLUE,label="完整求解中位数及范围");ax.plot([],[],"x",color=BROWN,label="首次安全解中位数")
    ax.legend(loc="lower left",bbox_to_anchor=(0,1),ncol=2,fontsize=9,frameon=False)
    ax.set_yticks(range(4),["Zhou","随机搜索","CAuWS + 调频","正式算法"]);ax.invert_yaxis()
    ax.set_xlim(left=0);ax.grid(axis="x",alpha=.2);ax.set_xlabel("PHHI 求解时间 (s)")
    save(fig,"timing")


if __name__=="__main__":
    baselines();conditions();factors();timeplot()
