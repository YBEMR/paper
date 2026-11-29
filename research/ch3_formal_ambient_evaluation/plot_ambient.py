"""Build bilingual ambient-temperature figures solely from certified release data."""
import csv
import hashlib
import json
import sys
import tarfile
import time
import warnings
import zlib
from collections import defaultdict
from functools import lru_cache
from pathlib import Path
from statistics import mean

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.lines import Line2D

HERE=Path(__file__).resolve().parent
OLD=HERE.parent/"ch3_formal_energy_evaluation"
sys.path.insert(0,str(OLD))
import plot_energy as style
from plot_physical import NODES, NODE_COLORS, NODE_LINES, PART_COLORS, PART_HATCHES, PART_LABELS
from formal_data import ARMS, CASES, PARTS, PEAKS
OUT=HERE/"results"
TEMPS=(25,35,45)
TYPICAL=("N02","N09","N12")
GROUPS=(("main",ARMS[:5]),("aux",("Proposed",*ARMS[5:])))
FLOWS=tuple(o["id"] for o in CASES)
COLORS,MARKS,LINES=style.COLORS,style.MARKS,style.LINES
width=155/25.4
def sha(b):return hashlib.sha256(b).hexdigest()

class Data:
    def __init__(self):
        decision=HERE/"config/reuse35_decision.json"
        physics=HERE/"config/ambient_physics.json"
        self.sources={decision,physics}
        self.initial=json.loads(physics.read_bytes())["temperatures"]
        for name in ("cells","census","steps","representatives","flow_results","flow_pairs","methods",
                     "fixed_temperature_energy","fixed_pair_savings","failed_candidates"):
            path=OUT/"tables"/(name+".csv")
            self.sources.add(path)
            with path.open(encoding="utf-8-sig",newline="") as f:
                setattr(self,name,list(csv.DictReader(f)))
        self.by={(int(r["ambient"]),r["case"],r["arm"]):r for r in self.flow_results}
        self.rp={(int(r["ambient"]),r["case"],r["arm"]):r for r in self.representatives}
        self.runs=defaultdict(list)
        for row in self.steps:
            self.runs[int(row["ambient"]),row["case"],row["arm"],int(row["rep"])].append((float(row["t"]),float(row["J"])))
        for row in self.cells:
            key=(int(row["ambient"]),row["case"],row["arm"],int(row["rep"]))
            steps=self.runs.get(key,[])
            assert bool(steps)==(row["safe"]=="1"),key
            assert all(0<=t<=60 for t,j in steps) and all(
                t1<=t2 and j2<j1 for (t1,j1),(t2,j2) in zip(steps,steps[1:])),key
            if steps:assert abs(steps[-1][1]-float(row["J"]))<1e-8,key
        self.use35=json.loads(decision.read_bytes())["eligible"]
        self.traces={}
    def trace(self,t,c,a):
        r=self.rp[t,c,a]
        if not r["plan"]:return None
        key=(t,c,r["certificate_sha256"])
        if key in self.traces:return self.traces[key]
        folder=(OLD/"results/physical"/c) if t==35 else OUT/"physical"/f"T{t}"/c
        filepath=folder/"index.json"; self.sources.add(filepath)
        idx=json.loads(filepath.read_bytes());rec=idx["plans"][r["plan"]]
        bytar=defaultdict(set)
        for b in rec["blocks"]:bytar[idx["blocks"][b]].add("blocks/"+b)
        archive,member=idx["certificates"][r["certificate_sha256"]]
        bytar[archive].add(member)
        payload={}
        for name,needed in bytar.items():
            src=folder/name;self.sources.add(src)
            with tarfile.open(src,"r|") as tf:
                for info in tf:
                    if info.name in needed:payload[info.name]=zlib.decompress(tf.extractfile(info).read())
        cert=payload[member];assert sha(cert)==r["certificate_sha256"]
        state=json.loads(cert);assert state["plan_sha256"]==r["plan"] and state["metrics"]["status"]=="SAFE"
        metrics=state["metrics"]
        assert abs(metrics["E_J"]-float(r["J"]))<1e-8
        assert all(abs(metrics[k]-float(r[k]))<1e-8 for k in PARTS)
        assert abs(sum(metrics[k] for k in PARTS)-metrics["E_J"])<1e-8
        assert np.allclose(metrics["peak_hi"],[float(r[k]) for k in PEAKS],rtol=0,atol=1e-8)
        raw=b"".join(payload["blocks/"+b] for b in rec["blocks"])
        assert sha(raw)==rec["trace_sha"]==r["trace_sha256"]
        arr=np.frombuffer(raw,dtype=np.float64).reshape(rec["shape"])
        assert arr[0,0]==0 and np.all(arr[1:,0]==arr[:-1,1])
        assert max(metrics["peak_hi"])<=80 and np.all(arr[:,18:22]<=np.array(metrics["peak_hi"])+1e-8)
        assert np.allclose(arr[0,14:18],self.initial[str(t)]["initial_C"],rtol=0,atol=1e-8)
        assert np.allclose(arr[1:,14:18],arr[:-1,18:22],rtol=0,atol=1e-8)
        self.traces[key]=np.column_stack([np.r_[arr[0,0],arr[:,1]]/10000,
                                         np.vstack([arr[:1,14:18],arr[:,18:22]])])
        return self.traces[key]

