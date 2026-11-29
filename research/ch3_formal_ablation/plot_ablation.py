"""Seven bilingual ablation figure series built from the closed formal evidence."""
import itertools
import json
import os
import tempfile
import time
import warnings
from fractions import Fraction
from pathlib import Path
from statistics import mean,median

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.lines import Line2D
from matplotlib.patches import Patch

from ablation_figure_data import (ARMS,CASE,COMPARISONS,DOMAINS,FLOWS,FULL,GROUPS,HERE,OUT,PARTS,TYPICAL,
                                  Data,file_hash)
import plot_energy as style
from plot_physical import NODE_COLORS,NODE_LINES,NODES,PART_COLORS,PART_HATCHES,PART_LABELS

WIDTH=155/25.4
COLORS=dict(zip(ARMS,("#204563","#567e75","#8b6638","#78658e","#515151","#357c94","#8a5f58","#697e42","#604e70")))
MARKS=dict(zip(ARMS,("o","s","^","D","v","P","X","h","<")))
LINES=dict(zip(ARMS,("-","--",":","-.",(0,(4,1,1,1,1,1)),(0,(5,2)),"--",":","-.")))
HATCH=dict(zip(ARMS,("","//","..","xx","\\\\","++","oo","--","**")))


class Panels:
    def __init__(self,data,lang):
        self.d=data
        self.lang=lang
        self.dest=OUT/"figures"/lang
        self.dest.mkdir(exist_ok=True,parents=True)
        self.files=[]

    def tr(self,zh,en):return zh if self.lang=="zh" else en

    def legend(self,fig,handles,n=3):
        if handles:fig.legend(handles=handles,loc="outside lower center",ncol=n,frameon=False,
                              handlelength=1.65,columnspacing=.85,handletextpad=.35,fontsize=8.5)

    def arm_handles(self,arms,lines=True):
        return [Line2D([],[],color=COLORS[a],ls=LINES[a] if lines else "none",marker=MARKS[a],ms=4,lw=1.1,label=a) for a in arms]

    def save(self,fig,name):
        fig.canvas.draw();rend=fig.canvas.get_renderer()
        for leg in fig.legends:
            box=leg.get_window_extent(rend)
            assert fig.bbox.contains(*box.min) and fig.bbox.contains(*box.max),name
            assert all(not box.overlaps(ax.get_tightbbox(rend)) for ax in fig.axes if ax.get_visible()),name
            assert all(not box.overlaps(t.get_window_extent(rend)) for t in fig.texts if t.get_visible()),name
        for fmt in ("png","svg"):
            path=self.dest/(name+"."+fmt)
            fig.savefig(path,facecolor="white",dpi=320,metadata={"Date":None} if fmt=="svg" else {})
            self.files.append(dict(file=path.relative_to(OUT).as_posix(),sha256=file_hash(path)))
        plt.close(fig)

    def blank(self,ax,zh="未获得安全排程",en="No safe schedule"):
        ax.text(.5,.48,self.tr(zh,en),color=".32",ha="center",va="center",transform=ax.transAxes,
                bbox=dict(fc="white",ec="none",pad=1))

    def energy(self):
        for group,arms in GROUPS:
            for i in (0,6):
                cases=FLOWS[i:i+6]
                fig,(ax,nax)=plt.subplots(2,1,figsize=(WIDTH,4.5),layout="constrained",sharex=True,
                    gridspec_kw={"height_ratios":[2.2,1]})
                for j,a in enumerate(arms):
                    for k,c in enumerate(cases):
                        values=self.d.values(c,a)
                        x=k+(j-(len(arms)-1)/2)*.10
                        if values:
                            ax.vlines(x,min(values),max(values),color=COLORS[a],lw=.85)
                            ax.plot(x,median(values),color=COLORS[a],marker=MARKS[a],ms=4.4)
                        else:ax.plot(x,.035,marker="x",ms=3.5,color=COLORS[a],transform=ax.get_xaxis_transform())
                        nax.text(k,j,str(len(values)),ha="center",va="center",fontsize=8)
                ax.set_ylabel(self.tr("系统总能耗（J）","System energy (J)"))
                ax.set_xlim(-.48,len(cases)-.52)
                nax.set(yticks=range(len(arms)),yticklabels=arms,ylim=(len(arms)-.45,-.55),xticks=range(len(cases)),xticklabels=cases)
                nax.set_title(self.tr("成功重复数（共 3 次）","Successful runs (of 3)"),loc="left",fontsize=9)
                nax.tick_params(axis="y",length=0,labelsize=8)
                nax.grid(False);nax.spines["left"].set_visible(False)
                self.legend(fig,self.arm_handles(arms,False),min(3,len(arms)))
                self.save(fig,f"01_system_energy_{group}_{cases[0]}_{cases[-1]}")

    def gains(self,only_group=None):
        for group,contrasts in COMPARISONS:
            if only_group and group!=only_group:continue
            individual=group=="supp"
            digits=4 if individual else 2
            fig,axes=plt.subplots(len(contrasts),1,figsize=(WIDTH,len(contrasts)*(1.12 if individual else .94)+1.0),
                                   layout="constrained",sharex=not individual)
            for ax,(good,bad) in zip(axes,contrasts):
                vals=self.d.savings(good,bad)
                sig=good+self.tr(" 对 "," vs ")+bad
                ax.set_title(sig,loc="left",fontsize=8.7)
                ax.set(ylim=(-.52,1.05),yticks=[])
                ax.axvline(0,color=".5",lw=.75,ls="--")
                if vals:
                    for c,v in vals.items():
                        ax.scatter(v,(FLOWS.index(c)-5.5)*.055,color=COLORS[bad],marker=MARKS[bad],s=16,zorder=3)
                    avg,med=mean(vals.values()),median(vals.values())
                    ax.plot(avg,.43,marker="D",mec=".15",mfc="white",ms=4.5,ls="none")
                    ax.plot(med,-.41,marker="|",ms=7,color=".1",ls="none")
                    tag=self.tr(f"均值 {avg:.{digits}f}%　中位数 {med:.{digits}f}%　n = {len(vals)}",
                                f"Mean {avg:.{digits}f}%   median {med:.{digits}f}%   n = {len(vals)}")
                else:tag=self.tr("无共同可靠流，n = 0","No common reliable flows, n = 0")
                ax.text(.995,.94,tag,transform=ax.transAxes,ha="right",va="top",fontsize=8,
                        bbox=dict(fc="white",ec="none",pad=.5))
                ax.spines["left"].set_visible(False);ax.grid(False)
            axes[-1].set_xlabel(self.tr("保留机制的相对节能收益（%）","Energy savings with the mechanism (%)"))
            if individual:
                axes[-1].set_xlabel(self.tr("保留机制的相对节能收益（%，各行刻度独立）",
                                            "Energy savings with the mechanism (%, row-specific scales)"))
            self.save(fig,"02_mechanism_gains_"+group)

    def coverage(self):
        fig,axs=plt.subplots(1,2,figsize=(WIDTH,4.08),layout="constrained",sharey=True)
        for ax,den,field in zip(axs,(36,12),("safe","reliable")):
            for i,a in enumerate(ARMS):
                n=int(self.d.methods[a][field]);p=100*n/den
                ref=sum(len(self.d.values(c,a)) if field=="safe" else len(self.d.values(c,a))>=2 for c in FLOWS)
                assert n==ref
                ax.barh(i,p,color=COLORS[a],edgecolor=".2",hatch=HATCH[a],height=.6,lw=.5)
                ax.text(p+1.0,i,str(n),fontsize=8,va="center")
            ax.set(xlim=(0,115),xticks=(0,25,50,75,100),yticks=range(9),yticklabels=ARMS,ylim=(8.6,-.6))
            ax.axhline(5.5,color=".6",ls=":",lw=.65)
            ax.set_xlabel(self.tr("安全运行（%）","Safe runs (%)") if den==36 else self.tr("可靠流（%）","Reliable flows (%)"))
        self.save(fig,"03_safety_coverage")

    def anytime(self):
        for group,arms in GROUPS:
            fig,ax=plt.subplots(figsize=(WIDTH,3.15),layout="constrained")
            for a in arms:
                times=sorted(p[0][0] for (c,b,i),p in self.d.steps.items() if b==a and p)
                ax.step([0,*times,60],100*np.array([0,*range(1,len(times)+1),len(times)])/36,
                        where="post",lw=1.15,ls=LINES[a],color=COLORS[a])
            ax.set(xlim=(0,60),ylim=(-2,104),xlabel=self.tr("求解时间（s）","Solver time (s)"),
                   ylabel=self.tr("安全交付率（%）","Safe runs (%)"))
            self.legend(fig,self.arm_handles(arms),3);self.save(fig,"04_coverage_time_"+group)
        for c in FLOWS:
            fig,axes=plt.subplots(3,2,figsize=(WIDTH,5.1),layout="constrained",sharex=True,sharey=True)
            for i in (1,2,3):
                for j,(group,arms) in enumerate(GROUPS):
                    ax=axes[i-1,j];n=0
                    for a in arms:
                        p=self.d.steps.get((c,a,i),[])
                        if not p:continue
                        ts,ys=zip(*p);ax.step([*ts,60],[*ys,ys[-1]],where="post",ls=LINES[a],color=COLORS[a],lw=1.05)
                        ax.plot(ts[0],ys[0],marker=MARKS[a],ms=3,color=COLORS[a]);n+=1
                    if not n:self.blank(ax)
                    if i==1:ax.set_title(self.tr("主要消融","Main ablations") if j==0 else self.tr("补充消融","Supplementary ablations"))
                    if j==0:ax.set_ylabel(self.tr("重复 ","Repeat ")+str(i))
                    ax.set(xlim=(0,60),xticks=(0,30,60))
            for ax in axes[-1]:ax.set_xlabel(self.tr("求解时间（s）","Solver time (s)"))
            fig.supylabel(self.tr("在位安全能耗（J）","Incumbent energy (J)"))
            self.legend(fig,self.arm_handles(ARMS),3);self.save(fig,"04_incumbent_"+c)
        fig,ax=plt.subplots(figsize=(WIDTH,3.9),layout="constrained")
        for j,a in enumerate(ARMS):
            tt=[pts[0][0] for (c,aa,i),pts in self.d.steps.items() if aa==a and pts]
            if tt:
                q=np.percentile(tt,[0,25,50,75,100])
                ax.hlines(j,q[0],q[4],color=COLORS[a],lw=.9);ax.hlines(j,q[1],q[3],color=COLORS[a],lw=3)
                ax.plot(q[2],j,color=COLORS[a],marker=MARKS[a],ms=4)
            ax.text(61,j,f"{len(tt)}/36",ha="left",va="center",fontsize=8)
        ax.set(xlim=(-1,72),xticks=(0,10,20,30,40,50,60),yticks=range(9),yticklabels=ARMS,ylim=(8.5,-.5))
        ax.set_xlabel(self.tr("首次安全证书交付时间（s）","Time to first safe certificate (s)"))
        self.save(fig,"04_first_safe_time")

    def physical_views(self):
        for c in TYPICAL:
            obj=CASE[c]
            for group,arms in GROUPS:
                has_full=self.d.physical(c,FULL) is not None
                fig,axs=plt.subplots((len(arms)+1)//2,2,figsize=(WIDTH,1.29*((len(arms)+1)//2)+.95),
                                     layout="constrained",sharex=True,sharey=True,squeeze=False)
                for ax,a in zip(axs.flat,arms):
                    ax.set_title(a,loc="left",fontsize=9)
                    ax.axhline(80,color=".35",ls="--",lw=.7)
                    dat=self.d.physical(c,a)
                    if not has_full or dat is None:
                        self.blank(ax,"无共同安全排程","No shared safe schedules");continue
                    tr,_,met=dat
                    xx=np.r_[tr[0,0],tr[:,1]]/10000;yy=np.vstack([tr[:1,14:18],tr[:,18:22]])
                    for j in range(4):ax.plot(xx,yy[:,j],color=NODE_COLORS[j],ls=NODE_LINES[j],lw=.9)
                for ax in axs.flat[len(arms):]:ax.set_visible(False)
                axs[0,0].set_xlim(0,obj["horizon_ticks"]/10000)
                for ax in axs[-1]:ax.set_xlabel(self.tr("排程执行时间（s）","Schedule time (s)"))
                fig.supylabel(self.tr("节点温度（°C）","Node temperature (°C)"))
                hh=[Line2D([],[],ls=NODE_LINES[j],color=NODE_COLORS[j],label=n,lw=1) for j,n in enumerate(NODES)]
                self.legend(fig,hh,4);self.save(fig,f"06_certified_temperature_{c}_{group}")
                fig,axes=plt.subplots(len(arms),3,figsize=(WIDTH,len(arms)*.96+1),layout="constrained",
                                      sharex=True,sharey="col",squeeze=False)
                for i,a in enumerate(arms):
                    dat=self.d.physical(c,a)
                    for j,dom in enumerate(DOMAINS):
                        ax=axes[i,j]
                        if i==0:ax.set_title(("CPU1+CPU2","GPU","NPU")[j])
                        if j==0:ax.set_ylabel(a,rotation=0,ha="right",va="center",fontsize=8)
                        if not has_full or dat is None:
                            self.blank(ax,"无共同安全排程","No shared\nsafe schedules")
                        else:
                            xx,yy=dat[1][dom];ax.step(xx,yy,where="post",color=COLORS[a],lw=1.0)
                        allowed=[v for (d,k),v in self.d.ghz.items() if d==dom]
                        p=(max(allowed)-min(allowed))*.12
                        ax.set_ylim(min(allowed)-p,max(allowed)+p);ax.set_xlim(0,obj["horizon_ticks"]/10000)
                axes[-1,1].set_xlabel(self.tr("排程执行时间（s）","Schedule time (s)"))
                fig.supylabel(self.tr("频率（GHz）","Frequency (GHz)"))
                self.save(fig,f"06_frequency_{c}_{group}")
            fig,ax=plt.subplots(figsize=(WIDTH,3.95),layout="constrained")
            for j,a in enumerate(ARMS):
                dat=self.d.physical(c,a);base=0.;neg=0.
                if not self.d.reps[c,FULL].get("plan") or not dat:
                    ax.text(.03,j,self.tr("无共同安全排程","No shared safe schedules"),
                            transform=ax.get_yaxis_transform(),fontsize=8,va="center");continue
                for i,part in enumerate(PARTS):
                    value=dat[2][part]
                    ax.barh(j,value,left=neg if value<0 else base,height=.60,edgecolor=".2",lw=.45,
                            hatch=PART_HATCHES[i],color=PART_COLORS[i])
                    if value<0:neg+=value
                    else:base+=value
                ax.plot(dat[2]["E_J"],j,marker="|",ms=8,color="black")
            ax.set(yticks=range(9),yticklabels=ARMS,ylim=(8.6,-.6),xlabel=self.tr("系统能耗（J）","System energy (J)"))
            ax.axhline(5.5,color=".55",ls=":",lw=.7)
            h=[Patch(facecolor=PART_COLORS[i],edgecolor=".2",hatch=PART_HATCHES[i],label=self.tr(*label)) for i,label in enumerate(PART_LABELS)]
            h.append(Line2D([],[],marker="|",ms=7,ls="none",color="black",label=self.tr("系统总计","System total")))
            self.legend(fig,h,3);self.save(fig,"06_energy_components_"+c)

    def dvfs(self):
        stages={(r["case"],r["arm"],int(r["rep"])):r for r in self.d.table("stages")}
        for a in (FULL,"No-Thermal-DVFS"):
            for i in (0,6):
                cases=FLOWS[i:i+6]
                fig,(ax,bx)=plt.subplots(2,1,figsize=(WIDTH,4.55),layout="constrained",sharex=True)
                valid=0
                for j,c in enumerate(cases):
                    for rep in (1,2,3):
                        r=stages.get((c,a,rep),{});x=j+(rep-2)*.21
                        if not r.get("pre_J") or not r.get("post_J"):
                            for axis in (ax,bx):axis.plot(x,.045,marker="x",color=".35",ms=4,transform=axis.get_xaxis_transform())
                            continue
                        e0=float(r["pre_J"]);e1=float(r["post_J"]);v=float(r["saving_pct"])
                        assert np.isclose(v,100*(1-e1/e0))
                        ax.plot([x-.036,x+.036],[e0,e1],lw=.85,color=".45")
                        ax.plot(x-.036,e0,marker="o",ms=3.9,mec="#535353",mfc="white")
                        ax.plot(x+.036,e1,marker="s",ms=3.5,color=COLORS[a])
                        bx.plot(x,v,marker=MARKS[a],ms=4,color=COLORS[a]);valid+=1
                bx.axhline(0,color=".5",ls="--",lw=.7)
                if not valid:self.blank(ax,"无同次安全对照","No within-run safe pair")
                ax.set_ylabel(self.tr("系统能耗（J）","System energy (J)"))
                bx.set(ylabel=self.tr("阶段节能率（%）","Within-run savings (%)"),xticks=range(6),xticklabels=cases,xlim=(-.48,5.48))
                h=[Line2D([],[],marker="o",ls="none",mfc="white",mec=".33",label=self.tr("搜索末端安全解","End-of-search incumbent")),
                   Line2D([],[],marker="s",ls="none",color=COLORS[a],label=self.tr("最终安全解","Final incumbent"))]
                self.legend(fig,h,2);self.save(fig,f"05_stage_{a}_{cases[0]}_{cases[-1]}")
        rows=self.d.table("matched_starts")
        fig,(ax,bx,nax)=plt.subplots(3,1,figsize=(WIDTH,5.6),layout="constrained",sharex=True,
                                     gridspec_kw={"height_ratios":(1.45,1.05,.48)})
        valid=0
        for j,c in enumerate(FLOWS):
            group=[r for r in rows if r["case"]==c]
            both=[r for r in group if r["paired_safe_outputs"]=="1"]
            common=sum(r["common_start"]=="1" for r in group)
            n=len(both);assert n<=common;valid+=n
            for k,r in enumerate(sorted(both,key=lambda r:(int(r["rep"]),r["seed_plan"]))):
                x=j+((k+.5)/n-.5)*.53
                full=float(r["retained_result_J"]);other=float(r["removed_result_J"])
                ax.plot([x-.025,x+.025],[full,other],lw=.55,color=".5")
                ax.plot(x-.025,full,marker="o",ms=3.1,color=COLORS[FULL])
                ax.plot(x+.025,other,marker="s",mfc="white",mec=COLORS["No-Thermal-DVFS"],ms=3.3)
                gain=float(r["output_saving_pct"]);assert np.isclose(gain,(1-full/other)*100)
                bx.plot(x,gain,ls="none",marker=".",ms=4.5,color=".3")
            for row,nobs in enumerate((common,n)):nax.text(j,row,str(nobs),ha="center",va="center",fontsize=8)
        if not valid:
            self.blank(ax,"无同起点双安全输出","No paired safe outputs");self.blank(bx,"无同起点双安全输出","No paired safe outputs")
            ax.set_yticks([]);bx.set_yticks([])
        else:bx.axhline(0,color=".45",ls="--",lw=.7)
        ax.set_ylabel(self.tr("调频输出能耗（J）","Output energy (J)"))
        bx.set_ylabel(self.tr("热目标节能率（%）","Thermal-objective savings (%)"))
        nax.set(xticks=range(12),xticklabels=FLOWS,yticks=(0,1),yticklabels=(self.tr("共同起点","Matched starts"),self.tr("双安全输出","Paired outputs")),
                ylim=(1.48,-.48),xlim=(-.5,11.5));nax.grid(False);nax.tick_params(axis="y",length=0,labelsize=8)
        h=[Line2D([],[],marker="o",color=COLORS[FULL],ls="none",label=FULL),
           Line2D([],[],marker="s",mfc="white",mec=COLORS["No-Thermal-DVFS"],ls="none",label="No-Thermal-DVFS")]
        self.legend(fig,h,2);self.save(fig,"05_common_start_thermal_objective")

    def nominations(self):
        arms=(FULL,"Safe-Maps-Only","Single-Safe-Map")
        maps=self.d.table("nominations");units=self.d.table("map_cells")
        # The active nomination count comes from delivered decisions for each real run.
        # The search pool may contain HOT records even when none is actually nominated.
        fig,axs=plt.subplots(2,1,figsize=(WIDTH,4.9),layout="constrained")
        unit_labels=[self.tr("有提名决策","Selection recorded"),self.tr("提名多安全映射","Multiple SAFE maps"),
                     self.tr("提名超温映射","HOT nominated")]
        event_labels=[self.tr("提名","Nominated"),self.tr("开始","Started"),self.tr("完成","Completed"),
                      self.tr("安全输出","Safe output"),self.tr("HOT 恢复","HOT recovered")]
        for j,a in enumerate(arms):
            rr=[r for r in units if r["arm"]==a];mm=[r for r in maps if r["arm"]==a]
            multi=sum(int(r["nominated"])-int(r["hot_nominated"])>1 for r in rr)
            cnt=[sum(int(r["selection_observed"]) for r in rr),multi,sum(int(r["hot_nominated"])>0 for r in rr)]
            events=[len(mm),sum(int(r["started"]) for r in mm),sum(int(r["completed"]) for r in mm),
                    sum(int(r["safe_certified"])>0 for r in mm),sum(int(r["hot_recovered"]) for r in mm)]
            assert events[0]==sum(int(r["nominated"]) for r in rr)
            for ax,vals in zip(axs,(cnt,events)):
                pos=np.arange(len(vals))+(j-1)*.23
                ax.bar(pos,vals,width=.21,color=COLORS[a],edgecolor="black",lw=.4,hatch=HATCH[a])
                ax.bar_label(ax.containers[-1],fontsize=7.8,padding=2)
        axs[0].set(xticks=range(3),xticklabels=unit_labels,ylabel=self.tr("运行次数","Runs"),ylim=(0,43))
        axs[1].set(xticks=range(5),xticklabels=event_labels,ylabel=self.tr("映射数","Maps"))
        top=max((p.get_height() for p in axs[1].patches),default=0);axs[1].set_ylim(0,max(5,top*1.18))
        self.legend(fig,[Patch(facecolor=COLORS[a],edgecolor=".25",hatch=HATCH[a],label=a) for a in arms],3)
        self.save(fig,"07_nomination_and_recovery")
        costs=self.d.table("fourth_opportunity")
        fig,(ax,bx)=plt.subplots(2,1,figsize=(WIDTH,4.0),layout="constrained",sharex=True)
        pairs=((FULL,"Safe-Maps-Only"),("Safe-Maps-Only","Single-Safe-Map"),(FULL,"Single-Safe-Map"))
        markers=("o","s","D");cols=("#204563","#78658e","#515151")
        for k,(l,r) in enumerate(pairs):
            values=self.d.savings(l,r)
            ax.plot([FLOWS.index(c)+(k-1)*.14 for c in values],list(values.values()),marker=markers[k],
                    ls="none",ms=4,mec=cols[k],mfc="white" if k==2 else cols[k])
        ax.axhline(0,color=".5",ls="--",lw=.7);ax.set_ylabel(self.tr("端到端收益（%）","End-to-end savings (%)"))
        nx=0
        for j,c in enumerate(FLOWS):
            block=[r for r in costs if r["case"]==c and r.get("hot_vs_displaced_saving_pct")]
            for k,r in enumerate(block):
                bx.plot(j+((k+.5)/len(block)-.5)*.42,float(r["hot_vs_displaced_saving_pct"]),marker="o",ms=4,color=COLORS[FULL]);nx+=1
        if nx:bx.axhline(0,color=".5",ls="--",lw=.7)
        else:
            hot=sum(int(r["hot_nominated"]) for r in units if r["arm"]==FULL)
            msg=self.tr("本批 Full 未提名超温映射","Full made no HOT nominations in this batch") if not hot else self.tr("无匹配的第四安全映射输出","No matched fourth-map output")
            self.blank(bx,msg,msg);bx.set_yticks([]);bx.grid(False)
        bx.set(xticks=range(12),xticklabels=FLOWS,xlim=(-.48,11.48),ylabel=self.tr("第四映射对照（%）","Savings vs fourth map (%)"))
        h=[Line2D([],[],marker=markers[k],ls="none",mec=cols[k],mfc="white" if k==2 else cols[k],
                  label=l+" / "+r) for k,(l,r) in enumerate(pairs)]
        self.legend(fig,h,1);self.save(fig,"07_map_contrasts_and_opportunity")

    def windows(self):
        from collections import defaultdict
        reps={(c,a):self.d.sample_rep(c,a) for c in TYPICAL for a in ARMS}
        groups={}
        for row in self.d.iter_rows("candidate_windows"):
            c,a=row["case"],row["arm"]
            if reps.get((c,a))==int(row["rep"]):
                groups[c,a,int(row["width"]),int(row["window"])]=row
        retained=defaultdict(list)
        for row in self.d.iter_rows("retained_states"):
            c,a=row["case"],row["arm"]
            if reps.get((c,a))==int(row["rep"]):
                retained[c,a,int(row["width"]),int(row["window"])].append(row)
        self.d.window_selection=[]
        for c in TYPICAL:
            # Always use the first (smallest) observed width of Full. For a flow
            # with no Full search trace, keep its physical and missing panels.
            widths=sorted({width for case,a,width,w in groups if case==c and a==FULL})
            width=widths[0] if widths else None
            ws=range(1,CASE[c]["windows"]+1)
            for a in ARMS:
                self.d.window_selection.append(dict(case=c,arm=a,rep=reps[c,a],width=width,
                    selected_by="nearest_safe_median" if self.d.reps[c,a]["plan"] else "first_started_diagnostic",
                    logged_windows=sum((c,a,width,w) in groups for w in ws)))
            for group,arms in GROUPS:
                fig,axs=plt.subplots(3,1,figsize=(WIDTH,5.30),layout="constrained",sharex=True)
                for ax,field,label in zip(axs,("slots","valid","retained"),(
                    self.tr("候选配额数","Quota candidates"),self.tr("时序合法候选数","Timing-feasible candidates"),
                    self.tr("保留状态数","Retained states"))):
                    seen=False
                    for a in arms:
                        values=[]
                        for w in ws:
                            row=groups.get((c,a,width,w),{})
                            raw=row.get(field,"")
                            values.append(float(raw) if raw!="" else np.nan)
                        if np.isfinite(values).any():
                            seen=True;ax.plot(ws,values,lw=.9,ls=LINES[a],marker=MARKS[a],ms=3.1,color=COLORS[a])
                    if not seen:self.blank(ax,"无已记录的窗口","No recorded windows");ax.set_yticks([])
                    ax.set_ylabel(label)
                self.window_axis(axs[-1],ws)
                self.legend(fig,self.arm_handles(arms),3);self.save(fig,f"06_window_candidates_{c}_{group}")

                fig,axs=plt.subplots(3,1,figsize=(WIDTH,5.60),layout="constrained",sharex=True)
                for ax,field,label in zip(axs,("predicted_peak_C","slack_ms","overlap"),(
                    self.tr("搜索预测峰温（°C）","Predicted peak (°C)"),self.tr("局部期限余量（ms）","Local deadline slack (ms)"),
                    self.tr("保留集合重合率（%）","Retained-set overlap (%)"))):
                    seen=False
                    for j,a in enumerate(arms):
                        vals=[];offset=(j-(len(arms)-1)/2)*.072
                        for w in ws:
                            ss=retained.get((c,a,width,w),[])
                            if field=="overlap":
                                full={s["state_id"] for s in retained.get((c,FULL,width,w),[])}
                                other={s["state_id"] for s in ss}
                                vals.append(100*len(full&other)/len(full|other) if full and other else np.nan)
                            else:
                                pts=[float(s[field]) for s in ss if s[field]!=""]
                                vals.append(median(pts) if pts else np.nan)
                                if pts:ax.vlines(w+offset,min(pts),max(pts),color=COLORS[a],lw=.65)
                        if np.isfinite(vals).any():
                            seen=True;ax.plot(np.asarray(ws)+offset,vals,ls="none",marker=MARKS[a],ms=3.8,color=COLORS[a])
                    if seen and field=="predicted_peak_C":ax.axhline(80,color=".5",ls="--",lw=.65)
                    if not seen:self.blank(ax,"无已保留的状态","No logged retained states");ax.set_yticks([])
                    ax.set_ylabel(label)
                self.window_axis(axs[-1],ws)
                self.legend(fig,self.arm_handles(arms,False),3);self.save(fig,f"06_retained_thermal_state_{c}_{group}")

                fig,axes=plt.subplots(2,2,figsize=(WIDTH,4.7),layout="constrained",sharex=True)
                labels=(self.tr("GPU 频率（GHz）","GPU frequency (GHz)"),self.tr("NPU 频率（GHz）","NPU frequency (GHz)"),
                        self.tr("A 类 NPU 请求数","Type A requests on NPU"),self.tr("B 类 NPU 请求数","Type B requests on NPU"))
                for k,(ax,label) in enumerate(zip(axes.flat,labels)):
                    seen=False
                    for j,a in enumerate(arms):
                        for w in ws:
                            ss=retained.get((c,a,width,w),[])
                            if not ss:continue
                            state=min(ss,key=lambda s:(float(s["reference_J"]),s["state_id"]))
                            action=json.loads(state["action"])
                            val=self.d.ghz[("gpu","npu")[k],int(action[k])] if k<2 else int(action[k])
                            ax.plot(w+(j-(len(arms)-1)/2)*.08,val,marker=MARKS[a],ms=3.4,color=COLORS[a]);seen=True
                    if not seen:self.blank(ax,"无已保留的状态","No logged retained states");ax.set_yticks([])
                    ax.set_ylabel(label)
                for ax in axes[-1]:self.window_axis(ax,ws)
                self.legend(fig,self.arm_handles(arms,False),3);self.save(fig,f"06_window_decisions_{c}_{group}")

    def window_axis(self,ax,windows):
        n=len(windows);ticks=list(range(1,n+1,2))
        if ticks[-1]!=n:ticks.append(n)
        ax.set(xlabel=self.tr("窗口","Window"),xticks=ticks,xlim=(.55,n+.45))

    def overhead(self):
        ledger=self.d.table("stage_ledger")
        fields=("construct","sort_retain","cert_and_write","dp","selection","handoff","instance","other")
        labels=(("构造","Construction"),("排序与保留","Sort / retain"),("认证与写入","Certify / write"),
                ("动态规划","Dynamic program"),("提名","Selection"),("交接","Handoff"),("建实例","Instance"),("其余","Other"))
        colors=("#b4c8d2","#85a39f","#c3a47a","#a79ab8","#c5cfb0","#8f9fae","#d2bec1","#dddddc")
        hatches=("","//","xx","..","\\\\","++","oo","--")
        fig,ax=plt.subplots(figsize=(WIDTH,4.5),layout="constrained")
        for j,a in enumerate(ARMS):
            rows=[r for r in ledger if r["arm"]==a]
            if not rows:
                ax.text(.02,j,self.tr("未执行","Not run"),transform=ax.get_yaxis_transform(),va="center");continue
            offset=0.
            for k,field in enumerate(fields):
                value=mean(float(r[field]) for r in rows)
                assert value>=-1e-7
                ax.barh(j,value,left=offset,height=.59,color=colors[k],hatch=hatches[k],edgecolor=".3",lw=.35);offset+=value
            charged=mean(float(self.d.cells[r["case"],a,int(r["rep"])]["charged_s"]) for r in rows)
            assert np.isclose(offset,charged,rtol=0,atol=1e-3)
            ax.text(offset+.5,j,str(len(rows)),ha="left",va="center",fontsize=8)
        ax.set(yticks=range(9),yticklabels=ARMS,ylim=(8.6,-.6),xlim=(0,69),xticks=(0,15,30,45,60),
               xlabel=self.tr("已执行单元平均用时（s）","Mean time per started run (s)"))
        self.legend(fig,[Patch(facecolor=co,hatch=ha,edgecolor=".3",label=self.tr(*lab)) for co,ha,lab in zip(colors,hatches,labels)],4)
        self.save(fig,"04_stage_overhead")


