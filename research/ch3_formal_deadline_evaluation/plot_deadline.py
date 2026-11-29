"""Recreate the nine bilingual deadline-study figure series from closed, verified evidence."""
import itertools
import json
import os
import time
import warnings
from pathlib import Path
from statistics import mean

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.lines import Line2D
from matplotlib.patches import Patch

from figure_deadline_data import (ARMS,CASES_BY_ID,DOMAINS,FLOWS,GROUPS,HERE,LEVELS,OUT,PARTS,TYPICAL,Data,sha_file)
import plot_energy as style
from plot_physical import NODES,NODE_COLORS,NODE_LINES,PART_COLORS,PART_HATCHES,PART_LABELS

WIDTH=155/25.4
COLOR,MARK,LINE=style.COLORS,style.MARKS,style.LINES
PAIRS=tuple(itertools.combinations(LEVELS,2))
TICK_LABELS=tuple(str(t) for t in LEVELS)


class Panels:
    def __init__(self,data,lang):
        self.d=data
        self.lang=lang
        self.dest=OUT/"figures"/lang
        self.dest.mkdir(parents=True,exist_ok=True)
        self.files=[]

    def tr(self,zh,en):
        return zh if self.lang=="zh" else en

    def xlabel(self):
        return self.tr("请求相对期限（ms）","Relative deadline (ms)")

    def deadlines(self,ax):
        ax.set(xlim=(180,420),xticks=LEVELS,xticklabels=TICK_LABELS)

    def line(self,ax,x,y,arm):
        ax.plot(x,y,color=COLOR[arm],ls=LINE[arm],marker=MARK[arm],ms=4,lw=1.2)

    def legend(self,fig,handles,n):
        fig.legend(handles=handles,loc="outside lower center",ncol=n,frameon=False,
                   handlelength=1.65,columnspacing=.85,handletextpad=.4)

    def save(self,fig,name,arms=(),kind="line"):
        if arms:self.legend(fig,style.Figures.arm_handles(self,arms,kind),min(len(arms),5))
        fig.canvas.draw()
        renderer=fig.canvas.get_renderer()
        for legend in fig.legends:
            box=legend.get_window_extent(renderer)
            assert fig.bbox.contains(*box.min) and fig.bbox.contains(*box.max),name
            assert all(not box.overlaps(ax.get_tightbbox(renderer)) for ax in fig.axes if ax.get_visible()),name
            assert all(not box.overlaps(t.get_window_extent(renderer)) for t in fig.texts if t.get_visible()),name
        for fmt in ("png","svg"):
            path=self.dest/(name+"."+fmt)
            fig.savefig(path,dpi=320,facecolor="white",metadata={"Date":None} if fmt=="svg" else {})
            self.files.append({"file":path.relative_to(OUT).as_posix(),"sha256":sha_file(path)})
        plt.close(fig)

    def missing(self,ax):
        ax.text(.5,.5,self.tr("无可用数据","No eligible data"),ha="center",va="center",color=".32",
                transform=ax.transAxes,bbox=dict(fc="white",ec="none",pad=1))

    def energy(self):
        field="J"
        avg="mean_J"
        name="01_system_energy"
        unit=self.tr("系统总能耗（J）","System energy (J)")
        for group,arms in GROUPS:
            for i in range(0,len(FLOWS),4):
                fig,axs=plt.subplots(2,2,figsize=(WIDTH,4.65),layout="constrained")
                for case,ax in zip(FLOWS[i:i+4],axs.flat):
                    observed=False
                    for j,a in enumerate(arms):
                        rr=[self.d.flow[level,case,a] for level in LEVELS]
                        values=[float(r[field]) if r[field] else np.nan for r in rr]
                        self.line(ax,LEVELS,values,a)
                        observed|=bool(np.isfinite(values).any())
                        for level,r in zip(LEVELS,rr):
                            if not r[field]:
                                ax.plot(level+(j-(len(arms)-1)/2)*5.3,.035,ms=4,color=COLOR[a],
                                        marker="x" if int(r["started"]) else "|",transform=ax.get_xaxis_transform())
                            elif int(r["safe"])==1:
                                ax.plot(level,float(r[field]),marker="o",mfc="none",mec="black",ms=7)
                    self.deadlines(ax);ax.set_title(case,loc="left")
                    if not observed:
                        self.missing(ax);ax.grid(False);ax.set_yticks([])
                for ax in axs[-1]:ax.set_xlabel(self.xlabel())
                fig.supylabel(unit)
                self.save(fig,f"{name}_{group}_{FLOWS[i]}_{FLOWS[i+3]}",arms)
            fig,ax=plt.subplots(figsize=(WIDTH,3.25),layout="constrained")
            handles=[];observed=False
            for a in arms:
                rows=[self.d.fixed[a,level] for level in LEVELS]
                cases={c for c in FLOWS if all(int(self.d.flow[level,c,a]["reliable"]) for level in LEVELS)}
                assert all(int(r["n"])==len(cases) for r in rows)
                values=[float(r[avg]) if r[avg] else np.nan for r in rows]
                for level,v in zip(LEVELS,values):
                    if cases:assert np.isclose(v,mean(float(self.d.flow[level,c,a][field]) for c in sorted(cases)))
                self.line(ax,LEVELS,values,a);observed|=bool(cases)
                handles.append(Line2D([],[],color=COLOR[a],ls=LINE[a],marker=MARK[a],lw=1.2,ms=4,label=f"{a} (n={len(cases)})"))
            self.deadlines(ax);ax.set(xlabel=self.xlabel(),ylabel=unit)
            if not observed:self.missing(ax);ax.grid(False);ax.set_yticks([])
            self.legend(fig,handles,3)
            self.save(fig,name+"_fixed_"+group)

    def savings(self):
        for a in ARMS[1:]:
            fig,axs=plt.subplots(2,3,figsize=(WIDTH,4.25),layout="constrained",sharey=True)
            axs.flat[-1].set_visible(False)
            modes=[("available",LEVELS),("triple",LEVELS),*[(f"{lo}/{hi}",(lo,hi)) for lo,hi in PAIRS]]
            for ax,(mode,levels) in zip(axs.flat,modes):
                all_common={c for c in FLOWS if all(int(self.d.pair[level,c,a]["common"]) for level in levels)}
                avgs=[];ticks=[]
                for level in levels:
                    selected=[c for c in FLOWS if int(self.d.pair[level,c,a]["common"])] if mode=="available" else sorted(all_common)
                    vals=[float(self.d.pair[level,c,a]["saving_pct"]) for c in selected]
                    val=mean(vals) if vals else np.nan;avgs.append(val)
                    if mode!="available":
                        row=self.d.fixed_pairs[a,level] if mode=="triple" else self.d.double[a,levels[0],levels[1],level]
                        assert int(row["n"])==len(vals)
                        if vals:assert np.isclose(float(row["mean_saving_pct"]),val)
                    ax.scatter([level+(FLOWS.index(c)-5.5)*1.2 for c in selected],vals,color=COLOR[a],s=11,marker=MARK[a])
                    ticks.append(str(level)+f"\nn={len(vals)}")
                ax.set_xticks(levels,ticks);ax.set_xlim(min(levels)-19,max(levels)+19)
                if np.isfinite(avgs).any():
                    ax.axhline(0,color=".45",lw=.7)
                    ax.plot(levels,avgs,color=".18",marker="D",mfc="white",ms=4,lw=.85)
                else:
                    ax.grid(False);ax.tick_params(axis="y",left=False,labelleft=False);self.missing(ax)
                title=self.tr("各期限配对","Available pairs") if mode=="available" else self.tr("三期限固定","Three-deadline set") if mode=="triple" else mode+" ms"
                ax.set_title(title,loc="left")
            fig.supylabel(self.tr(f"相对 {a} 的节能率（%）",f"Savings vs {a} (%)"))
            fig.supxlabel(self.xlabel())
            self.save(fig,"02_paired_savings_"+a)

    def coverage(self):
        ix={(int(r["deadline_ms"]),r["arm"]):r for r in self.d.tables["methods"]}
        for group,arms in GROUPS:
            fig,axs=plt.subplots(2,1,figsize=(WIDTH,4.9),layout="constrained",sharex=True)
            for ax,field,den,label in zip(axs,("safe","reliable"),(36,12),
                (self.tr("安全交付率（%）","Safe runs (%)"),self.tr("可靠任务流覆盖率（%）","Reliable flows (%)"))):
                for j,a in enumerate(arms):
                    x=np.arange(3)+(j-(len(arms)-1)/2)*.14
                    rows=[ix[level,a] for level in LEVELS];values=[100*int(r[field])/den for r in rows]
                    ax.bar(x,values,width=.13,color=COLOR[a],edgecolor=".15",linewidth=.45,hatch=style.FILLS[a])
                    for xx,r,v in zip(x,rows,values):
                        tag=r[field] if int(r["started"]) else self.tr("阻","B")
                        ax.text(xx,v+1.5,tag,ha="center",fontsize=8)
                ax.set(ylabel=label,ylim=(0,114),yticks=(0,25,50,75,100))
            axs[-1].set_xticks(range(3),TICK_LABELS);axs[-1].set_xlabel(self.xlabel())
            self.save(fig,"03_coverage_"+group,arms,"bar")

    def cohort_legend(self, fig, arms, fixed):
        handles = []
        for arm in arms:
            counts = [len(self.d.representatives(level, arm, fixed)) for level in LEVELS]
            label = f"{arm} ({counts[0]})" if fixed else f"{arm} ({'/'.join(map(str,counts))})"
            handles.append(Line2D([], [], color=COLOR[arm], ls=LINE[arm], marker=MARK[arm],
                                  lw=1.15, ms=3.5, label=label))
        self.legend(fig, handles, min(3, len(arms)))

    def frequency(self):
        states = [self.tr("活动", "Active"), self.tr("空闲", "Idle"), self.tr("切换", "Switching")]
        for domain in DOMAINS:
            indices = sorted(k for d,k in self.d.ghz if d == domain)
            ghz = [self.d.ghz[domain,k] for k in indices]
            for group, arms in GROUPS:
                for cohort in ("available", "fixed"):
                    fixed = cohort == "fixed"
                    fig, axes = plt.subplots(3, 3, figsize=(WIDTH, 5.0), layout="constrained",
                                             sharex=True, sharey="row")
                    for col,level in enumerate(LEVELS):
                        observed = False
                        for arm in arms:
                            cases = self.d.representatives(level, arm, fixed)
                            if not cases:
                                continue
                            matrix = np.mean([self.d.frequency[level,c,arm,domain] for c in cases], axis=0)
                            assert np.isclose(matrix.sum(), 100, rtol=0, atol=1e-6)
                            for row, ax in enumerate(axes[:,col]):
                                self.line(ax, ghz, matrix[row], arm)
                            observed = True
                        axes[0,col].set_title(f"{level} ms")
                        for row, ax in enumerate(axes[:,col]):
                            if not observed:
                                self.missing(ax)
                            if col == 0:
                                ax.set_ylabel(states[row])
                            ax.set_xticks(ghz if len(ghz) < 5 else [ghz[i] for i in (0,3,6,9)])
                    for row in axes:
                        peaks = [float(np.max(line.get_ydata())) for ax in row for line in ax.lines]
                        top = max(peaks, default=0)
                        row[0].set_ylim(0, top*1.06 if top>0 else 1)
                    axes[-1,1].set_xlabel(domain.upper()+self.tr(" 频档（GHz）", " OPP (GHz)"))
                    fig.supylabel(self.tr("占统计时域的比例（%）", "Share of horizon (%)"))
                    self.cohort_legend(fig, arms, fixed)
                    self.save(fig, f"04_frequency_{domain}_{cohort}_{group}")

    def response(self):
        labels = [self.tr("响应时间（ms）", "Response time (ms)"), self.tr("期限余量（ms）", "Deadline slack (ms)"),
                  self.tr("响应时间 / 期限（%）", "Response / deadline (%)"),
                  self.tr("余量 / 期限（%）", "Slack / deadline (%)")]
        for group, arms in GROUPS:
            for cohort in ("available", "fixed"):
                fixed = cohort == "fixed"
                fig, axes = plt.subplots(4, 3, figsize=(WIDTH, 6.8), layout="constrained", sharey=True)
                for col,level in enumerate(LEVELS):
                    observed = False
                    for arm in arms:
                        cases = self.d.representatives(level, arm, fixed)
                        if not cases:
                            continue
                        arr = np.concatenate([self.d.requests[level,c,arm] for c in cases])
                        for row,ax in enumerate(axes[:,col]):
                            x,count = np.unique(arr[:,row], return_counts=True)
                            if row >= 2:
                                x *= 100
                            y = np.cumsum(count)*100/len(arr)
                            xmax = 405 if row < 2 else 102
                            ax.step(np.r_[0,x,xmax], np.r_[0,y,100], where="post", lw=.96,
                                    ls=LINE[arm], color=COLOR[arm])
                            marks = np.searchsorted(y, [25,50,75])
                            ax.plot(x[marks], y[marks], ls="none", marker=MARK[arm], color=COLOR[arm], ms=2.8)
                        observed = True
                    axes[0,col].set_title(f"{level} ms")
                    for row,ax in enumerate(axes[:,col]):
                        bound = [level,0,100,0][row]
                        ax.axvline(bound, color=".34", lw=.8, ls=":", zorder=0)
                        ax.set(xlim=(-5,405) if row<2 else (-2,102), ylim=(-2,103), yticks=(0,50,100))
                        ax.set_xticks((0,200,400) if row<2 else (0,50,100))
                        if not observed:
                            self.missing(ax)
                        if col == 1:
                            ax.set_xlabel(labels[row])
                fig.supylabel(self.tr("请求累计比例（%）", "Cumulative requests (%)"))
                self.cohort_legend(fig, arms, fixed)
                self.save(fig, f"05_response_{cohort}_{group}")

    def peaks(self):
        for cohort,rows in (("safe",[r for r in self.d.tables["cells"] if r["safe"]=="1"]),("failed",self.d.tables["failed_candidates"])):
            for group,arms in GROUPS:
                fig,ax=plt.subplots(figsize=(WIDTH,3.7),layout="constrained")
                ax.axhline(80,color=".3",ls="--",lw=.9)
                for j,a in enumerate(arms):
                    for i,level in enumerate(LEVELS):
                        vals=[float(r["peak_C"]) for r in rows if int(r["deadline_ms"])==level and r["arm"]==a and r["peak_C"]]
                        pos=i+(j-(len(arms)-1)/2)*.15
                        if vals:
                            lo,q1,med,q3,hi=np.percentile(vals,[0,25,50,75,100])
                            ax.vlines(pos,lo,hi,color=COLOR[a],lw=.9);ax.vlines(pos,q1,q3,color=COLOR[a],lw=3)
                            ax.plot(pos,med,color=COLOR[a],marker=MARK[a],ms=4)
                        else:ax.plot(pos,.035,color=COLOR[a],marker="x",ms=4,transform=ax.get_xaxis_transform())
                ax.set(xlim=(-.5,2.5),xticks=range(3),xticklabels=TICK_LABELS,xlabel=self.xlabel(),
                       ylabel=self.tr("连续峰温上界（°C）","Peak upper bound (°C)"))
                self.save(fig,"06_peak_"+cohort+"_"+group,arms)

    def components(self):
        for case in TYPICAL:
            fig,axes=plt.subplots(3,1,figsize=(WIDTH,5.75),layout="constrained",sharey=True)
            for level,ax in zip(LEVELS,axes):
                rows=[self.d.rep[level,case,a] for a in ARMS];pos=np.zeros(len(ARMS));neg=pos.copy()
                for i,k in enumerate(PARTS):
                    col=k
                    vals=np.array([float(r[col]) if r["J"] else 0. for r in rows])
                    ax.bar(range(len(ARMS)),vals,bottom=np.where(vals<0,neg,pos),width=.58,color=PART_COLORS[i],
                           edgecolor=".2",linewidth=.5,hatch=PART_HATCHES[i],label=self.tr(*PART_LABELS[i]))
                    pos+=np.maximum(vals,0);neg+=np.minimum(vals,0)
                for j,r in enumerate(rows):
                    if r["J"]:
                        v=float(r["J"])
                        assert np.isclose(pos[j]+neg[j],v)
                        ax.plot(j,v,marker="_",color="black",ms=8)
                    else:ax.plot(j,.035,marker="x",color=".2",ms=4,transform=ax.get_xaxis_transform())
                ax.set_xticks(range(7),ARMS)
                ax.axvline(4.5,color=".55",ls=":",lw=.8);ax.set_title(f"{level} ms",loc="left")
            fig.supylabel(self.tr("系统能耗（J）","System energy (J)"))
            h,_=axes[0].get_legend_handles_labels()
            h.append(Line2D([],[],marker="_",ls="none",color="black",ms=8,label=self.tr("系统总计","System total")))
            self.legend(fig,h,3)
            self.save(fig,"07_components_"+case)


    def physical(self):
        for case in TYPICAL:
            obj=CASES_BY_ID[case]
            for group,arms in GROUPS:
                fig,axes=plt.subplots(len(arms),3,figsize=(WIDTH,len(arms)*1.03+1.12),
                                      layout="constrained",sharex=True,sharey=True,squeeze=False)
                for i,a in enumerate(arms):
                    for j,level in enumerate(LEVELS):
                        ax=axes[i,j];p=self.d.schedule(level,case,a)
                        ax.axhline(80,color=".25",lw=.7,ls="--")
                        if not i:ax.set_title(f"{level} ms")
                        if j==0:ax.set_ylabel(a)
                        if p is None:self.missing(ax);continue
                        trace=p.trace
                        x=np.r_[trace[0,0],trace[:,1]]/10000
                        y=np.vstack((trace[:1,14:18],trace[:,18:22]))
                        for k in range(4):ax.plot(x,y[:,k],color=NODE_COLORS[k],ls=NODE_LINES[k],lw=.85)
                axes[0,0].set_xlim(0,(len(obj["word"])+.401))
                axes[-1,1].set_xlabel(self.tr("排程执行时间（s）","Schedule time (s)"))
                fig.supylabel(self.tr("节点温度（°C）","Node temperature (°C)"))
                hh=[Line2D([],[],color=NODE_COLORS[k],ls=NODE_LINES[k],label=n,lw=1) for k,n in enumerate(NODES)]
                self.legend(fig,hh,4);self.save(fig,f"08_thermal_{case}_{group}")
            for a in ARMS:
                selected=[self.d.schedule(level,case,a) for level in LEVELS]
                if any(p is not None for p in selected):
                    self.schedule_views(case,a,selected)

    def schedule_views(self,case,arm,selected):
        q=CASES_BY_ID[case]
        change=next(i for i in range(1,len(q["word"])) if q["word"][i]!=q["word"][i-1])
        stages=[(self.tr("前处理","Preprocess"),"#53798e",""),(self.tr("推理","Inference"),"#b79b77","//"),
                (self.tr("后处理","Postprocess"),"#78948a","..")]
        fc=("#2e5168","#795c45","#586c60")
        fs=("-","--",":")
        for mode,lo,hi in (("full",0,(len(q["word"])+.401)),("detail",change-.05,change+.05)):
            fig,axes=plt.subplots(3,2,figsize=(WIDTH,5.45),layout="constrained",sharex=True,
                                  gridspec_kw={"width_ratios":(1.12,1)})
            for i,(level,p) in enumerate(zip(LEVELS,selected)):
                ax,bx=axes[i]
                ax.set(xlim=(lo,hi),ylim=(3.6,-.6),yticks=range(4),yticklabels=NODES)
                bx.set(ylim=(0,max(self.d.ghz.values())*1.08),ylabel=self.tr("频率（GHz）","Frequency (GHz)"))
                lev=f"{level} ms"
                ax.set_title(f"{lev}  ·  "+self.tr("阶段执行","Task stages"),loc="left")
                bx.set_title(f"{lev}  ·  "+self.tr("调频域","Clock domains"),loc="left")
                for axis in (ax,bx):
                    if mode=="full":
                        for k in range(1,len(q["word"])+1):axis.axvline(k,lw=.55,ls=":",color=".6",zorder=0)
                    else:axis.axvline(change,lw=.8,ls=":",color=".45",zorder=0)
                if p is None:self.missing(ax);self.missing(bx);continue
                for j,segments in enumerate(p.units):
                    for stage,(_,color,hatch) in enumerate(stages):
                        bars=[(s/10000,(e-s)/10000) for s,e,k,op in segments if op%3==stage and s/10000<hi and e/10000>lo]
                        if bars:
                            edges=".18" if mode=="detail" else "none"
                            ax.broken_barh(bars,(j-.34,.68),facecolors=color,edgecolors=edges,
                                           linewidths=.45 if mode=="detail" else 0,hatch=hatch)
                for j,domain in enumerate(DOMAINS):
                    ticks,freq=p.clocks[domain]
                    bx.step(ticks,freq,where="post",color=fc[j],ls=fs[j],lw=1.15)
                    if mode=="detail":
                        for start,end,d,_,_ in p.switches:
                            if d==j and start/10000<hi and end/10000>lo:
                                y=(j+.25)/3
                                bx.plot([start/10000,end/10000],[y,y],lw=2.5,color=fc[j],solid_capstyle="butt",
                                        transform=bx.get_xaxis_transform())
            axes[-1,0].set_xlabel(self.tr("排程执行时间（s）","Schedule time (s)"))
            axes[-1,1].set_xlabel(self.tr("排程执行时间（s）","Schedule time (s)"))
            h=[Patch(facecolor=co,hatch=ha,edgecolor=".3",label=lab) for lab,co,ha in stages]
            h.extend(Line2D([],[],ls=fs[j],color=fc[j],lw=1.2,label=("CPU1+CPU2","GPU","NPU")[j]) for j in range(3))
            self.legend(fig,h,3)
            self.save(fig,f"08_schedule_{case}_{arm}_{mode}")

    def anytime(self):
        for group,arms in GROUPS:
            fig,axs=plt.subplots(3,1,figsize=(WIDTH,4.85),layout="constrained",sharex=True,sharey=True)
            for level,ax in zip(LEVELS,axs):
                for a in arms:
                    first=sorted(v[0][0] for (pct,c,aa,rep),v in self.d.runs.items() if level==pct and aa==a and v)
                    ax.step([0,*first,60],100*np.array([0,*range(1,len(first)+1),len(first)])/36,
                            where="post",color=COLOR[a],ls=LINE[a],lw=1.15)
                ax.set_title(f"{level} ms",loc="left")
                ax.set(xlim=(0,60),ylim=(-3,104),yticks=(0,50,100))
            fig.supylabel(self.tr("安全交付率（%）","Safe runs (%)"));axs[-1].set_xlabel(self.tr("求解时间（s）","Solver time (s)"))
            self.save(fig,"09_anytime_coverage_"+group,arms)
            for case in TYPICAL:
                fig,axes=plt.subplots(3,3,figsize=(WIDTH,5.05),layout="constrained",sharex=True,sharey=True)
                for i in (1,2,3):
                    for j,level in enumerate(LEVELS):
                        ax=axes[i-1,j];hit=False
                        for a in arms:
                            points=self.d.runs.get((level,case,a,i),[])
                            if not points:continue
                            ts,ys=zip(*points);ax.step([*ts,60],[*ys,ys[-1]],where="post",ls=LINE[a],color=COLOR[a],lw=1.1)
                            ax.plot(ts[0],ys[0],color=COLOR[a],marker=MARK[a],ms=3);hit=True
                        if not hit:self.missing(ax)
                        if i==1:ax.set_title(f"{level} ms")
                        if j==0:ax.set_ylabel(self.tr("重复 ","Repeat ")+str(i))
                        ax.set(xlim=(0,60),xticks=(0,30,60))
                fig.supylabel(self.tr("在位安全能耗（J）","Incumbent energy (J)"))
                axes[-1,1].set_xlabel(self.tr("求解时间（s）","Solver time (s)"))
                self.save(fig,f"09_anytime_{case}_{group}",arms)
        self.outcomes()

    def outcomes(self):
        fig,axes=plt.subplots(3,1,figsize=(WIDTH,6.45),layout="constrained",sharex=True)
        for case,ax in zip(TYPICAL,axes):
            for col,(level,rep) in enumerate(itertools.product(LEVELS,(1,2,3))):
                for row,a in enumerate(ARMS):
                    key=level,case,a,rep;cell=self.d.cell.get(key)
                    marker={"success":"o","failed":"x","blocked":"_"}[self.d.census[key]]
                    ax.plot(col,row,marker=marker,ms=4,color="#233e48",ls="none")
                    if cell:
                        assert cell["stop"] in ("natural","wall")
                        if cell["stop"]=="wall":ax.plot(col,row,marker="s",ms=8,mfc="none",mec=".25",ls="none")
            for x in (2.5,5.5):ax.axvline(x,color=".55",lw=.6)
            ax.axhline(4.5,color=".55",ls=":",lw=.65)
            ax.set(xlim=(-.6,8.6),ylim=(6.65,-.65),yticks=range(7),yticklabels=ARMS);ax.set_title(case,loc="left")
            top=ax.secondary_xaxis("top");top.set_xticks((1,4,7),[f"{level} ms" for level in LEVELS]);top.tick_params(length=0,pad=2)
            top.spines["top"].set_visible(False)
        axes[-1].set_xticks(range(9),["1","2","3"]*3);axes[-1].set_xlabel(self.tr("重复编号","Repeat"))
        hh=[Line2D([],[],color="#233e48",ls="none",marker=m,ms=4,label=self.tr(zh,en))
            for m,zh,en in (("o","有安全解","Safe schedule"),("x","无安全解","No safe schedule"),("_","未执行","Blocked"))]
        hh.append(Line2D([],[],ls="none",marker="s",ms=8,mec=".25",mfc="none",label=self.tr("达到时限","Time limit reached")))
        self.legend(fig,hh,4);self.save(fig,"09_anytime_outcomes")


def main():
    start=time.perf_counter();cpu=time.process_time()
    fonts=style.configure()
    warnings.filterwarnings("error",message=r"Glyph .* missing from font")
    warnings.filterwarnings("error",message=r"constrained_layout not applied.*")
    data=Data()
    files=[]
    for lang in ("zh","en"):
        panels=Panels(data,lang)
        panels.energy()
        panels.savings()
        panels.coverage()
        panels.frequency()
        panels.response()
        panels.peaks()
        panels.components()
        panels.physical()
        panels.anytime()
        files.extend(panels.files)
    manifest=dict(files=files,source_sha256={os.path.relpath(p,OUT).replace(os.sep,"/"):sha_file(p) for p in sorted(data.sources)},
                  fonts=fonts,png_dpi=320,page_width_mm=155,reconstructed_representatives=len(data.physical),
                  cpu_s=time.process_time()-cpu,wall_s=time.perf_counter()-start)
    (OUT/"figures/manifest.json").write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+"\n",encoding="utf8")



if __name__=="__main__":
    from figure_deadline_data import record_resources
    record_resources("draw", main)
