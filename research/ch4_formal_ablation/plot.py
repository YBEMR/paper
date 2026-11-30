"""Render the six prespecified bilingual ablation figure groups."""
from collections import defaultdict
import warnings

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
from matplotlib.patches import Patch
import numpy as np

from analyze import ARMS, CASES_IDS, OUT, SHORT, data, key
from plot_energy import configure

NAMES=("quota_first","early_direct","quality_rate","equal_quality_times","coverage_energy","incumbent_steps")
COLORS={"A":"#548B79","B":"#78648A","C":"#285879","R":"#A16B38"}
MARKERS={"A":"s","B":"D","C":"o","R":"^"}
STYLES={"A":"--","B":"-.","C":"-","R":":"}


def number(row,name):
    return float(row[name]) if row.get(name) not in (None,"") else None


class Figures:
    def __init__(self,language):
        self.zh=language=="zh"
        self.output=OUT/"figures"/language
        self.output.mkdir(parents=True,exist_ok=True)
        self.summary=data.read_json(OUT/"analysis.json")
        self.work=data.read("paired_work")
        self.target_pairs=data.read("target_pairs")

    def label(self,zh,en):
        return zh if self.zh else en

    def make(self,title,shape=(1,1),size=(6.2,3.35),**kwargs):
        f,axes=plt.subplots(*shape,figsize=size,layout="constrained",**kwargs)
        f.suptitle(title,fontsize=12)
        return f,axes

    def export(self,fig,n):
        fig.canvas.draw()
        for fmt in ("png","svg"):
            fig.savefig(self.output/f"{n:02d}_{NAMES[n-1]}.{fmt}",format=fmt,dpi=320,facecolor="white",
                        metadata={"Date":None} if fmt=="svg" else None)
        plt.close(fig)

    def axis(self,ax,title=None):
        if title:
            ax.set_title(title,loc="left",fontsize=9)
        ax.spines[["right","top"]].set_visible(False)
        ax.grid(axis="y",alpha=.22)

    def quota(self):
        f,axes=self.make(self.label("低成本配额的安全首解与组合检查","Low-cost quotas: first safe delivery and work"),(1,2),(6.5,3.6))
        pairs=[r for r in self.work if (r["left"],r["right"])==("B","A")]
        for j,(axis,field,zh,en) in enumerate(zip(axes,("first_s","quota_checks"),
             ("首解交付时间（s）","组合检查次数"),("First safe delivery (s)","Quota checks"),strict=True)):
            rows=[r for r in pairs if r[f"left_{field}"] and r[f"right_{field}"]]
            for n,r in enumerate(rows):
                offsets=(n%9-4)*.008
                x=[0+offsets,1+offsets]
                y=[float(r[f"right_{field}"]),float(r[f"left_{field}"])]
                axis.plot(x,y,color=".47",alpha=.28,lw=.67)
                for xx,yy,a in zip(x,y,("A","B")):
                    axis.plot(xx,yy,marker=MARKERS[a],color=COLORS[a],ms=4,ls="none",alpha=.71)
            self.axis(axis,self.label(zh,en))
            axis.set(xlim=(-.32,1.32))
            axis.set_ylim(bottom=0)
            axis.set_xticks([0,1],["A","B"])
            line=self.label(f"配对 n={len(rows)}",f"Paired n={len(rows)}")
            if j==0 and rows:
                delta=next(r["first_s_saving_median"] for r in self.summary["work"] if (r["left"],r["right"])==("B","A"))
                line+=self.label(f" · 节时 {delta:.2f} s",f" · Median saving {delta:.2f} s")
            axis.set_xlabel(line,fontsize=8.6)
        self.export(f,1)

    def early(self):
        f,axes=self.make(self.label("提前调频的实际节能与耗时","Early tuning: delivered energy savings and cost"),(1,2),(6.5,3.65))
        rows=[r for r in data.read("early_behavior") if r["early_pre_J"] and r["early_post_J"]]
        before=[number(r,"early_pre_J") for r in rows]
        after=[number(r,"early_post_J") for r in rows]
        ax=axes[0]
        if rows:
            left=min(before+after)
            right=max(before+after)
            ax.plot([left,right],[left,right],"--",color=".44",lw=.75)
            ax.scatter(before,after,color=COLORS["C"],s=20,alpha=.67,zorder=3)
            ax.set_aspect("equal",adjustable="datalim")
        self.axis(ax,self.label("调频后总能耗（J）","Energy after tuning (J)"))
        ax.set_xlabel(self.label("调频前总能耗（J）","Energy before tuning (J)"))
        ax=axes[1]
        ax.scatter([number(r,"early_elapsed_s") for r in rows],
                   [number(r,"early_direct_saving_J") for r in rows],color=COLORS["C"],s=22,alpha=.67,zorder=3)
        ax.axhline(0,color=".43",lw=.65)
        ax.set_xlim(0,3.15)
        self.axis(ax,self.label("调频直接节能（J）","Direct energy saving (J)"))
        ax.set_xlabel(self.label(f"提前调频实际耗时（s） · n={len(rows)}",f"Early tuning time (s) · n={len(rows)}"))
        self.export(f,2)

    def quality(self):
        f,ax=self.make(self.label("三种短预算配置的高质量安全排程达标率","Quality attainment for the three short-budget arms"))
        rates={(r["arm"],int(r["tolerance_pct"])):r for r in self.summary["quality"]}
        for j,a in enumerate(SHORT):
            for i,t in enumerate((0,1)):
                r=rates[a,t]
                if r["rate"] is not None:
                    x=i+(j-1)*.23
                    y=100*r["rate"]
                    ax.bar(x,y,.20,color=COLORS[a],edgecolor=".27",lw=.5,zorder=3)
                    ax.text(x,y+2,f'{r["hit"]}/{r["with_reference"]}',ha="center",fontsize=8.5)
        self.axis(ax,self.label("达标率（%）","Attainment (%)"))
        ax.set(ylim=(0,114),yticks=(0,25,50,75,100),xlim=(-.5,1.5))
        ax.set_xticks((0,1),[self.label("0% 容差","0% tolerance"),self.label("1% 容差","1% tolerance")])
        miss=rates["A",1]["missing_reference"]
        ax.set_xlabel(self.label(f"每组缺参照 {miss}/36",f"No reliable reference per arm: {miss}/36"),fontsize=8.5)
        f.legend(handles=[Patch(facecolor=COLORS[a],label=a) for a in SHORT],loc="outside lower center",ncol=3,frameon=False)
        self.export(f,3)

    def equal(self):
        f,axes=self.make(self.label("有无提前调频的等质量交付时间","Matched-quality delivery with and without early tuning"),(1,2),(6.5,3.7))
        for ax,tol in zip(axes,(0,1)):
            rows=[r for r in self.target_pairs if r["left"]=="C" and r["right"]=="B"
                  and int(r["tolerance_pct"])==tol and r["state"]=="both"]
            ax.scatter([float(r["right_s"]) for r in rows],[float(r["left_s"]) for r in rows],
                       marker="o",color=COLORS["C"],s=21,alpha=.67,zorder=4)
            ax.plot([0,20],[0,20],"--",color=".45",lw=.7)
            ax.set(xlim=(0,21),ylim=(0,21),xticks=(0,5,10,15,20),yticks=(0,5,10,15,20))
            ax.set_aspect("equal")
            w=next(r for r in self.summary["paired_quality"] if (r["left"],r["right"],r["tolerance_pct"])==("C","B",tol))
            title=self.label(f"{tol}% 容差 · n={len(rows)}",f"{tol}% tolerance · n={len(rows)}")
            if rows:
                title+=self.label(f" · {w['median_speedup']:.2f} 倍",f" · {w['median_speedup']:.2f}×")
                ax.text(.04,.96,self.label(f"节时 {w['median_saving_s']:.2f} s",f"Saving {w['median_saving_s']:.2f} s"),
                        transform=ax.transAxes,va="top",fontsize=8)
            self.axis(ax,title)
            ax.set_xlabel(self.label("B 达标时间（s）","B time to target (s)"))
        axes[0].set_ylabel(self.label("C 达标时间（s）","C time to target (s)"))
        self.export(f,4)

    def coverage_energy(self):
        f,axes=self.make(self.label("安全覆盖与相对长预算的逐流能耗变化","Safety coverage and flow energy change versus R"),
                         (2,1),(6.5,5.3),gridspec_kw={"height_ratios":[1,1.3]})
        cover=axes[0]
        summary={r["arm"]:r for r in self.summary["arms"]}
        for i,a in enumerate(SHORT):
            n=summary[a]["reliable"]
            cover.bar(i,n,.43,color=COLORS[a],edgecolor=".25",lw=.5,zorder=3)
            cover.text(i,n+.27,f"{n}/12",ha="center",fontsize=8.4)
        cover.set(ylim=(0,13.6),yticks=(0,3,6,9,12))
        cover.set_xticks(range(3),SHORT)
        self.axis(cover,self.label("可靠任务流（条）","Reliable flows"))
        ax=axes[1]
        rows={(r["left"],r["case"]):r for r in data.read("energy_pairs") if r["right"]=="R"}
        reports={r["left"]:r for r in self.summary["energy"] if r["right"]=="R"}
        subtitle=[]
        for i,a in enumerate(SHORT):
            r=reports[a]
            if r["common"]:
                subtitle.append(f"{a} {r['max_change_pct']:+.2f}%")
            for j,c in enumerate(CASES_IDS):
                q=rows[a,c]
                x=j+(i-1)*.22
                if q["change_pct"]:
                    ax.bar(x,float(q["change_pct"]),.19,color=COLORS[a],edgecolor=".27",lw=.4,zorder=3)
                else:
                    marker="x" if q["left_safe"]=="0" or q["right_safe"]=="0" else "o"
                    ax.plot(x,.055,marker=marker,mfc="none",transform=ax.get_xaxis_transform(),color=COLORS[a],ms=3)
        ax.axhline(0,color=".34",lw=.6)
        ax.set_xticks(range(12),CASES_IDS,fontsize=8)
        title=self.label("能耗变化（%）","Energy change (%)")
        if subtitle:
            title+=self.label(" · 最大变化 "," · Maximum ")+" / ".join(subtitle)
        self.axis(ax,title)
        handles=[Patch(facecolor=COLORS[a],label=a) for a in SHORT]
        handles.extend([Line2D([],[],color=".35",ls="none",marker=m,mfc="none",label=l) for m,l in
                         (("x",self.label("至少一方无安全排程","At least one method without a safe solution")),
                          ("o",self.label("未共同可靠","Below the reliability rule")))])
        f.legend(handles=handles,loc="outside lower center",ncol=3,frameon=False,fontsize=8)
        self.export(f,5)

    def incumbents(self):
        f,axes=self.make(self.label("典型流的实际安全在位改善","Delivered safe incumbents on selected flows"),(3,1),(6.5,6.7),sharex=True)
        rows=defaultdict(list)
        for r in data.read("steps"):
            rows[key(r)].append(r)
        cells={key(r):r for r in data.read("cells")}
        for ax,c in zip(axes,("N02","N08","N12")):
            counts=[]
            for a in ARMS:
                n=0
                for rep in (1,2,3):
                    cell=cells.get((c,a,rep),{})
                    values=rows[c,a,rep] if cell.get("safe")=="1" else []
                    if not values:continue
                    n+=1
                    x=[float(r["t"]) for r in values]+[float(cell["bound"])]
                    y=[float(r["J"]) for r in values]+[float(values[-1]["J"])]
                    ax.step(x,y,where="post",color=COLORS[a],ls=STYLES[a],alpha=.63,lw=1)
                    for r in values:
                        s=r["stream"]
                        if s in ("early","refine"):
                            ax.plot(float(r["t"]),float(r["J"]),marker="v" if s=="early" else "o",
                                    mfc=COLORS[a] if s=="early" else "none",mec=COLORS[a],ls="none",ms=3.8,alpha=.85)
                counts.append(n)
            title=c+" · "+self.label("总能耗（J）","Total energy (J)")
            self.axis(ax,title)
            if not any(counts):ax.set_yticks([])
            ax.text(.985,.96,self.label("成功 ","Safe ")+"/".join(map(str,counts)),ha="right",va="top",
                    transform=ax.transAxes,fontsize=8)
            ax.set(xlim=(0,61),xticks=(0,10,20,30,40,50,60))
            ax.margins(y=.24)
        axes[-1].set_xlabel(self.label("实际交付时间（s）","Actual delivery time (s)"))
        handles=[Line2D([],[],color=COLORS[a],ls=STYLES[a],marker=MARKERS[a],label=a,ms=4) for a in ARMS]
        handles.extend([Line2D([],[],color=".35",ls="none",marker="v",ms=5,label=self.label("提前调频","Early tuning")),
                        Line2D([],[],color=".35",ls="none",marker="o",mfc="none",ms=5,label=self.label("末段调频","Tail tuning"))])
        f.legend(handles=handles,loc="outside lower center",ncol=6,frameon=False,fontsize=8)
        self.export(f,6)


def main():
    configure()
    matplotlib.rcParams.update({"svg.fonttype":"none","font.size":9,"figure.facecolor":"white"})
    warnings.filterwarnings("error",message=r"Glyph .* missing")
    for language in ("zh","en"):
        f=Figures(language)
        for figure in (f.quota,f.early,f.quality,f.equal,f.coverage_energy,f.incumbents):
            figure()


if __name__=="__main__":
    main()