def main():
    import argparse
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--language",choices=("zh","en"),help="Optionally render just one language.")
    cli.add_argument("--merge",action="store_true",help="Merge the completed language manifests.")
    cli.add_argument("--refresh-supp-gains",action="store_true",help="Refresh the supplementary contrasts and their hashes for one language.")
    opt=cli.parse_args()
    folder=OUT/"figures";folder.mkdir(parents=True,exist_ok=True)
    if opt.refresh_supp_gains:
        if not opt.language or opt.merge:cli.error("--refresh-supp-gains requires --language and an existing edition")
        path=folder/("manifest_"+opt.language+".json")
        previous=json.loads(path.read_bytes())
        style.configure()
        t=time.perf_counter();c=time.process_time()
        with tempfile.TemporaryDirectory() as tmp:
            data=Data(Path(tmp));panel=Panels(data,opt.language);panel.gains(only_group="supp")
            replacements={r["file"]:r for r in panel.files}
            assert set(replacements).issubset({r["file"] for r in previous["files"]})
            assert all(file_hash(p)==previous["source_sha256"][os.path.relpath(p,OUT).replace(os.sep,"/")] for p in data.sources)
            previous["files"]=[replacements.get(r["file"],r) for r in previous["files"]]
            previous.setdefault("refreshes",[]).append(dict(files=sorted(replacements),
                cpu_s=time.process_time()-c,wall_s=time.perf_counter()-t))
            path.write_text(json.dumps(previous,ensure_ascii=False,indent=2)+"\n",encoding="utf8")
        return
    if not opt.merge:
        started=time.perf_counter();cpu=time.process_time()
        fonts=style.configure()
        warnings.filterwarnings("error",message=r"Glyph .* missing from font")
        warnings.filterwarnings("error",message=r"constrained_layout not applied.*")
        with tempfile.TemporaryDirectory() as tmp:
            data=Data(Path(tmp))
            for lang in ((opt.language,) if opt.language else ("zh","en")):
                t=time.perf_counter();c=time.process_time()
                f=Panels(data,lang)
                for fn in (f.energy,f.gains,f.coverage,f.anytime,f.overhead,f.dvfs,f.windows,f.physical_views,f.nominations):fn()
                sources={os.path.relpath(p,OUT).replace(os.sep,"/"):file_hash(p) for p in sorted(data.sources)}
                rec=dict(files=f.files,source_sha256=sources,fonts=fonts,png_dpi=320,page_width_mm=155,
                         frozen_model_commit=data.model_ref,frozen_model_sha256=data.model_hash,
                         window_selection=data.window_selection,representatives_with_physical_trace=len(data._physical),
                         language_cpu_s=time.process_time()-c,language_wall_s=time.perf_counter()-t,
                         invocation_cpu_s=time.process_time()-cpu,invocation_wall_s=time.perf_counter()-started)
                (folder/("manifest_"+lang+".json")).write_text(json.dumps(rec,ensure_ascii=False,indent=2)+"\n",encoding="utf8")
        if opt.language:return
    manifests=[json.loads((folder/("manifest_"+lang+".json")).read_bytes()) for lang in ("zh","en")]
    zh,en=manifests
    shared=("source_sha256","fonts","png_dpi","page_width_mm","frozen_model_commit","frozen_model_sha256","window_selection","representatives_with_physical_trace")
    assert all(zh[k]==en[k] for k in shared)
    stems=lambda rs:{r["file"].split("/",2)[-1] for r in rs}
    assert stems(zh["files"])==stems(en["files"])
    merged=dict(files=zh["files"]+en["files"],**{k:zh[k] for k in shared})
    for r in merged["files"]:assert file_hash(OUT/r["file"])==r["sha256"]
    (folder/"manifest.json").write_text(json.dumps(merged,ensure_ascii=False,indent=2)+"\n",encoding="utf8")


if __name__=="__main__":main()
