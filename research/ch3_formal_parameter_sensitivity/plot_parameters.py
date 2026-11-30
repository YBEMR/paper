"""Draw the seven paper figure groups from the verified sensitivity tables."""
from collections import defaultdict
from hashlib import file_digest
from pathlib import Path
from statistics import mean, median
import sys
import time
import warnings

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from settings import GROUPS, SETTINGS

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/"ch3_formal_energy_evaluation"))
import formal_data as data
from plot_energy import configure

OUT=HERE/"results"
data.TABLES=OUT/"tables"
WIDTH=155/25.4
PALETTE=("#2b4d65","#71978c","#a37255","#6f5d83","#9aa8af")
FILES=("01_window","02_quota","03_beam","04_thermal","05_maps","06_time","07_overview")
TICKS={
    "window": {"Window-250-Control":"250","Window-500-Control":"500","Window-1000-Control":"1000","Default":"1000"},
    "quota":{"Quota-4":"4","Quota-6":"6","Default":"≤10"},
    "beam":{"Default":"4","Beam-8":"8","Beam-16":"16"},
    "heat":{"Heat-125":"125","Default":"250","Heat-500":"500"},
    "maps":{"Map-2":"2","Default":"4","Map-6":"6"},
    "time":{"Time-57-3":"57+3","Default":"55+5","Time-50-10":"50+10"},
}
XLABELS={
    "window":("规划窗口长度（ms）","Planning window (ms)"),
    "quota":("候选上限 / 实际平均候选数","Quota cap / mean evaluated group size"),
    "beam":("初始束宽","Initial beam width"),
    "heat":("热预测网格（ms）","Thermal grid (ms)"),
    "maps":("映射提名上限","Mapping limit"),
    "time":("搜索分界 + 调频预留（s）","Search split + refinement reserve (s)"),
}


def values(rows, field):
    return [float(r[field]) for r in rows if r.get(field) not in (None,"")]


def average(rows, field, fn=mean):
    v=values(rows,field)
    return fn(v) if v else np.nan


def sha(path):
    with path.open("rb") as f:
        return file_digest(f,"sha256").hexdigest()


