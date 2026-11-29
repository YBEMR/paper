"""Publication figures reconstructed only from on-time incumbent receipts."""
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.backends.backend_pdf import PdfPages
from matplotlib.ticker import MaxNLocator
from evaluate import OUT,REG,CASES,ARMS,read,key
from pathlib import Path

COLORS=dict(zip(ARMS,("#b03b2c","#22719c","#383d3f","#7c5ab5","#39814c","#bd7413","#327c79","#7c43a4","#55832d")))
def main():
    folder=OUT/"figures";folder.mkdir(exist_ok=True)
    plt.rcParams.update({"font.family":"Microsoft YaHei","pdf.fonttype":42,"axes.spines.top":False,"axes.spines.right":False,"font.size":9})
    steps={}
    for r in read("steps"):steps.setdefault(key(r),[]).append((float(r["t"]),float(r["J"])))
    targets={r["case"]:float(r["strict"]) for r in read("targets") if r["strict"]}
    groups=[("本文算法",ARMS[:3]),("主对照方法",ARMS[3:7]),("窗口配额适配",ARMS[7:])]
    with PdfPages(folder/"energy_all.pdf") as pdf:
        for o in REG:
            c=o["id"]
            fig,axes=plt.subplots(3,3,figsize=(12,7.7),layout="constrained")
            for row,(label,arms) in enumerate(groups):
                vals=[]
                for i,ax in enumerate(axes[row],1):
                    absent=[]
                    if c in targets:
                        for scale,ls in ((1,"--"),(1.01,":")):
                            level=targets[c]*scale
                            ax.axhline(level,color="#818181",ls=ls,lw=.7)
                            vals.append(level)
                    for a in arms:
                        cap=60 if a=="Ch3-60" else 20
                        data=steps.get((c,a,i),[])
                        if data:
                            t,y=zip(*data);vals.extend(y)
                            ax.step([*t,cap],[*y,y[-1]],where="post",color=COLORS[a],lw=1.5)
                            ax.plot(t[0],y[0],"o",color=COLORS[a],ms=3)
                        else:absent.append(a)
                    if absent:ax.text(.99,.97,"未交付安全解  "+", ".join(absent),transform=ax.transAxes,ha="right",va="top",fontsize=7)
                    ax.set_xlim(0,60 if row==0 else 20);ax.grid(alpha=.18)
                    if row==0:
                        ax.axvline(20,c=".65",ls=":",lw=.8);ax.set_title(f"第 {i} 次重复")
                    if i==1:ax.set_ylabel(label+"\n整机能耗（J）")
                    ax.set_xlabel("求解时间（秒）")
                    ax.yaxis.set_major_locator(MaxNLocator(5))
                if vals:
                    lo,hi=min(vals),max(vals);pad=max(.04,(hi-lo)*.15)
                    for ax in axes[row]:ax.set_ylim(lo-pad,hi+pad)
            handles=[plt.Line2D([],[],color=COLORS[a],label=a) for a in ARMS]
            handles.extend(plt.Line2D([],[],color="#818181",ls=ls,label=lab) for ls,lab in (("--","严格目标"),(":","容差目标")))
            fig.legend(handles=handles,loc="outside lower center",ncol=6,frameon=False)
            fig.suptitle(f'{c}   |   {o["requests"]} 个请求   |   {o["word"]}')
            pdf.savefig(fig);fig.savefig(folder/(c+".png"),dpi=135);plt.close(fig)
    targets=read("target_deliveries")
    fig,axes=plt.subplots(2,3,figsize=(13,6.8),layout="constrained")
    for row,methods in enumerate((ARMS[:7],ARMS[7:])):
        for col,g in enumerate(("first","strict","tol01")):
            ax=axes[row,col]
            for a in methods:
                if g=="first":times=[v[0][0] for k,v in steps.items() if k[1]==a]
                else:times=[float(r["t"]) for r in targets if r["arm"]==a and r["goal"]==g and r["t"]]
                times.sort();end=60 if a=="Ch3-60" else 20
                ax.step([0,*times,end],[0,*[100*(i+1)/36 for i in range(len(times))],100*len(times)/36],where="post",label=a,color=COLORS[a],lw=1.5,ls="--" if a in ("Ch3-60","LQ") else "-")
            ax.grid(alpha=.18);ax.set_ylim(-2,103);ax.set_xlim(0,60 if row==0 else 20)
            ax.set_title(("首次安全交付","严格能耗达标","容差能耗达标（1%）")[col])
            ax.set_xlabel("求解时间（秒）")
            if col==0:ax.set_ylabel(("主比较" if row==0 else "窗口配额适配")+"\n交付比例（%）")
            if col==2:ax.legend(fontsize=7,loc="center right")
    fig.savefig(folder/"coverage_quality.pdf");fig.savefig(folder/"coverage_quality.png",dpi=170);plt.close(fig)
if __name__=="__main__":main()

