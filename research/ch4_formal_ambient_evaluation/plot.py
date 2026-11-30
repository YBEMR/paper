"""Draw the six prespecified bilingual paper figures from formal results."""
from collections import defaultdict
import warnings

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
import numpy as np

from analyze import ARMS, IDS, OUT, TEMPS, data
from plot_energy import configure

COLORS = ("#285879","#548B79","#A16B38")
MARKERS = ("o","s","^")
STYLES = ("-","--",":")
CASES = ("N02","N08","N12")
NAMES = ("coverage","first_safe","quality_rate","quality_speedup","energy_loss","incumbent_steps")


class Figures:
    def __init__(self, lang):
        self.zh = lang=="zh"
        self.lang = lang
        self.path = OUT/"figures"/lang
        self.path.mkdir(parents=True,exist_ok=True)
        self.labels = ((r"第四章",r"第三章 20 s",r"第三章 60 s") if self.zh else ARMS)
        self.x = np.arange(3)

    def txt(self, zh, en):
        return zh if self.zh else en

    def layout(self, title, y, *, width=6.2, height=3.35, shape=(1,1), **kwargs):
        fig, axes = plt.subplots(*shape, figsize=(width,height), layout="constrained", **kwargs)
        fig.suptitle(title,fontsize=12)
        fig.supxlabel(y,fontsize=9,x=.04,ha="left",y=.88)
        fig.get_layout_engine().set(rect=(0,0,1,.84))
        return fig,axes

    def temp_axis(self, ax, labels=None):
        ax.set_xticks(self.x,labels or [f"{t} °C" for t in TEMPS])
        ax.set_xlim(-.53,2.53)
        ax.grid(axis="y",alpha=.2,zorder=0)
        ax.spines[["right","top"]].set_visible(False)

    def legend(self, fig, cols=3, arms=3):
        handles = [Line2D([],[],color=COLORS[i],ls=STYLES[i],
                    marker=MARKERS[i],label=self.labels[i],ms=5) for i in range(arms)]
        fig.legend(handles=handles,loc="outside lower center",ncol=cols,frameon=False,fontsize=8.6)

    def export(self, fig, index):
        fig.canvas.draw()
        for fmt in ("png","svg"):
            f = self.path/f"{index:02d}_{NAMES[index-1]}.{fmt}"
            fig.savefig(f,format=fmt,dpi=320,facecolor="white",
                        metadata={"Date":None} if fmt=="svg" else None)
        plt.close(fig)

    def coverage(self):
        fig,ax=self.layout(self.txt("不同环境温度下的可靠任务流覆盖率","Reliable flow coverage across ambient temperatures"),
            self.txt("可靠覆盖率（%）","Reliable flow coverage (%)"))
        rows = {(int(r["temperature"]),r["arm"]):r for r in data.read("safety_summary")}
        for i,arm in enumerate(ARMS):
            n = [int(rows[t,arm]["reliable_flows"]) for t in TEMPS]
            x = self.x+(i-1)*.23
            z = np.array(n)*100/12
            ax.bar(x,z,.21,color=COLORS[i],edgecolor=".25",lw=.6,zorder=3)
            for p,h,nn in zip(x,z,n):
                ax.text(p,h+2,f"{nn}/12",ha="center",va="bottom",size=8)
        self.temp_axis(ax)
        ax.set(ylim=(0,114),yticks=(0,25,50,75,100))
        self.legend(fig)
        self.export(fig,1)

    def first(self):
        fig,ax=self.layout(self.txt("不同环境温度下的配对首解时间","Paired first safe delivery across ambient temperatures"),
                           self.txt("首解交付时间（s）","First safe delivery (s)"))
        rows = data.read("paired_first")
        ticks = []
        for i,t in enumerate(TEMPS):
            pairs = [r for r in rows if int(r["temperature"])==t and r["comparator"]=="Ch3-20" and r["saving_s"]]
            ticks.append(f"{t} °C\n"+self.txt("共同成功","Common")+" n="+str(len(pairs)))
            for j,r in enumerate(pairs):
                x = np.array([i-.16,i+.16])+((j%9)-4)*.009
                y = [float(r[k]) for k in ("ch4_s","base_s")]
                ax.plot(x,y,color=".43",alpha=.27,lw=.65,zorder=2)
                for xx,yy,mark,col in zip(x,y,MARKERS,COLORS):
                    ax.plot(xx,yy,marker=mark,color=col,alpha=.65,ms=3,ls="none",zorder=3)
        self.temp_axis(ax,ticks)
        ax.set_ylim(bottom=0)
        self.legend(fig,cols=2,arms=2)
        self.export(fig,2)

    def quality(self):
        fig,ax=self.layout(self.txt("不同环境温度下的高质量安全排程达标率","High-quality safe delivery across ambient temperatures"),
                           self.txt("1% 容差达标率（%）","Attainment at 1% tolerance (%)"))
        rows = {(int(r["temperature"]),r["arm"]):r for r in data.read("quality_summary") if r["tolerance_pct"]=="1"}
        for i,a in enumerate(ARMS):
            for j,t in enumerate(TEMPS):
                r=rows[t,a]
                if not r["rate"]:
                    continue
                x=j+(i-1)*.22
                value=100*float(r["rate"])
                ax.bar(x,value,.2,color=COLORS[i],edgecolor=".24",lw=.5,zorder=3)
                ax.text(x,value+2,f'{r["hits"]}/{r["with_reference"]}',ha="center",fontsize=8)
        ticks=[f'{t} °C\n'+self.txt("缺参照","No reference")+f' {rows[t,"Ch4"]["missing_reference"]}/36' for t in TEMPS]
        self.temp_axis(ax,ticks)
        ax.set(ylim=(0,114),yticks=(0,25,50,75,100))
        self.legend(fig)
        self.export(fig,3)

    def speedup(self):
        fig,ax=self.layout(self.txt("不同环境温度下的等质量加速比","Matched-quality speedup across ambient temperatures"),
                           self.txt("配对加速比（倍）","Paired speedup (×)"))
        rows = data.read("paired_target_summary")
        highest = 1.
        for i,base in enumerate(ARMS[1:]):
            for j,t in enumerate(TEMPS):
                r = next(r for r in rows if int(r["temperature"])==t and r["comparator"]==base and r["tolerance_pct"]=="1")
                if not r["median_speedup"]:
                    continue
                x=j+(i-.5)*.22
                value=float(r["median_speedup"])
                highest=max(highest,value)
                ax.scatter(x,value,c=COLORS[i+1],marker=MARKERS[i+1],s=28,zorder=4)
                ax.annotate("n="+r["both"],(x,value),xytext=(0,6),textcoords="offset points",ha="center",fontsize=8)
        self.temp_axis(ax,[f"{t} °C" if any(r["temperature"]==str(t) and r["tolerance_pct"]=="1" and r["both"]!="0" for r in rows)
                           else f"{t} °C\n"+self.txt("共同达标","Both achieved")+" n=0" for t in TEMPS])
        ax.axhline(1,color=".42",ls="--",lw=.7)
        ax.set_ylim(0,highest*1.24)
        handles=[Line2D([],[],color=COLORS[i],marker=MARKERS[i],ls="none",label=self.labels[i]) for i in (1,2)]
        fig.legend(handles=handles,loc="outside lower center",ncol=2,frameon=False)
        self.export(fig,4)

    def energy(self):
        fig,axes=self.layout(self.txt("第四章相对第三章 60 秒版的能耗损失","Chapter 4 energy loss relative to Ch3-60"),
            self.txt("能耗变化（%）","Energy change (%)"),height=6.25,shape=(3,1),sharex=True,sharey=True)
        rows = data.read("energy_loss")
        totals = data.read("energy_summary")
        for ax,t in zip(axes,TEMPS):
            energy = {r["case"]:r for r in rows if int(r["temperature"])==t and r["comparator"]=="Ch3-60"}
            total = next(r for r in totals if int(r["temperature"])==t and r["comparator"]=="Ch3-60")
            for i,c in enumerate(IDS):
                r=energy[c]
                if r["loss_pct"]:
                    ax.bar(i,float(r["loss_pct"]),.55,color=COLORS[0],edgecolor=".24",lw=.45,zorder=3)
                else:
                    no_safe = r["ch4_success"]=="0" or r["base_success"]=="0"
                    ax.plot(i,.07,"x" if no_safe else "o",mfc="none",transform=ax.get_xaxis_transform(),color=".32",ms=4)
            ax.axhline(0,color=".38",lw=.6)
            note = f"{t} °C"
            if total["mean_loss_pct"]:
                avg,mx=float(total["mean_loss_pct"]),float(total["max_loss_pct"])
                note += self.txt(f"   均值 {avg:+.2f}%   最大损失 {mx:+.2f}%",f"   Mean {avg:+.2f}%   Maximum {mx:+.2f}%")
            ax.set_title(note,loc="left",fontsize=9)
            ax.margins(y=.16)
            ax.spines[["right","top"]].set_visible(False)
        axes[-1].set_xticks(range(12),IDS,fontsize=8)
        handles=[Line2D([],[],ls="none",marker=m,color=".35",mfc="none",label=l) for m,l in
                 (("x",self.txt("至少一方无安全解","No safe solution for either or both")),
                  ("o",self.txt("少于两次共同可靠门槛","Below the two-success threshold")))]
        fig.legend(handles=handles,loc="outside lower center",ncol=2,frameon=False,fontsize=8)
        self.export(fig,5)

    def incumbents(self):
        fig,axes=self.layout(self.txt("典型任务流的安全在位解能耗随时间演化","Safe incumbent energy over time for selected flows"),
            self.txt("总能耗（J）","Total energy (J)"),width=7.6,height=6.45,shape=(3,3),sharex=True)
        rows=defaultdict(list)
        for r in data.read("steps"):
            if r["case"] in CASES:
                rows[data_key(r)].append(r)
        cells = {data_key(r):r for r in data.read("cells")}
        for i,t in enumerate(TEMPS):
            for j,c in enumerate(CASES):
                ax=axes[i,j]
                counts=[]
                for k,a in enumerate(ARMS):
                    good=0
                    for rep in (1,2,3):
                        row=cells.get((t,c,a,rep),{})
                        curve=rows[t,c,a,rep] if row.get("safe")=="1" else []
                        if not curve:
                            continue
                        good+=1
                        x=[float(r["t"]) for r in curve]+[float(row["bound"])]
                        y=[float(r["J"]) for r in curve]+[float(curve[-1]["J"])]
                        ax.step(x,y,where="post",color=COLORS[k],ls=STYLES[k],alpha=.72,lw=1)
                    counts.append(good)
                ax.set_title(f"{t} °C · {c}",fontsize=9,loc="left")
                ax.text(.97,.96,self.txt("成功 ","Safe ")+" / ".join(str(x) for x in counts),
                        transform=ax.transAxes,va="top",ha="right",fontsize=8)
                if not any(counts):
                    ax.set_yticks([])
                ax.margins(y=.23)
                ax.set(xlim=(0,61),xticks=(0,20,40,60))
                ax.grid(axis="y",alpha=.16)
                ax.spines[["right","top"]].set_visible(False)
        fig.supxlabel(self.txt("求解时间（s）","Solver time (s)"),fontsize=9,y=.07)
        fig.get_layout_engine().set(rect=(0,.08,1,.76))
        fig.text(.04,.88,self.txt("总能耗（J）","Total energy (J)"),fontsize=9)
        self.legend(fig)
        self.export(fig,6)


def data_key(row):
    return int(row["temperature"]),row["case"],row["arm"],int(row["rep"])


def main():
    configure()
    matplotlib.rcParams.update({"svg.fonttype":"none","font.size":9,"axes.linewidth":.7,"figure.facecolor":"white"})
    warnings.filterwarnings("error",message=r"Glyph .* missing")
    for lang in ("zh","en"):
        f=Figures(lang)
        for make in (f.coverage,f.first,f.quality,f.speedup,f.energy,f.incumbents):
            make()


if __name__=="__main__":
    main()