class Charts:
    def __init__(self, lang):
        self.lang=lang
        folder=OUT/"figures"/lang
        folder.mkdir(parents=True,exist_ok=True)
        self.dest=folder
        self.files=[]
        self.tables={name:data.read(name) for name in (
            "cells","blocked","search_metrics","stage_ledger","flow_pairs","coverage","fixed_samples",
            "map_metrics","beam_metrics","thermal_error_summary")}
        self.by_arm={}
        for name,rows in self.tables.items():
            grouped=defaultdict(list)
            for r in rows:
                if "arm" in r:
                    grouped[r["arm"]].append(r)
            self.by_arm[name]=grouped

    def t(self,zh,en):
        return zh if self.lang=="zh" else en

    def save(self,fig,name):
        fig.canvas.draw()
        renderer=fig.canvas.get_renderer()
        for legend in fig.legends:
            box=legend.get_window_extent(renderer)
            assert fig.bbox.contains(*box.min) and fig.bbox.contains(*box.max), name
            assert all(not box.overlaps(a.get_tightbbox(renderer)) for a in fig.axes), name
        for extension in ("png","svg"):
            p=self.dest/(name+"."+extension)
            fig.savefig(p,dpi=320,facecolor="white",metadata={"Date":None} if extension=="svg" else {})
            self.files.append(dict(file=p.relative_to(OUT).as_posix(),sha256=sha(p)))
        plt.close(fig)

    def bars(self,ax,arms,rows,series,ylabel):
        x=np.arange(len(arms))
        for i,(label,value) in enumerate(series):
            y=[value(rows[a]) for a in arms]
            width=.72/len(series)
            pos=x+(i-(len(series)-1)/2)*width
            ax.bar(pos,y,width=width*.92,color=PALETTE[i],edgecolor=".25",linewidth=.45,
                   hatch=("", "//", "xx","..")[i%4],label=label)
            for z,v in zip(pos,y):
                if not np.isfinite(v):
                    ax.plot(z,.045,"x",color=".35",ms=4,transform=ax.get_xaxis_transform())
        ax.set_ylabel(ylabel)
        if len(series)>1:
            _, top=ax.get_ylim()
            ax.set_ylim(top=top*(1.43 if len(series)==2 else 1.62))
            ax.legend(loc="upper right",frameon=True,framealpha=.93,fontsize=8)

    def energy(self, ax, group, names):
        for i,arm in enumerate(names):
            rows=[r for r in self.by_arm["flow_pairs"][arm] if r["group"]==group]
            selected=[r for r in rows if r["common"]=="1"]
            x=[i+(j-(len(rows)-1)/2)*.032 for j,r in enumerate(rows) if r["common"]=="1"]
            y=values(selected,"change_pct")
            ax.scatter(x,y,s=12,color=PALETTE[0],alpha=.78)
            summary=next(r for r in self.by_arm["fixed_samples"][arm] if r["group"]==group)
            if summary["n"]!="0":
                ax.plot(i,float(summary["mean_change_pct"]),"D",mfc="white",mec=".14",ms=5)
            ax.annotate(f"n={len(y)}",(i,.97),xycoords=ax.get_xaxis_transform(),ha="center",va="top",fontsize=8)
            if not y:
                ax.plot(i,.06,"x",transform=ax.get_xaxis_transform(),color=".32",ms=4)
        ax.axhline(0,color=".39",lw=.75)
        ax.set_xlim(-.55,len(names)-.45)
        ax.margins(y=.22)
        ax.set_ylabel(self.t("同流能耗变化（%）","Paired energy change (%)"))

    def coverage(self, ax, names):
        self.bars(ax,names,self.by_arm["coverage"],(
            (self.t("安全交付","Safe runs"),lambda r:100*int(r[-1]["safe"])/36),
            (self.t("可靠任务流","Reliable flows"),lambda r:100*int(r[-1]["reliable"])/12),
        ),self.t("覆盖率（%）","Coverage (%)"))
        ax.set_ylim(0,145);ax.set_yticks([0,25,50,75,100])

    def group(self, group, name):
        arms=GROUPS[group]
        fig,axes=plt.subplots(2,2,figsize=(WIDTH,4.45),layout="constrained")
        aa,ab,ba,bb=axes.flat
        self.energy(aa,group,arms)
        self.coverage(ab,arms)
        metrics=self.by_arm["search_metrics"]
        tick=[TICKS[group][arm] for arm in arms]
        if group=="window":
            tick=[t+"\n"+self.t("共同","Shared") for t in tick[:-1]]+[tick[-1]+"\n"+self.t("原生","Native")]
            self.bars(ba,arms,metrics,(("",lambda r:average(r,"planned_layers")),),self.t("平均规划层数","Mean planning layers"))
            self.bars(bb,arms,self.by_arm["cells"],(("",lambda r:average(r,"first_s",median)),),self.t("首解中位时间（s）","Median first safe delivery (s)"))
        elif group=="quota":
            for i,arm in enumerate(arms):
                rows=metrics[arm]
                n=sum(values(rows,"groups"))
                tick[i]+=f"\n{sum(values(rows,'selected'))/n:.2f}" if n else "\n—"
            self.bars(ba,arms,metrics,tuple((self.t(zh,en),lambda r,f=field:average(r,f))
                for zh,en,field in (("原生生成","Generated","native_slots"),("保留评价","Selected","selected"))),
                self.t("平均候选总数","Mean candidates per run"))
            self.bars(bb,arms,metrics,tuple((self.t(zh,en),lambda r,f=field:average(r,f))
                for zh,en,field in (("生成","Generation","candidates_s"),("重放","Replay","replay_s"),("预测","Prediction","heat_s"))),
                self.t("均时（s）","Mean time (s)"))
        elif group=="beam":
            self.bars(ba,arms,self.by_arm["cells"],(("",lambda r:average(r,"first_s",median)),),self.t("首解中位时间（s）","Median first safe delivery (s)"))
            self.bars(bb,arms,metrics,tuple((self.t(zh,en),lambda r,f=field:average(r,f,median))
                for zh,en,field in (("尝试","Attempted","max_width_attempted"),("完成","Completed","max_width_completed"))),
                self.t("最大束宽的中位数","Median maximum beam width"))
        elif group=="heat":
            for i,grid in enumerate((125,250,500)):
                r=[row for row in self.tables["thermal_error_summary"] if int(row["grid_ms"])==grid]
                mean_error=average(r,"mae_C")
                if np.isfinite(mean_error):
                    ba.bar(i,mean_error,width=.6,color=PALETTE[0])
                else:
                    ba.plot(i,.08,"x",transform=ba.get_xaxis_transform(),color=".35")
            ba.set_ylabel(self.t("同排程平均绝对误差（°C）","Mean absolute error (°C)"))
            self.bars(bb,arms,metrics,(("",lambda r:average(r,"heat_s")),),self.t("预测均时（s）","Mean propagation time (s)"))
        elif group=="maps":
            self.bars(ba,arms,metrics,tuple((self.t(zh,en),lambda r,f=field:average(r,f))
                for zh,en,field in (("提名","Nominated","maps_nominated"),("启动","Started","maps_started"),("完成","Completed","maps_completed"))),
                self.t("平均映射数","Mean mappings per run"))
            self.bars(bb,arms,self.by_arm["stage_ledger"],(("",lambda r:average(r,"completed_dp")),),self.t("完成调频的均时（s）","Mean completed DP time (s)"))
        else:
            series=(("搜索构造","Construction","construct_and_score"),("认证","Certification","cert_and_write"),
                    ("调频","Frequency DP","completed_dp"))
            self.bars(ba,arms,self.by_arm["stage_ledger"],tuple((self.t(zh,en),lambda r,f=field:average(r,f))
                for zh,en,field in series),self.t("阶段均时（s）","Mean stage time (s)"))
            self.bars(bb,arms,self.by_arm["stage_ledger"],tuple((self.t(zh,en),lambda r,f=field:average(r,f))
                for zh,en,field in (("提名","Selection","selection"),("交接","Handoff","map_handoff"),("其余","Other","unattributed"))),
                self.t("阶段均时（s）","Mean stage time (s)"))
        for ax in axes.flat:
            ax.set_xticks(range(len(arms)),tick)
        for ax in axes[-1]:
            ax.set_xlabel(self.t(*XLABELS[group]))
        self.save(fig,name)

    def overview(self):
        arms=list(SETTINGS)
        fig,axs=plt.subplots(1,2,figsize=(WIDTH,5.05),layout="constrained",sharey=True,gridspec_kw={"width_ratios":(1.2,1)})
        for i,arm in enumerate(arms):
            rows=[r for r in self.by_arm["flow_pairs"][arm] if r["group"]=="overview"]
            changes=values(rows,"change_pct")
            x=[i+(j-5.5)*.045 for j,r in enumerate(rows) if r["change_pct"]]
            axs[0].scatter(changes,x,color=PALETTE[0],s=13)
            if changes:axs[0].plot(mean(changes),i,"D",mfc="white",mec=".2",ms=4.5)
            else:axs[0].plot(.055,i,"x",transform=axs[0].get_yaxis_transform(),color=".35")
            row=self.by_arm["coverage"][arm][-1]
            for offset,val,col in ((-.18,100*int(row["safe"])/36,PALETTE[0]),(.18,100*int(row["reliable"])/12,PALETTE[1])):
                axs[1].barh(i+offset,val,height=.32,color=col,edgecolor=".25",hatch="//" if offset>0 else None,linewidth=.45)
            if int(row["started"])==0:
                axs[1].plot(3,i,"x",color=".35")
        axs[0].axvline(0,color=".35",lw=.75)
        axs[0].set_yticks(range(len(arms)),[arm+f"  (n={len(values([r for r in self.by_arm['flow_pairs'][arm] if r['group']=='overview'],'change_pct'))})" for arm in arms],fontsize=8)
        axs[0].invert_yaxis()
        axs[0].set_xlabel(self.t("相对默认的能耗变化（%）","Energy change vs Default (%)"))
        axs[1].set_xlabel(self.t("覆盖率（%）","Coverage (%)"))
        axs[1].set_xticks((0,25,50,75,100));axs[1].set_xlim(0,103)
        from matplotlib.patches import Patch
        fig.legend(handles=[Patch(facecolor=PALETTE[0],label=self.t("安全交付","Safe runs")),
                            Patch(facecolor=PALETTE[1],hatch="//",label=self.t("可靠任务流","Reliable flows"))],
                   loc="outside lower center",ncol=2,frameon=False)
        self.save(fig,"07_overview")

    def heat_energy(self):
        fig,ax=plt.subplots(figsize=(WIDTH,3.2),layout="constrained")
        names=GROUPS["heat"]
        series={}
        for i,arm in enumerate(names):
            rows=[r for r in self.by_arm["flow_pairs"][arm] if r["group"]=="heat" and r["fixed_sample"]=="1"]
            for r in rows:
                series.setdefault(r["case"],[np.nan]*len(names))[i]=float(r["variant_J"])
        if series:
            for point in series.values():
                ax.plot(range(3),point,marker="o",ms=3,lw=.75,color="#6f8999",alpha=.7)
            ax.plot(range(3),np.mean(list(series.values()),axis=0),marker="D",ms=4.5,lw=1.45,color="#253f58",
                    label=self.t(f"固定共同可靠流均值（n={len(series)}）",f"Fixed-set mean (n={len(series)})"))
            fig.legend(loc="outside lower center",frameon=False)
        else:
            ax.text(.5,.5,self.t("无共同可靠流","No jointly reliable flows"),ha="center",transform=ax.transAxes)
        ax.set_xticks(range(3),["125","250","500"])
        ax.set_xlabel(self.t(*XLABELS["heat"]))
        ax.set_ylabel(self.t("系统总能耗（J）","System energy (J)"))
        self.save(fig,"04_thermal_system_energy")

    def sequence(self, group):
        fig,ax=plt.subplots(figsize=(WIDTH,3.15),layout="constrained")
        all_widths=set()
        for i,arm in enumerate(GROUPS[group]):
            if group=="beam":
                rows=self.by_arm["beam_metrics"][arm]
                widths=sorted({int(r["width"]) for r in rows})
                count=np.cumsum([sum(int(r["certified"]) for r in rows if int(r["width"])==w) for w in widths])
                all_widths.update(widths)
                if widths:
                    ax.step(widths,count,where="post",label=arm,color=PALETTE[i],lw=1.25,
                            ls=("-", "--", "-.")[i],marker=("o","s","^")[i],ms=4)
            else:
                rows=[r for r in self.by_arm["map_metrics"][arm] if r["completed"]=="1" and r["cumulative_J"]]
                base={(r["case"],r["rep"]):float(r["J_before"]) for r in rows if r["rank"]=="1" and r["J_before"]}
                curve=defaultdict(dict)
                for r in rows:
                    unit=(r["case"],r["rep"])
                    if unit in base:
                        rank=int(r["rank"])
                        curve[unit][rank]=100*(1-float(r["cumulative_J"])/base[unit])
                counts=[]
                for rank in range(1,SETTINGS[arm].maps+1):
                    vals=[pts[rank] for pts in curve.values() if rank in pts]
                    ax.scatter([rank]*len(vals),vals,s=10,color=PALETTE[i],alpha=.3)
                    counts.append([unit for unit,pts in curve.items() if set(range(1,rank+1)) <= pts.keys()])
                last=max((i for i,c in enumerate(counts,1) if c),default=0)
                if last:
                    fixed=counts[last-1]
                    ranks=range(1,last+1)
                    points=[mean(curve[unit][rank] for unit in fixed) for rank in ranks]
                    assert all(b>=a-1e-10 for a,b in zip(points,points[1:]))
                    ax.plot(list(ranks),points,label=f"{arm} (n={len(fixed)})",color=PALETTE[i],
                            lw=1.25,ls=("-", "--", "-.")[i],marker=("o","s","^")[i],ms=4)
        if group=="beam":
            ax.set_xscale("log",base=2)
            widths=sorted(all_widths)
            ax.set_xticks(widths,[str(i) for i in widths])
            ax.set_xlabel(self.t("实际束宽","Attempted beam width"))
            ax.set_ylabel(self.t("累计按时认证数","Cumulative on-time certificates"))
        else:
            ax.set_xlabel(self.t("提名位置","Nomination position"))
            ax.set_ylabel(self.t("累计安全节能率（%）","Cumulative safe energy savings (%)"))
            ax.set_xticks(range(1,7))
        fig.legend(loc="outside lower center",frameon=False,ncol=3)
        self.save(fig,"03_beam_expansion" if group=="beam" else "05_map_positions")


def main():
    if not data.read_json(OUT/"verification.json")["passed"]:raise RuntimeError("Verification failed")
    start,cpu=time.perf_counter(),time.process_time()
    fonts=configure()
    warnings.filterwarnings("error",message=r"Glyph .* missing from font")
    warnings.filterwarnings("error",message=r"constrained_layout not applied.*")
    files=[]
    for language in ("zh","en"):
        p=Charts(language)
        for group,name in zip(GROUPS,FILES):
            p.group(group,name)
        p.heat_energy()
        p.sequence("beam")
        p.sequence("maps")
        p.overview()
        files.extend(p.files)
    data.dump(OUT/"figures"/"manifest.json",dict(files=files,fonts=fonts,png_dpi=320,
        source_sha256={p.relative_to(OUT).as_posix():sha(p) for p in sorted(data.TABLES.glob("*.csv"))},
        cpu_s=time.process_time()-cpu,wall_s=time.perf_counter()-start))


if __name__=="__main__":
    main()
