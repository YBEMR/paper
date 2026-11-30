"""Eight bilingual paper figure groups."""
from collections import defaultdict
from hashlib import file_digest
from statistics import mean,median
from pathlib import Path
import sys
import time
import warnings

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.patches import Patch

import analyze as a
from formal_data import dump,read
from plot_energy import configure

OUT=a.OUT
ARMS=a.ARMS
FILES=("01_coverage","02_first_safe","03_equal_budget_energy","04_long_gap","05_attainment",
       "06_matched_time","07_incumbents","08_stage_cost")
COLORS=("#284d64","#658e85","#8f795c","#776283","#9f837b","#497086","#9a693e","#8a969a","#637e68")
HATCH=("","//","xx","..","--","oo","\\\\","++","//")
ORDER=("Ch4","Ch3-20","Ch3-60","C2","GA","Zhou-P1","Li-P1","ZQ","LQ")


class Pages:
    def __init__(self,language):
        self.zh=language=="zh"
        self.directory=OUT/"figures"/language
        self.directory.mkdir(parents=True,exist_ok=True)
        self.f=[]
        self.method={r["arm"]:r for r in read("methods")}
        self.cells=read("cells")
        self.flow={(r["case"],r["arm"]):r for r in read("flow_results")}
        self.targets=read("target_deliveries")
        self.steps=a.index(read("steps"))
        self.times=read("stage_ledger")

    def t(self,zh,en):
        return zh if self.zh else en

    def figure(self,*a,**kw):
        return plt.subplots(*a,figsize=kw.pop("figsize",(155/25.4,3.4)),layout="constrained",**kw)

    def export(self,fig,n):
        fig.canvas.draw()
        for legend in fig.legends:
            box=legend.get_window_extent(fig.canvas.get_renderer())
            assert all(not box.overlaps(ax.get_tightbbox(fig.canvas.get_renderer())) for ax in fig.axes),FILES[n]
        for fmt in ("svg","png"):
            f=self.directory/(FILES[n]+"."+fmt)
            fig.savefig(f,dpi=320,facecolor="white",metadata={"Date":None} if fmt=="svg" else {})
            with f.open("rb") as stream:
                self.f.append(dict(file=f.relative_to(OUT).as_posix(),sha256=file_digest(stream,"sha256").hexdigest()))
        plt.close(fig)

    def order(self,ax,names=ORDER,ticks=None):
        ax.set_xticks(range(len(names)),ticks if ticks else names,rotation=28 if len(names)>5 else 0,ha="right" if len(names)>5 else "center")

    def coverage(self):
        fig,ax=self.figure()
        n=[int(self.method[a]["reliable"]) for a in ORDER]
        for i,m in enumerate(n):
            h=100*m/12
            ax.bar(i,h,color=COLORS[i],edgecolor=".22",linewidth=.5,hatch=HATCH[i])
            ax.text(i,h+2,f"{m}/12",ha="center",fontsize=8.5)
        self.order(ax)
        ax.set(ylabel=self.t("可靠覆盖率（%）","Reliable coverage (%)"),ylim=(0,114),yticks=(0,25,50,75,100))
        self.export(fig,0)

    def first(self):
        fig,ax=self.figure()
        for i,arm in enumerate(ORDER):
            rows=[float(r["first_s"]) for r in self.cells if r["arm"]==arm and r["first_s"]]
            if rows:
                ax.boxplot(rows,positions=[i],widths=.52,manage_ticks=False,
                    patch_artist=True,boxprops=dict(facecolor=COLORS[i],hatch=HATCH[i],alpha=.54),
                    medianprops=dict(color=".17"),flierprops=dict(marker=".",markersize=4,markeredgecolor=COLORS[i]))
            else:ax.plot(i,1,"x",color=".3")
        self.order(ax,ticks=[f'{a}\n{self.method[a]["safe"]}/36' for a in ORDER])
        ax.set_ylabel(self.t("首个安全解交付时间（s）","First safe delivery (s)"))
        self.export(fig,1)

    def energy(self):
        fig,axes=self.figure(2,2,sharex=True,figsize=(155/25.4,4.45))
        short=[a for a in ORDER if a!="Ch3-60"]+["Ch3-60@20"]
        for ax,w in zip(axes.flat,(8,10,12,16)):
            cases=[c for c in a.REG if a.REG[c]["windows"]==w]
            for i,arm in enumerate(short):
                for j,c in enumerate(cases):
                    row=self.flow[c,arm];p=i+(j-1)*.16
                    if row["J"]:
                        ax.plot(p,float(row["J"]),marker=("o","s","^")[j],ms=4.3,ls="none",color=COLORS[i],
                                mfc=COLORS[i] if row["reliable"]=="1" else "white")
                    else:ax.plot(p,.045,"x",transform=ax.get_xaxis_transform(),color=".35",ms=3)
            ax.set_title(str(w)+" s",loc="left")
        for ax in axes[-1]:self.order(ax,short)
        fig.supylabel(self.t("任务流总能耗（J）","Total flow energy (J)"))
        fig.legend(handles=[plt.Line2D([],[],marker=m,color=".25",ls="none",label=self.t(z,e))
                    for m,z,e in (("o","轻载为主","Light-dominant"),("s","轻重均衡","Balanced"),("^","重载为主","Heavy-dominant"))],
                   loc="outside lower center",ncol=3,frameon=False)
        self.export(fig,2)

    def gap(self):
        fig,ax=self.figure()
        rows={r["case"]:r for r in read("energy_pairs") if r["other"]=="Ch3-60"}
        for i,c in enumerate(a.REG):
            r=rows[c]
            if r["gap_pct"]:ax.bar(i,float(r["gap_pct"]),width=.62,color=COLORS[0],edgecolor=".24")
            else:ax.plot(i,.08,"x",transform=ax.get_xaxis_transform(),color=".35")
        ax.axhline(0,color=".35",lw=.7)
        ax.axhline(1,color=".35",lw=.8,ls="--",label=self.t("1% 参考线","1% reference"))
        ax.set_ylabel(self.t("相对长预算第三章的能耗变化（%）","Energy change vs Ch3-60 (%)"))
        ax.set_xticks(range(12),list(a.REG));fig.legend(loc="outside lower center",frameon=False)
        self.export(fig,3)

    def attainment(self):
        fig,(a0,a1)=self.figure(2,1,figsize=(155/25.4,4.65))
        for i,arm in enumerate(ORDER):
            counts=[sum(r["arm"]==arm and r["tolerance_pct"]==str(d) and bool(r["first_s"]) for r in self.targets) for d in a.DELTAS]
            a0.bar(i,100*counts[1]/36,color=COLORS[i],hatch=HATCH[i],edgecolor=".25")
            a0.text(i,100*counts[1]/36+2,f"{counts[1]}/36",ha="center",fontsize=8)
            a1.plot(a.DELTAS,np.array(counts)*100/36,color=COLORS[i],ls=("-", "--", "-.",":")[i%4],
                    marker=("o","s","^","D","v")[i%5],ms=3,label=arm)
        self.order(a0)
        a0.set(title=self.t("1% 容差","1% tolerance"),ylim=(0,115))
        a1.set(xticks=a.DELTAS,xlabel=self.t("容差（%）","Tolerance (%)"),ylim=(0,105))
        fig.supylabel(self.t("高质量安全解达标率（%）","Target attainment (%)"))
        fig.legend(loc="outside lower center",ncol=5,frameon=False,fontsize=8)
        self.export(fig,4)

    def matched(self):
        fig,axes=self.figure(1,2,figsize=(155/25.4,3.9),sharey=True)
        rows=read("target_pairs")
        names=[x for x in ORDER if x!="Ch4"]
        for i,arm in enumerate(names):
            selected=[r for r in rows if r["other"]==arm and r["tolerance_pct"]=="1" and r["outcome"]=="both"]
            for ax,field in zip(axes,("saved_s","speedup")):
                v=[float(r[field]) for r in selected]
                if v:
                    ax.scatter(v,[i+(j-(len(v)-1)/2)*.011 for j in range(len(v))],s=12,color=COLORS[0],alpha=.68)
                    ax.plot(median(v),i,"D",mfc="white",mec=".15",ms=5)
                else:ax.plot(.08,i,"x",transform=ax.get_yaxis_transform(),color=".35")
            names[i]=f"{arm} (n={len(selected)})"
        axes[0].set_yticks(range(len(names)),names);axes[0].invert_yaxis()
        for ax,v,label in zip(axes,(0,1),(self.t("配对节时（s）","Paired time saved (s)"),self.t("配对加速比","Paired speedup"))):
            ax.axvline(v,color=".4",lw=.8);ax.set_xlabel(label)
        fig.suptitle(self.t("双方均达到 1% 目标","Both runs reach the 1% target"))
        self.export(fig,5)

    def incumbent(self):
        fig,axes=self.figure(2,2,figsize=(155/25.4,4.6),sharex=True)
        arms=("Ch4","Ch3-20","Ch3-60","GA","C2")
        styles=("-", "--", "-.",":",(0,(5,2,1,2)))
        for ax,case in zip(axes.flat,("N02","N08","N10","N12")):
            for i,arm in enumerate(arms):
                cap=60 if arm=="Ch3-60" else 20
                for rep in (1,2,3):
                    rows=self.steps[case,arm,rep]
                    if rows:
                        ts=[float(r["t"]) for r in rows];ys=[float(r["J"]) for r in rows]
                        ax.step([*ts,cap],[*ys,ys[-1]],where="post",lw=1.05,ls=styles[i],color=COLORS[i],alpha=.85)
            ax.axvline(20,color=".6",lw=.65);ax.set_title(case,loc="left")
        for ax in axes[-1]:ax.set_xlabel(self.t("求解时间（s）","Solver time (s)"))
        fig.supylabel(self.t("在位安全能耗（J）","Incumbent safe energy (J)"))
        fig.legend(handles=[plt.Line2D([],[],color=COLORS[i],ls=styles[i],label=arm) for i,arm in enumerate(arms)],
                   ncol=5,loc="outside lower center",frameon=False)
        self.export(fig,6)

    def costs(self):
        fig,axes=self.figure(1,2,figsize=(155/25.4,3.35))
        parts=(("init","实例","Instance"),("construct_score","构造打分","Construction"),
               ("certify_write","认证写盘","Certificate and I/O"),("early_refine","提前调频","Early refinement"),
               ("tail_refine","末段调频","Tail refinement"),("other","其他","Other"))
        arms=("Ch4","Ch3-20")
        selected=[[r for r in self.times if r["arm"]==arm] for arm in arms]
        for index,ax in enumerate(axes):
            bottom=np.zeros(2)
            for i,(key,zh,en) in enumerate(parts):
                v=np.array([mean(float(r[key]) if index==0 else 100*float(r[key])/float(r["wall_s"])
                                 for r in rows) if rows else 0 for rows in selected])
                ax.bar(range(2),v,bottom=bottom,color=COLORS[i],hatch=HATCH[i],edgecolor=".25",linewidth=.45)
                bottom+=v
            self.order(ax,arms)
        axes[0].set_ylabel(self.t("平均阶段耗时（s）","Mean stage time (s)"));axes[1].set_ylabel(self.t("平均耗时占比（%）","Mean share (%)"))
        fig.legend(handles=[Patch(facecolor=COLORS[i],hatch=HATCH[i],label=self.t(zh,en)) for i,(_,zh,en) in enumerate(parts)],
                   ncol=3,loc="outside lower center",frameon=False,fontsize=8)
        self.export(fig,7)

    def draw(self):
        for n in (self.coverage,self.first,self.energy,self.gap,self.attainment,self.matched,self.incumbent,self.costs):n()


if __name__=="__main__":
    warnings.filterwarnings("error",message=r"Glyph .* missing from font")
    start=time.perf_counter()
    fonts=configure()
    files=[]
    for lang in ("zh","en"):
        pages=Pages(lang);pages.draw();files+=pages.f
    sources={}
    for f in sorted((OUT/"tables").glob("*.csv")):
        with f.open("rb") as p:sources[f.relative_to(OUT).as_posix()]=file_digest(p,"sha256").hexdigest()
    dump(OUT/"figures/manifest.json",dict(files=files,source_sha256=sources,fonts=fonts,png_dpi=320,wall_s=time.perf_counter()-start))
