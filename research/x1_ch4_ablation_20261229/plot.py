"""Generate the research figure from tables/summary.csv. Uses no solver code."""
import csv,math,sys,subprocess,tempfile
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.font_manager import FontProperties
from fontTools.ttLib import TTFont

folder=Path(sys.argv[1]) if len(sys.argv)>1 else Path(__file__).resolve().parent
with (folder/"tables/summary.csv").open() as f:
    R={r["method"]:r for r in csv.DictReader(f) if r["group"]=="pooled"}
methods=["QLDP","Both","First","Full"]
assert all(R[a]["n"]=="2600" and R[a]["common"]==R[a]["ok"] for a in methods)
colors=["#A23C39","#90A4B5","#C5A96B","#3F739C"]
hatches=["","///","...",""]
labels=["QLDP","筛选后两次评价","按序保留前两个","F-QLDP"]
plt.rcParams.update({"font.family":"Liberation Serif","font.size":10,"axes.linewidth":.65,
                     "hatch.linewidth":.34,"xtick.major.width":.6,"xtick.major.size":3})
with tempfile.TemporaryDirectory() as tmp:
    face,index=subprocess.check_output(["fc-match","-f","%{file}|%{index}","Noto Serif CJK SC:style=Regular"],text=True).split("|")
    font=TTFont(face,fontNumber=int(index))
    assert "Noto Serif CJK SC" in font["name"].getDebugName(1)
    path=Path(tmp)/"sc.otf"
    font.save(path)
    cn=FontProperties(fname=path,size=9.4)
    fig,axes=plt.subplots(1,2,figsize=(6.35,2.21))
    fig.subplots_adjust(left=.188,right=.956,bottom=.256,top=.978,wspace=.20)
    specs=[("mean_cpu_ms","（a）平均计算时间（ms）",100,".2f"),
           ("gap_pct","（b）平均相对能耗增幅（%）",.05,".5f")]
    for j,(ax,(key,label,step,fmt)) in enumerate(zip(axes,specs)):
        values=[float(R[a][key]) for a in methods]
        high=math.ceil(max(values)*1.22/step)
        for i,v in enumerate(values):
            if v>0:
                ax.barh(i,v,height=.48,facecolor=colors[i],edgecolor="#292D31",
                        linewidth=.5,hatch=hatches[i],zorder=3)
            ax.annotate(format(v,fmt) if v else "0",(v,i),xytext=(3.2,0),textcoords="offset points",
                        ha="left",va="center",fontsize=9.7)
        ax.spines[["right","top"]].set_visible(False)
        ax.set_yticks(range(4),labels if j==0 else [""]*4)
        if j==0:
            for i in (1,2):
                ax.get_yticklabels()[i].set_fontproperties(cn)
        ax.tick_params(axis="y",length=0,pad=5)
        ax.set_ylim(3.58,-.58)
        ax.set_xlim(0,high*step)
        ticks=[i*step for i in range(high+1)]
        ax.set_xticks(ticks,[("0" if t==0 else format(t,".2f" if j else "g")) for t in ticks])
        ax.grid(axis="x",color="#b9bfc7",lw=.4,linestyle=(0,(2,2)))
        ax.set_xlabel(label,fontproperties=cn,labelpad=3)
    fig.savefig(folder/"ablation.png",dpi=300,facecolor="white")
    plt.close(fig)