class Panels:
    def __init__(self,data,lang):
        self.d=data;self.lang=lang
        self.dest=OUT/"figures"/lang;self.dest.mkdir(parents=True,exist_ok=True)
        self.files=[]
    def tr(self,zh,en):return zh if self.lang=="zh" else en
    def xlabel(self):return self.tr("环境温度（°C）","Ambient temperature (°C)")
    def temps(self,ax):
        ax.set_xticks(TEMPS,["25","35*","45"]);ax.set_xlim(22,48)
    def line(self,ax,x,y,a):
        ax.plot(x,y,color=COLORS[a],ls=LINES[a],marker=MARKS[a],ms=4,lw=1.15)
    def finish(self,fig,name,arms=(),kind="line"):
        if arms:
            hh=style.Figures.arm_handles(self,arms,kind)
            fig.legend(handles=hh,loc="outside lower center",ncol=min(len(arms),5),frameon=False,
                       handlelength=1.7,columnspacing=.85)
        fig.canvas.draw();render=fig.canvas.get_renderer()
        for leg in fig.legends:
            assert all(not leg.get_window_extent(render).overlaps(ax.get_tightbbox(render)) for ax in fig.axes if ax.get_visible()),name
            assert all(not leg.get_window_extent(render).overlaps(txt.get_window_extent(render))
                       for txt in fig.texts if txt.get_visible() and txt.get_text()),name
        for fmt in ("png","svg"):
            path=self.dest/(name+"."+fmt)
            metadata={"Date":None} if fmt=="svg" else {}
            fig.savefig(path,dpi=320,facecolor="white",metadata=metadata)
            self.files.append(dict(file=path.relative_to(OUT).as_posix(),sha256=sha(path.read_bytes())))
        plt.close(fig)
    def missing(self,ax):
        ax.text(.5,.47,self.tr("无可用数据","No eligible data"),ha="center",va="center",transform=ax.transAxes,color=".35")
    def coverage(self):
        ix={(int(r["ambient"]),r["arm"]):r for r in self.d.methods}
        for g,arms in GROUPS:
            fig,axs=plt.subplots(2,1,figsize=(width,4.9),layout="constrained",sharex=True)
            for ax,field,den,label in zip(axs,("safe","reliable"),(36,12),
                    (self.tr("安全交付率（%）","Safe runs (%)"),self.tr("可靠任务流覆盖率（%）","Reliable flows (%)"))):
                # Offset denominators within each temperature for coincident rates.
                for i,a in enumerate(arms):
                    x=np.arange(3)+(i-(len(arms)-1)/2)*.14
                    rs=[ix[t,a] for t in TEMPS];v=[100*int(r[field])/den for r in rs]
                    ax.bar(x,v,width=.13,facecolor=COLORS[a],edgecolor="black",linewidth=.45,hatch=style.FILLS[a])
                    for xx,r,y in zip(x,rs,v):
                        tag=str(r[field]) if int(r["started"]) else self.tr("阻","B")
                        ax.text(xx,y+2,tag,ha="center",fontsize=8)
                ax.set(ylabel=label,ylim=(0,115),yticks=(0,25,50,75,100))
            axs[-1].set_xticks(range(3),("25","35*","45"));axs[-1].set_xlabel(self.xlabel())
            self.finish(fig,"01_coverage_"+g,arms,kind="bar")
    def energy(self):
        for g,arms in GROUPS:
            for i in range(0,len(FLOWS),4):
                fig,axs=plt.subplots(2,2,figsize=(width,4.5),layout="constrained")
                for c,ax in zip(FLOWS[i:i+4],axs.flat):
                    for j,a in enumerate(arms):
                        rr=[self.d.by[t,c,a] for t in TEMPS]
                        vals=[float(r["J"]) if r["J"] else np.nan for r in rr]
                        self.line(ax,TEMPS,vals,a)
                        for t,r in zip(TEMPS,rr):
                            if not r["J"]:
                                ax.plot(t+(j-(len(arms)-1)/2)*.55,.035,marker="x" if int(r["started"]) else "|",
                                        ms=4,color=COLORS[a],transform=ax.get_xaxis_transform())
                            elif int(r["safe"])==1:
                                ax.plot(t,float(r["J"]),marker="o",mfc="none",mec="k",ms=7)
                    ax.set_title(c,loc="left");self.temps(ax)
                for ax in axs[-1]:ax.set_xlabel(self.xlabel())
                fig.supylabel(self.tr("系统总能耗（J）","System energy (J)"))
                self.finish(fig,f"02_energy_{g}_{FLOWS[i]}_{FLOWS[i+3]}",arms)
            fig,ax=plt.subplots(figsize=(width,3.15),layout="constrained")
            for a in arms:
                rr=sorted([r for r in self.d.fixed_temperature_energy if r["arm"]==a],key=lambda r:int(r["ambient"]))
                vals=[float(r["mean_J"]) if r["mean_J"] else np.nan for r in rr]
                ax.plot([int(r["ambient"]) for r in rr],vals,ls=LINES[a],color=COLORS[a],marker=MARKS[a],
                        label=f"{a} (n={rr[0]['n'] if rr else 0})",lw=1.2,ms=4)
            self.temps(ax);ax.set_xlabel(self.xlabel());ax.set_ylabel(self.tr("固定流集平均能耗（J）","Fixed-set mean energy (J)"))
            fig.legend(loc="outside lower center",ncol=3,frameon=False)
            self.finish(fig,"02_fixed_energy_"+g)
    def saving(self):
        for a in ARMS[1:]:
            fig,axes=plt.subplots(1,2,figsize=(width,2.95),sharey=True,layout="constrained")
            pairs={(int(r["ambient"]),r["case"]):r for r in self.d.flow_pairs if r["other"]==a}
            common=[c for c in FLOWS if self.d.use35 and all(int(pairs[t,c]["common"]) for t in TEMPS)]
            for fixed,ax in enumerate(axes):
                means=[];labels=[]
                for t in TEMPS:
                    chosen=common if fixed else [c for c in FLOWS if int(pairs[t,c]["common"])]
                    vals=[float(pairs[t,c]["saving_pct"]) for c in chosen]
                    xpos=[t+(FLOWS.index(c)-5.5)*.13 for c in chosen]
                    ax.scatter(xpos,vals,color=COLORS[a],s=13,marker=MARKS[a]);means.append(mean(vals) if vals else np.nan)
                    labels.append(str(t)+("*" if t==35 else "")+f"\n n={len(vals)}")
                ax.plot(TEMPS,means,color=".18",marker="D",mfc="white",ms=4,lw=.85)
                self.temps(ax);ax.set_xticklabels(labels)
                if np.isfinite(means).any():
                    ax.axhline(0,color=".45",lw=.65)
                else:
                    ax.grid(False)
                    ax.tick_params(axis="y",left=False,labelleft=False)
                    self.missing(ax)
                ax.set_title(self.tr("三温固定配对","Fixed pairs") if fixed else self.tr("各温可用配对","Available pairs"),loc="left")
            axes[0].set_ylabel(self.tr("相对","Savings vs ")+a+self.tr("节能率（%）"," (%)"))
            fig.supxlabel(self.xlabel())
            self.finish(fig,"03_paired_saving_"+a)
    def peaks(self):
        for failure,rows in ((False,[r for r in self.d.cells if r["safe"]=="1"]),(True,self.d.failed_candidates)):
            for g,arms in GROUPS:
                fig,axes=plt.subplots(2,1,figsize=(width,5.0),layout="constrained")
                for ax,margin in zip(axes,(False,True)):
                    ax.axhline(0 if margin else 80,lw=1,color=".3",ls="--")
                    for j,a in enumerate(arms):
                        for i,t in enumerate(TEMPS):
                            vals=np.array([float(r["peak_C"]) for r in rows if int(r["ambient"])==t and r["arm"]==a and r["peak_C"]])
                            pos=i+(j-(len(arms)-1)/2)*.15
                            if margin:vals=80-vals
                            if len(vals):
                                lo,q1,med,q3,hi=np.percentile(vals,[0,25,50,75,100])
                                ax.vlines(pos,lo,hi,color=COLORS[a],lw=.85)
                                ax.vlines(pos,q1,q3,color=COLORS[a],lw=3)
                                ax.plot(pos,med,marker=MARKS[a],color=COLORS[a],ms=3.7)
                            else:ax.plot(pos,.035,marker="x",color=COLORS[a],ms=4,transform=ax.get_xaxis_transform())
                    if not rows:self.missing(ax)
                    ax.set_xticks(range(3),["25","35*","45"]);ax.set_xlim(-.48,2.48)
                    ax.set_ylabel(self.tr("温度余量（°C）","Thermal margin (°C)") if margin else self.tr("峰温上界（°C）","Peak upper bound (°C)"))
                axes[-1].set_xlabel(self.xlabel())
                self.finish(fig,"04_peak_"+("failed" if failure else "safe")+"_"+g,arms)
    def trajectories(self):
        for c in TYPICAL:
            for g,arms in GROUPS:
                fig,axes=plt.subplots(len(arms),3,figsize=(width,.98*len(arms)+1.15),layout="constrained",sharex=True,sharey=True,squeeze=False)
                for i,a in enumerate(arms):
                    for j,t in enumerate(TEMPS):
                        ax=axes[i,j];trace=self.d.trace(t,c,a)
                        if not i:ax.set_title(f"{t} °C"+("*" if t==35 else ""))
                        ax.axhline(80,color=".25",lw=.7,ls="--")
                        if trace is None:self.missing(ax)
                        else:
                            for k in range(4):ax.plot(trace[:,0],trace[:,k+1],color=NODE_COLORS[k],ls=NODE_LINES[k],lw=.85)
                        if j==0:ax.set_ylabel(a)
                axes[-1,1].set_xlabel(self.tr("排程执行时间（s）","Schedule time (s)"))
                fig.supylabel(self.tr("节点温度（°C）","Node temperature (°C)"))
                h=[Line2D([],[],color=NODE_COLORS[k],ls=NODE_LINES[k],label=n) for k,n in enumerate(NODES)]
                fig.legend(handles=h,loc="outside lower center",ncol=4,frameon=False)
                self.finish(fig,f"05_thermal_{c}_{g}")
    def components(self):
        for c in TYPICAL:
            fig,axes=plt.subplots(3,1,figsize=(width,5.75),layout="constrained",sharey=True)
            for t,ax in zip(TEMPS,axes):
                rr=[self.d.rp[t,c,a] for a in ARMS];pos=np.zeros(len(ARMS));neg=pos.copy()
                for k,part in enumerate(PARTS):
                    vals=np.array([float(r[part]) if r[part] else 0 for r in rr])
                    ax.bar(range(len(ARMS)),vals,bottom=np.where(vals<0,neg,pos),width=.58,
                           color=PART_COLORS[k],edgecolor=".2",linewidth=.5,hatch=PART_HATCHES[k],label=self.tr(*PART_LABELS[k]))
                    pos+=np.maximum(vals,0);neg+=np.minimum(vals,0)
                for i,r in enumerate(rr):
                    if not r["J"]:ax.plot(i,.035,marker="x",color=".2",ms=4,transform=ax.get_xaxis_transform())
                    else:ax.plot(i,float(r["J"]),marker="_",color="k",ms=8)
                ax.set_xticks(range(len(ARMS)),ARMS);ax.axvline(4.5,color=".55",ls=":",lw=.8)
                ax.set_title(str(t)+" °C"+("*" if t==35 else ""),loc="left")
            fig.supylabel(self.tr("系统能耗（J）","System energy (J)"))
            handles,labels=axes[0].get_legend_handles_labels()
            handles.append(Line2D([],[],ls="none",marker="_",color="black",ms=8))
            labels.append(self.tr("系统总能耗","System total"))
            fig.legend(handles,labels,loc="outside lower center",ncol=3,frameon=False)
            self.finish(fig,"06_components_"+c)
    def anytime(self):
        for g,arms in GROUPS:
            fig,axs=plt.subplots(3,1,figsize=(width,5.0),layout="constrained",sharex=True,sharey=True)
            for t,ax in zip(TEMPS,axs):
                for a in arms:
                    ts=sorted(p[0][0] for (tt,c,aa,i),p in self.d.runs.items() if tt==t and aa==a and p)
                    ax.step([0,*ts,60],[0,*[100*i/36 for i in range(1,len(ts)+1)],100*len(ts)/36],
                            where="post",ls=LINES[a],color=COLORS[a],lw=1.15)
                ax.set_title(str(t)+" °C"+("*" if t==35 else ""),loc="left")
                ax.set(xlim=(0,60),ylim=(-3,104),yticks=(0,50,100))
            fig.supylabel(self.tr("安全交付率（%）","Safe runs (%)"));axs[-1].set_xlabel(self.tr("求解时间（s）","Solver time (s)"))
            self.finish(fig,"07_anytime_coverage_"+g,arms)
            for c in TYPICAL:
                fig,axes=plt.subplots(3,3,figsize=(width,4.9),layout="constrained",sharex=True,sharey=True)
                for i in (1,2,3):
                    for j,t in enumerate(TEMPS):
                        ax=axes[i-1,j];hit=0
                        for a in arms:
                            p=self.d.runs.get((t,c,a,i),[])
                            if p:
                                ts,ys=zip(*p);ax.step([*ts,60],[*ys,ys[-1]],where="post",ls=LINES[a],color=COLORS[a],lw=1)
                                ax.plot(ts[0],ys[0],color=COLORS[a],marker=MARKS[a],ms=3);hit+=1
                        if not hit:self.missing(ax)
                        if i==1:ax.set_title(str(t)+" °C"+("*" if t==35 else ""))
                        if j==0:ax.set_ylabel(self.tr("重复 ","Repeat ")+str(i))
                        ax.set(xlim=(0,60),xticks=(0,30,60))
                fig.supylabel(self.tr("在位安全能耗（J）","Incumbent energy (J)"))
                axes[-1,1].set_xlabel(self.tr("求解时间（s）","Solver time (s)"))
                self.finish(fig,f"07_anytime_{c}_{g}",arms)
        self.outcomes()

    def outcomes(self):
        cells={(int(r["ambient"]),r["case"],r["arm"],int(r["rep"])):r for r in self.d.cells}
        census={(int(r["ambient"]),r["case"],r["arm"],int(r["rep"])):r["state"] for r in self.d.census}
        fig,axes=plt.subplots(3,1,figsize=(width,6.4),layout="constrained",sharex=True)
        for case,ax in zip(TYPICAL,axes):
            for col,(t,rep) in enumerate((t,k) for t in TEMPS for k in (1,2,3)):
                for row,a in enumerate(ARMS):
                    key=t,case,a,rep
                    cell=cells.get(key)
                    state=census[key]
                    marker={"success":"o","failed":"x","blocked":"_"}[state]
                    ax.plot(col,row,marker=marker,ms=4,color="#233e48",ls="none")
                    if cell:
                        assert cell["stop"] in ("natural","wall")
                        if cell["stop"]=="wall":
                            ax.plot(col,row,marker="s",ms=8,mfc="none",mec=".25",lw=0)
            for x in (2.5,5.5):ax.axvline(x,color=".55",lw=.6)
            ax.axhline(4.5,color=".55",lw=.65,ls=":")
            ax.set(xlim=(-.6,8.6),ylim=(6.65,-.65),yticks=range(7),yticklabels=ARMS)
            ax.set_title(case,loc="left")
            top=ax.secondary_xaxis("top")
            top.set_xticks((1,4,7),("25 °C","35 °C*","45 °C"))
            top.tick_params(length=0,pad=2)
            top.spines["top"].set_visible(False)
        axes[-1].set_xticks(range(9),[str(k) for t in TEMPS for k in (1,2,3)])
        axes[-1].set_xlabel(self.tr("重复编号","Repeat"))
        handles=[Line2D([],[],color="#233e48",ls="none",marker=m,ms=4,label=self.tr(zh,en))
                 for m,zh,en in (("o","有安全解","Safe schedule"),("x","无安全解","No safe schedule"),("_","未执行","Blocked"))]
        handles.append(Line2D([],[],color=".25",ls="none",marker="s",mfc="none",ms=8,
                              label=self.tr("达到时限","Time limit reached")))
        fig.legend(handles=handles,loc="outside lower center",ncol=4,frameon=False,columnspacing=.7,
                   handletextpad=.3,handlelength=1)
        self.finish(fig,"07_anytime_outcomes")

def main():
    started=time.perf_counter();cpu=time.process_time();fonts=style.configure()
    warnings.filterwarnings("error",message=r"Glyph .* missing from font")
    warnings.filterwarnings("error",message=r"constrained_layout not applied.*")
    data=Data();files=[]
    for lang in ("zh","en"):
        panels=Panels(data,lang)
        for fn in (panels.coverage,panels.energy,panels.saving,panels.peaks,panels.trajectories,panels.components,panels.anytime):fn()
        files.extend(panels.files)
    import os
    manifest=dict(files=files,source_sha256={os.path.relpath(p,OUT).replace(os.sep,"/"):sha(p.read_bytes()) for p in sorted(data.sources)},
                  fonts=fonts,png_dpi=320,page_width_mm=155,cpu_s=time.process_time()-cpu,wall_s=time.perf_counter()-started)
    (OUT/"figures/manifest.json").write_bytes((json.dumps(manifest,ensure_ascii=False,indent=2)+"\n").encode())

if __name__=="__main__":main()
