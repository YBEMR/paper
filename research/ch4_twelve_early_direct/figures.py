"""One energy staircase per independent run, paginated by registered cohort."""
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
from matplotlib import font_manager
from analysis import OUT,read

def main():
    for font in ("Microsoft YaHei","Noto Sans CJK SC","SimHei"):
        if font in {f.name for f in font_manager.fontManager.ttflist}:
            plt.rcParams["font.family"]=font
            break
    plt.rcParams["axes.unicode_minus"]=False
    points=read("steps")
    flows=read("flow_summary")
    targets={r["case"]:float(r["ref_upper_J"]) for r in flows if r["arm"]=="R"}
    colors=dict(A="#595e63",B="#007d75",R="#a3470f")
    panels=(("development",("A02","B07","C11","C12"),"原开发任务流"),("remaining_1",("A01","A03","A04","A05"),"其余任务流（上）"),("remaining_2",("A06","B08","C09","C10"),"其余任务流（下）"))
    for filename,cases,title in panels:
        fig,axes=plt.subplots(4,2,figsize=(12,10.3))
        fig.subplots_adjust(left=.08,right=.98,top=.89,bottom=.06,hspace=.53,wspace=.20)
        fig.suptitle(title+"的安全排程能耗随求解时间变化",fontsize=16,y=.985)
        handles=[Line2D([],[],color=c,lw=2,label=s) for c,s in ((colors["A"],"固定阶段"),(colors["B"],"提前调频"),(colors["R"],"同期长预算"))]
        handles.extend(Line2D([],[],color="#486d9e",ls=style,label=lb,lw=1) for style,lb in (("--","严格目标"),(":","1% 容差目标")))
        fig.legend(handles=handles,loc="upper center",bbox_to_anchor=(.5,.957),ncol=5,frameon=False,fontsize=9)
        for i,case in enumerate(cases):
            for j,arms in enumerate((("A","B"),("R",))):
                ax=axes[i,j]
                for mult,ls in ((1,"--"),(1.01,":")):ax.axhline(targets[case]*mult,color="#486d9e",ls=ls,lw=.85)
                for arm in arms:
                    for rep,style in enumerate(("-","--",":"),1):
                        curve=[r for r in points if (r["case"],r["arm"],r["rep"])==(case,arm,str(rep))]
                        if not curve:continue
                        times=[float(r["t"]) for r in curve];energy=[float(r["J"]) for r in curve]
                        ax.step(times+[60 if j else 20],energy+[energy[-1]],where="post",color=colors[arm],ls=style,lw=1.3)
                ax.set(xlim=(0,60 if j else 20),title=case+(" · 同期长预算" if j else " · 等预算对照"),ylabel="系统能耗（J）")
                ax.ticklabel_format(axis="y",useOffset=False)
                ax.grid(alpha=.18)
                if i==3:ax.set_xlabel("自空排程启动起的时间（秒）")
        fig.savefig(OUT/("energy_"+filename+".png"),dpi=150)
        plt.close(fig)
if __name__=="__main__":main()
