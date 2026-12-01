"""Draw the six prespecified bilingual figures from formal delivery records."""
from collections import defaultdict
import warnings

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
from matplotlib.patches import Patch
import numpy as np

from analyze import BUDGETS, BUDGET_ARMS, CAP_ARMS, OUT, data, key, med, number
from plot_energy import configure


NAMES=("budget_coverage","budget_energy","budget_quality","equal_quality_speedup",
       "early_cap_sensitivity","incumbent_steps")
CHAPTER={3:"#9B6637",4:"#286283"}
MARKER={3:"s",4:"o"}
STEP_COLORS=dict(zip((*BUDGET_ARMS,"R60","C20E1","C20E5"),
    ("#C58B52","#9B6637","#7B3C32","#588A9E","#286283","#33466F","#555555","#6E7F51","#805C83"),strict=True))
STEP_STYLE=dict(zip((*BUDGET_ARMS,"R60","C20E1","C20E5"),
    ("--","--","--","-","-","-",":","-.",":"),strict=True))


class Figures:
    def __init__(self,lang):
        self.lang=lang
        self.output=OUT/"figures"/lang
        self.output.mkdir(parents=True,exist_ok=True)
        self.summary=data.read_json(OUT/"analysis.json")
        self.arms={r["arm"]:r for r in self.summary["arms"]}
        self.quality={(r["arm"],r["tolerance_pct"]):r for r in self.summary["quality"]}
        self.energy={(r["left"],r["right"]):r for r in self.summary["energy"]}
        self.early={r["arm"]:r for r in self.summary["early"]}

    def label(self,zh,en):
        return zh if self.lang=="zh" else en

    def figure(self,zh,en,shape=(1,1),size=(6.35,3.4),**kw):
        fig,axes=plt.subplots(*shape,figsize=size,layout="constrained",**kw)
        fig.suptitle(self.label(zh,en),fontsize=12)
        return fig,axes

    def export(self,fig,index):
        fig.canvas.draw()
        for fmt in ("png","svg"):
            meta={"Date":None} if fmt=="svg" else None
            path=self.output/f"{index:02d}_{NAMES[index-1]}.{fmt}"
            fig.savefig(path,dpi=320,facecolor="white",metadata=meta)
            if fmt=="svg":
                lines=path.read_text(encoding="utf-8").splitlines()
                path.write_bytes(("\n".join(line.rstrip() for line in lines)+"\n").encode())
        plt.close(fig)

    def axis(self,ax,zh,en):
        ax.set_title(self.label(zh,en),loc="left",fontsize=9)
        ax.spines[["right","top"]].set_visible(False)
        ax.set_axisbelow(True)
        ax.grid(axis="y",alpha=.22)

    def chapter_legend(self,fig):
        fig.legend(handles=[Patch(facecolor=color,label=self.label(f"第{n}章",f"Chapter {n}"))
                            for n,color in CHAPTER.items()],
                   loc="outside lower center",ncol=2,frameon=False)

    def budget_ticks(self,ax):
        ax.set_xticks(range(3),[str(t) for t in BUDGETS])
        ax.set(xlim=(-.5,2.5),xlabel=self.label("实际求解预算（s）","Independent solve budget (s)"))

    def coverage(self):
        fig,ax=self.figure("实际求解预算与可靠任务流覆盖","Reliable coverage by independent solve budget")
        self.axis(ax,"可靠覆盖率（%）","Reliable coverage (%)")
        for i,cap in enumerate(BUDGETS):
            for offset,n,m in ((-.17,3,"A"),(.17,4,"C")):
                k=self.arms[f"{m}{cap}"]["reliable"]
                y=k*100/12
                ax.bar(i+offset,y,.30,color=CHAPTER[n],edgecolor=".3",lw=.55)
                ax.text(i+offset,y+2.3,f"{k}/12",ha="center",fontsize=9)
        ax.set(ylim=(0,114),yticks=(0,25,50,75,100))
        self.budget_ticks(ax)
        self.chapter_legend(fig)
        self.export(fig,1)

    def budget_energy(self):
        fig,axes=self.figure("不同求解预算下相对60秒参照的能耗变化",
            "Energy change relative to the 60 s reference",(1,2),(7,3.65),sharey=True)
        values=defaultdict(list)
        for r in data.read("energy_pairs"):
            if r["right"]=="R60" and r["change_pct"]:
                values[r["left"]].append(float(r["change_pct"]))
        bounds=[v for a in BUDGET_ARMS for v in values[a]]+[0]
        low,high=min(bounds),max(bounds)
        span=max(high-low,.4)
        for ax,n,m in zip(axes,(3,4),("A","C"),strict=True):
            self.axis(ax,f"第{n}章 · 能耗变化（%）",f"Chapter {n} · Energy change (%)")
            for i,cap in enumerate(BUDGETS):
                arm=f"{m}{cap}"
                ys=values[arm]
                info=self.energy[arm,"R60"]
                if ys:
                    xs=np.linspace(i-.13,i+.13,len(ys))
                    ax.scatter(xs,ys,marker=MARKER[n],c=CHAPTER[n],alpha=.48,s=16)
                    ax.plot([i-.19,i+.19],[info["mean_change_pct"]]*2,color=CHAPTER[n],lw=2.3)
                    ax.text(i,high+.20*span,f"n={len(ys)}",ha="center",va="center",fontsize=8)
                    ax.text(i,high+.08*span,self.label(f"最大 {info['max_change_pct']:+.2f}%",
                            f"Max {info['max_change_pct']:+.2f}%"),ha="center",va="center",fontsize=7.7)
                else:
                    ax.text(i,high+.2*span,"n=0",ha="center",fontsize=8)
            self.budget_ticks(ax)
            ax.set_ylim(low-.10*span,high+.34*span)
            ax.axhline(0,color=".47",lw=.7,zorder=1)
        fig.legend(handles=[Line2D([],[],marker="o",ls="none",color=".38",
                       label=self.label("共同可靠流","Jointly reliable flow")),
                    Line2D([],[],color=".38",lw=2.3,label=self.label("逐流变化的均值","Mean of flow changes"))],
                   loc="outside lower center",ncol=2,frameon=False,fontsize=8)
        self.export(fig,2)

    def budget_quality(self):
        fig,axes=self.figure("不同求解预算下的高质量安全排程达标率","Safe quality attainment by budget",
                            (1,2),(7,3.65),sharey=True)
        for ax,tol in zip(axes,(1,0),strict=True):
            self.axis(ax,f"{tol}% 能耗容差 · 达标率（%）",f"{tol}% energy tolerance · Attainment (%)")
            for i,cap in enumerate(BUDGETS):
                for offset,n,m in ((-.18,3,"A"),(.18,4,"C")):
                    q=self.quality[f"{m}{cap}",tol]
                    x=i+offset
                    if q["rate"] is not None:
                        y=100*q["rate"]
                        ax.bar(x,y,.32,color=CHAPTER[n],edgecolor=".3",lw=.5)
                        ax.text(x,y+2.4,f"{q['hit']}/{q['with_reference']}",ha="center",fontsize=7.5)
                    else:
                        ax.text(x,4,"—",ha="center",fontsize=9)
            ax.set(ylim=(0,115),yticks=(0,25,50,75,100))
            self.budget_ticks(ax)
        missing=self.quality["A10",1]["missing_reference"]
        fig.legend(handles=[Patch(facecolor=color,label=self.label(f"第{n}章",f"Chapter {n}"))
                            for n,color in CHAPTER.items()]+
                           [Patch(facecolor="none",edgecolor="none",label=self.label(
                               f"每组缺可靠参照 {missing}/36",f"Missing reliable reference: {missing}/36 per arm"))],
                   loc="outside lower center",ncol=3,frameon=False,fontsize=8)
        self.export(fig,3)

    def speedup(self):
        fig,ax=self.figure("第四章相对同预算第三章的等质量加速比",
                            "Chapter 4 speedup over equal-budget Chapter 3")
        self.axis(ax,"配对加速比（倍）","Paired speedup (×)")
        rows=data.read("target_pairs")
        ax.axhline(1,color=".44",ls="--",lw=.75)
        for i,cap in enumerate(BUDGETS):
            for off,t,color,mark in ((-.13,1,CHAPTER[4],"o"),(.13,0,"#6F6F6F","D")):
                ys=[float(r["speedup"]) for r in rows if r["left"]==f"C{cap}" and r["right"]==f"A{cap}"
                    and r["tolerance_pct"]==str(t) and r["state"]=="both"]
                x=i+off
                if ys:
                    ax.scatter(np.linspace(x-.045,x+.045,len(ys)),ys,c=color,s=18,alpha=.44,marker=mark)
                    ax.plot([x-.07,x+.07],[med(ys)]*2,color=color,lw=2.6)
                ax.text(x,.96 if t==1 else .88,f"n={len(ys)}",color=color,
                        transform=ax.get_xaxis_transform(),ha="center",fontsize=8)
        ax.margins(y=.23)
        ax.set_ylim(bottom=0)
        self.budget_ticks(ax)
        fig.legend(handles=[Line2D([],[],marker=m,ls="none",color=c,label=self.label(f"{t}% 容差",f"{t}% tolerance"))
                       for t,c,m in ((1,CHAPTER[4],"o"),(0,"#6F6F6F","D"))]+
                       [Line2D([],[],color=".32",lw=2.3,label=self.label("中位数","Median"))],
                   loc="outside lower center",ncol=3,frameon=False,fontsize=8)
        self.export(fig,4)

    def caps(self):
        fig,axes=self.figure("20秒预算下的提前调频上限比较","Early-tuning caps under a 20 s solve budget",
                            (2,2),(6.7,5.2))
        early=data.read("early_behavior")
        energy=data.read("energy_pairs")
        fixed=next(r for r in self.summary["fixed_cohorts"] if r["cohort"]=="early_cap")["flows"].split()
        panels=(("实际调频耗时（s）","Actual tuning time (s)",early,"early_elapsed_s"),
                ("调频直接节能（J）","Direct energy saving (J)",early,"early_direct_saving_J"),
                ("首次达到1%目标的时间（s）","Time to 1% target (s)",early,"hit_time_1"),
                ("固定共同流相对参照能耗变化（%）","Energy change on fixed common flows (%)",
                 [r for r in energy if r["right"]=="R60" and r["case"] in fixed],"change_pct"))
        for ax,(zh,en,rows,field) in zip(axes.flat,panels,strict=True):
            self.axis(ax,zh,en)
            labels=[]
            for i,(a,cap) in enumerate(zip(CAP_ARMS,(1,3,5),strict=True)):
                selected=[r for r in rows if r.get("arm",r.get("left"))==a]
                ys=[v for r in selected if (v:=number(r,field)) is not None]
                labels.append(f"{cap} s\nn={len(ys)}")
                color=STEP_COLORS[a]
                if ys:
                    ax.scatter(np.linspace(i-.14,i+.14,len(ys)),ys,c=color,s=17,alpha=.55)
                    ax.plot([i-.22,i+.22],[med(ys)]*2,color=color,lw=2.4)
            if field in ("early_direct_saving_J","change_pct"):
                ax.axhline(0,color=".45",lw=.65)
            else:
                ax.set_ylim(bottom=0)
            ax.set_xticks(range(3),labels)
            ax.set_xlim(-.5,2.5)
        self.export(fig,5)

    def staircase(self):
        fig,axes=self.figure("典型任务流的实际安全在位改善","Safe incumbent histories on the prespecified flows",
            (3,2),(8.6,7.25),sharex="col",gridspec_kw={"width_ratios":[1.38,1]})
        steps=defaultdict(list)
        for r in data.read("steps"):
            steps[key(r)].append(r)
        cells={key(r):r for r in data.read("cells")}
        main=(*BUDGET_ARMS,"R60")
        for i,c in enumerate(("N02","N08","N12")):
            for j,arms in enumerate((main,CAP_ARMS)):
                ax=axes[i,j]
                failures=[]
                safe_total=0
                for a in arms:
                    n=0
                    for rep in (1,2,3):
                        cell=cells.get((c,a,rep),{})
                        if cell.get("safe")!="1":
                            continue
                        rs=steps[c,a,rep]
                        n+=1
                        t=[float(r["t"]) for r in rs]
                        y=[float(r["J"]) for r in rs]
                        edge=max(t[-1],min(float(cell["wall"]),float(cell["bound"])))
                        ax.step(t+[edge],y+[y[-1]],where="post",color=STEP_COLORS[a],
                                ls=STEP_STYLE[a],lw=.95,alpha=.44+.12*int(rep==1))
                        for r,x,h in zip(rs,t,y,strict=True):
                            if r["stream"] in ("early","refine"):
                                early=r["stream"]=="early"
                                ax.plot(x,h,marker="v" if early else "o",ms=3.2,ls="none",
                                        mfc=STEP_COLORS[a] if early else "none",mec=STEP_COLORS[a],alpha=.77)
                    safe_total+=n
                    if n<3:
                        failures.append(f"{self.arm_label(a,j)} {n}/3")
                subject=self.label("预算比较","budgets") if j==0 else self.label("提前上限","early caps")
                self.axis(ax,f"{c} · {subject} · 总能耗（J）",f"{c} · {subject} · Energy (J)")
                if not safe_total:
                    ax.set_yticks([])
                    ax.text(.5,.51,self.label(f"安全交付 0/{3*len(arms)} 次",f"Safe deliveries 0/{3*len(arms)}"),
                            ha="center",va="center",transform=ax.transAxes,fontsize=9)
                elif failures:
                    ax.text(.98,.94,self.label("成功 ","Safe ")+" · ".join(failures),
                            ha="right",va="top",transform=ax.transAxes,fontsize=7)
                ax.margins(y=.24)
                ax.set_xlim(0,61 if j==0 else 20.4)
                ax.set_xticks((0,10,20,30,40,50,60) if j==0 else (0,5,10,15,20))
                if i==2:
                    ax.set_xlabel(self.label("真实交付时间（s）","Actual delivery time (s)"))
        handles=[Line2D([],[],color=STEP_COLORS[a],ls=STEP_STYLE[a],label=self.arm_label(a,0)) for a in main]
        handles.extend(Line2D([],[],color=STEP_COLORS[a],ls=STEP_STYLE[a],label=self.arm_label(a,1))
                       for a in CAP_ARMS)
        handles.extend([Line2D([],[],color=".35",ls="none",marker="v",ms=4,label=self.label("提前调频","Early tuning")),
                        Line2D([],[],color=".35",ls="none",marker="o",mfc="none",ms=4,
                               label=self.label("末段调频","Tail tuning"))])
        fig.legend(handles=handles,loc="outside lower center",ncol=6,frameon=False,fontsize=7.8)
        self.export(fig,6)

    def arm_label(self,arm,column):
        if column and arm in CAP_ARMS:
            cap=(1,3,5)[CAP_ARMS.index(arm)]
            return self.label(f"提前 {cap}s",f"Early {cap}s")
        chapter=4 if arm.startswith("C") else 3
        return self.label(f"第{chapter}章 {arm[1:]}s",f"Ch. {chapter} {arm[1:]}s")


def main():
    configure()
    matplotlib.rcParams.update({"svg.fonttype":"none","font.size":9,"figure.facecolor":"white"})
    warnings.filterwarnings("error",message=r"Glyph .* missing")
    for lang in ("zh","en"):
        f=Figures(lang)
        for draw in (f.coverage,f.budget_energy,f.budget_quality,f.speedup,f.caps,f.staircase):
            draw()


if __name__=="__main__":
    main()
