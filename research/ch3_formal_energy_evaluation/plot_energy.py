"""Make the nine bilingual figures exclusively from this evaluation's archived evidence."""
import itertools
import math
import tempfile
import time
import warnings
from collections import defaultdict
from pathlib import Path
from statistics import mean, median

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib import font_manager
from matplotlib.lines import Line2D
from matplotlib.patches import Patch
from matplotlib.ticker import MaxNLocator
from PIL import Image

from formal_data import ARMS, CASES, OUT, digest, dump, read
from plot_physical import PhysicalEvidence, draw_temperatures, draw_components, draw_schedule

MAIN, AUX = ARMS[:5], ARMS[5:]
GROUPS = (("main", MAIN), ("aux", AUX))
FLOWS = [o["id"] for o in CASES]
TYPICAL = ("N02", "N09", "N12")
WIDTH = 155 / 25.4   # 210 mm A4 minus 29 mm and 26 mm thesis margins.
COLORS = dict(zip(ARMS, ("#204563", "#567e75", "#8b6638", "#78658e", "#515151", "#357c94", "#8a5f58")))
MARKS = dict(zip(ARMS, ("o", "s", "^", "D", "v", "P", "X")))
LINES = dict(zip(ARMS, ("-", "--", ":", "-.", (0,(4,1,1,1,1,1)), "--", "-.")))
FILLS = dict(zip(ARMS, ("", "//", "..", "xx", "\\\\", "++", "oo")))
RNUM = (1, 2, 3)


class Figures:
    def __init__(self, lang, dest):
        self.lang = lang
        self.dest = dest / lang
        self.dest.mkdir(parents=True, exist_ok=True)
        self.outputs = []
        self.cells = {(r["case"], r["arm"], int(r["rep"])): r for r in read("cells")}
        self.steps = defaultdict(list)
        for r in read("steps"):
            self.steps[r["case"], r["arm"], int(r["rep"])].append((float(r["t"]), float(r["J"])))
        self.values = {}
        for c, a in itertools.product(FLOWS, ARMS):
            values = []
            for i in RNUM:
                steps = self.steps[c, a, i]
                cell = self.cells.get((c, a, i), {})
                assert all(0 <= t <= 60 for t, _ in steps) and all(
                    t2 >= t1 and y2 < y1 for (t1, y1), (t2, y2) in zip(steps, steps[1:])
                )
                if steps:
                    assert cell["safe"] == "1" and math.isclose(float(cell["J"]), steps[-1][1])
                    values.append(float(cell["J"]))
                else:
                    assert cell.get("safe", "0") in ("0", "")
            self.values[c, a] = values

    def t(self, zh, en):
        return zh if self.lang == "zh" else en

    def label(self, ax, x=None, y=None):
        if x: ax.set_xlabel(self.t(*x))
        if y: ax.set_ylabel(self.t(*y))

    def legend(self, fig, handles, ncol=4):
        if handles:
            fig.legend(handles=handles, loc="outside lower center", ncol=ncol, frameon=False,
                       handlelength=1.7, columnspacing=1, handletextpad=.4, labelspacing=.35)

    def arm_handles(self, arms, kind):
        if kind == "bar":
            return [Patch(facecolor=COLORS[a], edgecolor="#242424", hatch=FILLS[a], label=a) for a in arms]
        return [Line2D([], [], color=COLORS[a], marker=MARKS[a], linestyle=LINES[a] if kind == "line" else "None",
                       markersize=4, linewidth=1.2, label=a) for a in arms]

    def save(self, fig, name, sources):
        fig.canvas.draw()
        renderer = fig.canvas.get_renderer()
        width, height = fig.get_size_inches() * fig.dpi
        for legend in fig.legends:
            box=legend.get_window_extent(renderer)
            if box.x0 < 0 or box.y0 < 0 or box.x1 > width or box.y1 > height:
                raise ValueError(f"Clipped legend: {name}")
            for ax in fig.axes:
                if ax.get_visible() and box.overlaps(ax.get_tightbbox(renderer)):
                    raise ValueError(f"Legend overlaps plotted panel: {name}")
        for label in fig.findobj(matplotlib.text.Text):
            if not label.get_visible() or not label.get_text():
                continue
            # Matplotlib may allocate off-axis tick labels during autoscaling.
            if label.axes is None and label not in fig.texts:
                continue
            bbox = label.get_window_extent(renderer)
            if bbox.width and bbox.height and (bbox.x0 < -2 or bbox.y0 < -2 or bbox.x1 > width+2 or bbox.y1 > height+2):
                raise ValueError(f"Outside figure {name}: {label.get_text()!r}")
        for suffix in ("svg", "png"):
            path = self.dest / (name + "." + suffix)
            fig.savefig(path, dpi=320, facecolor="white")
            if suffix == "png":
                with Image.open(path) as im:
                    assert min(im.info["dpi"]) >= 300 and im.convert("L").getextrema()[0] < 90
            self.outputs.append(dict(file=path.relative_to(OUT).as_posix(), sha256=digest(path.read_bytes()),
                                     sources=sources))
        plt.close(fig)

    def med(self, c, a, needed=2):
        values = self.values[c, a]
        return median(values) if len(values) >= needed else None

    def saving(self, c, a):
        left, right = self.med(c, "Proposed"), self.med(c, a)
        return None if left is None or right is None else 100*(right-left)/right

    def total_energy(self):
        ymax = max((median(v) for v in self.values.values() if v), default=1)*1.12
        for group, arms in GROUPS:
            fig, axes = plt.subplots(2, 2, figsize=(WIDTH, 4.15), layout="constrained", sharey=True)
            for ax, n in zip(axes.flat, (8, 10, 12, 16)):
                ids = [o["id"] for o in CASES if o["windows"] == n]
                ax.set_title(f"{n} s", loc="left")
                w = .82 / len(arms)
                for j, a in enumerate(arms):
                    for i, c in enumerate(ids):
                        x = i + (j-(len(arms)-1)/2)*w
                        value = self.med(c, a, 1)
                        if value is None:
                            ax.plot(x, .022, "x", ms=4, color="#333333", transform=ax.get_xaxis_transform())
                        else:
                            ax.bar(x, value, width=w*.93, color=COLORS[a], hatch=FILLS[a], edgecolor="#242424",
                                   linewidth=.55)
                            if len(self.values[c, a])==1:
                                ax.plot(x, value, "^", ms=3.5, color="black")
                ax.set_xticks(range(3), ids)
                ax.set_ylabel(self.t("系统总能耗（J）", "System energy (J)"))
                ax.set_ylim(0, ymax)
            marks=[Line2D([], [], linestyle="None", marker=m, color="#333", markersize=4, label=lab)
                   for m,lab in (("x",self.t("0/3 次成功","0/3 safe")),("^",self.t("1/3 次成功","1/3 safe")))]
            self.legend(fig, self.arm_handles(arms, "bar")+marks, 4)
            self.save(fig, "01_system_energy_"+group, ["tables/cells.csv"])

    def paired_savings(self):
        fig, axes = plt.subplots(3, 2, figsize=(WIDTH, 5.8), sharey=True, layout="constrained")
        for ax, a in zip(axes.flat, ARMS[1:]):
            pairs = [(i,self.saving(c,a)) for i,c in enumerate(FLOWS) if self.saving(c,a) is not None]
            ax.axhline(0, color=".4", lw=.65)
            ax.set_title(f"{a}   n = {len(pairs)}/12", loc="left")
            ax.set_xlim(.1,14.9)
            ax.set_xticks([1,4,8,12,14], ["01","04","08","12",self.t("均值","Mean")])
            ax.axvline(13, color=".65", lw=.6, ls=":")
            if pairs:
                ids, ys = zip(*pairs)
                ax.scatter(np.array(ids)+1, ys, marker=MARKS[a], color=COLORS[a], s=18)
                ax.scatter(14,mean(ys),marker="D",s=23,edgecolors="black",facecolors="white",zorder=3)
            else:
                ax.text(.5,.7,self.t("无共同可靠流","No reliable pair"),transform=ax.transAxes,ha="center")
            ax.yaxis.set_major_locator(MaxNLocator(4))
        fig.supylabel(self.t("相对基线节能率（%）","Energy saving against baseline (%)"))
        fig.supxlabel(self.t("任务流编号（N01–N12）与等权均值","Flow index (N01–N12) and equal-weight mean"))
        self.save(fig,"02_paired_energy_saving",["tables/cells.csv"])

    def safe_rates(self):
        fig, ax = plt.subplots(figsize=(WIDTH, 3.7), layout="constrained")
        for j,a in enumerate(ARMS):
            n=sum(len(self.values[c,a]) for c in FLOWS)
            m=sum(len(self.values[c,a])>=2 for c in FLOWS)
            for i,(k,den) in enumerate(((n,36),(m,12))):
                x=j+(i-.5)*.36
                ax.bar(x,100*k/den,.34,color=COLORS[a] if not i else "white",
                       hatch=None if not i else "//",edgecolor=COLORS[a],linewidth=1.1)
                ax.text(x,100*k/den+1.9,str(k),ha="center",fontsize=8.5)
        ax.set_xticks(range(7),ARMS)
        ax.axvline(4.5,ls=":",lw=.7,color="0.45")
        ax.set_ylim(0,114);ax.set_yticks(np.arange(0,101,25))
        ax.set_ylabel(self.t("成功比例（%）","Success rate (%)"))
        self.legend(fig,[Patch(facecolor="#567181",label=self.t("成功运行 / 36 次","Safe runs / 36")),
                         Patch(facecolor="white",edgecolor="#567181",hatch="//",
                               label=self.t("可靠成功流 / 12 条","Reliable flows / 12"))],2)
        self.save(fig,"03_safe_schedule_coverage",["tables/cells.csv"])

    def draw_counts(self, ax, arms, levels, count, labels, total):
        ax.grid(False)
        for i,a in enumerate(arms):
            for j,lev in enumerate(levels):
                n = count(a, lev)
                ax.add_patch(plt.Rectangle((j-.48,i-.44),.96,.88,facecolor="#e2eaed" if n else "#fafafa",
                                           linewidth=.4,edgecolor="#939e9f"))
                ax.text(j,i,f"{n}/{total}",ha="center",va="center",fontsize=8.5)
        ax.set(xlim=(-.52,len(levels)-.48),ylim=(len(arms)-.5,-.5))
        ax.set_xticks(range(len(levels)),labels);ax.set_yticks(range(len(arms)),arms)
        ax.tick_params(length=0)
        for sp in ax.spines.values(): sp.set_visible(False)

    def by_size(self):
        levels=(8,10,12,16)
        for group,arms in GROUPS:
            fig,axes=plt.subplots(3,1,figsize=(WIDTH,5.9),layout="constrained",
                                  gridspec_kw={"height_ratios":[1.2,1.2,.27*len(arms)+.4]})
            for ax,unit in zip(axes[:2],("J","req")):
                for j,n in enumerate(levels):
                    objs=[o for o in CASES if o["windows"]==n]
                    for i,a in enumerate(arms):
                        for k,o in enumerate(objs):
                            v=self.med(o["id"],a)
                            if v is None: continue
                            x=j+.70*(i-(len(arms)-1)/2)/len(arms)+(k-1)*.022
                            ax.scatter(x,v if unit=="J" else 1000*v/o["requests"],s=20,marker=MARKS[a],
                                       color=COLORS[a],edgecolors="white",linewidths=.3)
                ax.set(xlim=(-.5,3.5));ax.set_xticks(range(4),[f"{x} s" for x in levels])
                ax.set_ylabel(self.t("系统能耗（J）","System energy (J)") if unit=="J" else
                              self.t("单请求能耗（mJ）","Energy / request (mJ)"))
                ax.yaxis.set_major_locator(MaxNLocator(4))
            def count(a,n): return sum(len(self.values[o["id"],a])>=2 for o in CASES if o["windows"]==n)
            self.draw_counts(axes[2],arms,levels,count,[f"{x} s" for x in levels],3)
            axes[2].set_title(self.t("可靠成功流数 / 登记流数","Reliable / registered flows"),loc="left")
            self.legend(fig,self.arm_handles(arms,"point"),len(arms))
            self.save(fig,"04_energy_by_duration_"+group,["tables/cells.csv","../../ch4_independent_final/registration/cases.json"])

    def by_load(self):
        levels=("light","balanced","heavy")
        labs=[self.t("轻载为主","Mostly light"),self.t("轻重均衡","Balanced"),self.t("重载为主","Mostly heavy")]
        for group,arms0 in GROUPS:
            arms=[a for a in arms0 if a!="Proposed"]
            fig,axes=plt.subplots(2,1,figsize=(WIDTH,4.7),layout="constrained")
            ax=axes[0];ax.axhline(0,lw=.65,color=".4")
            for j,g in enumerate(levels):
                ids=[o["id"] for o in CASES if o["group"]==g]
                for i,a in enumerate(arms):
                    for k,c in enumerate(ids):
                        s=self.saving(c,a)
                        if s is not None:
                            x=j+.70*(i-(len(arms)-1)/2)/len(arms)+(k-1.5)*.025
                            ax.scatter(x,s,s=24,marker=MARKS[a],color=COLORS[a])
            ax.set_xlim(-.5,2.5);ax.set_xticks(range(3),labs)
            ax.set_ylabel(self.t("配对节能率（%）","Paired saving (%)"))
            display=("Proposed",*arms)
            def count(a,g):return sum(len(self.values[o["id"],a])>=2 for o in CASES if o["group"]==g)
            self.draw_counts(axes[1],display,levels,count,labs,4)
            axes[1].set_title(self.t("可靠成功流数 / 登记流数","Reliable / registered flows"),loc="left")
            self.legend(fig,self.arm_handles(arms,"point"),len(arms))
            self.save(fig,"05_saving_by_load_"+group,["tables/cells.csv","../../ch4_independent_final/registration/cases.json"])

    def anytime(self):
        for c in FLOWS:
            fig,axes=plt.subplots(3,2,figsize=(WIDTH,5.65),layout="constrained",sharex=True,sharey=True)
            for i in RNUM:
                for j,(_,arms) in enumerate(GROUPS):
                    ax=axes[i-1,j];missing=[]
                    for a in arms:
                        points=self.steps[c,a,i]
                        if not points:
                            missing.append(a);continue
                        ts,ys=zip(*points)
                        ax.step([*ts,60],[*ys,ys[-1]],where="post",color=COLORS[a],ls=LINES[a],lw=1.15)
                        ax.plot(ts[0],ys[0],marker=MARKS[a],ms=4,color=COLORS[a])
                    ax.set_xlim(0,60);ax.set_xticks([0,20,40,60])
                    ax.set_title(self.t(f"重复 {i}",f"Repeat {i}")+" · "+(
                        self.t("主对比","Main") if not j else self.t("辅助对比","Auxiliary")),loc="left")
                    if missing:
                        msg=self.t("未交付","No safe")+ "  "+", ".join(missing)
                        ax.text(.02,.98,msg,transform=ax.transAxes,ha="left",va="top",fontsize=8,
                                bbox=dict(facecolor="white",edgecolor="none",alpha=.9,pad=1))
            vals=[y for i in RNUM for a in ARMS for _,y in self.steps[c,a,i]]
            if vals:
                spread=max(max(vals)-min(vals),.02*min(vals),.01)
                axes[0,0].set_ylim(min(vals)-.1*spread,max(vals)+.27*spread)
            fig.supylabel(self.t("当前最优安全能耗（J）","Incumbent safe energy (J)"))
            for ax in axes[-1]:
                ax.set_xlabel(self.t("求解时间（s）","Solver time (s)"))
            self.legend(fig,self.arm_handles(ARMS,"line"),4)
            self.save(fig,f"06_incumbents_{c}",["tables/steps.csv","tables/cells.csv"])
        fig,axes=plt.subplots(2,2,figsize=(WIDTH,4.1),layout="constrained",sharex=True,sharey=True)
        for row,(_,arms) in zip(axes,GROUPS):
            for a in arms:
                first=sorted(steps[0][0] for (c,arm,i),steps in self.steps.items() if arm==a and steps)
                reliable=[]
                for c in FLOWS:
                    hits=sorted(self.steps[c,a,i][0][0] for i in RNUM if self.steps[c,a,i])
                    if len(hits)>=2: reliable.append(hits[1])
                for ax,times,den in zip(row,(first,sorted(reliable)),(36,12)):
                    x=[0,*times,60]; y=[0,*[100*n/den for n in range(1,len(times)+1)],100*len(times)/den]
                    ax.step(x,y,where="post",color=COLORS[a],ls=LINES[a],lw=1.15)
                    ax.plot(60,y[-1],color=COLORS[a],marker=MARKS[a],ms=3.5,clip_on=False)
                    ax.set(xlim=(0,60),ylim=(-3,104));ax.set_yticks([0,25,50,75,100])
        axes[0,0].set_title(self.t("安全运行 / 36 次","Safe runs / 36"),loc="left")
        axes[0,1].set_title(self.t("可靠任务流 / 12 条","Reliable flows / 12"),loc="left")
        fig.supylabel(self.t("安全覆盖率（%）","Safe coverage (%)"))
        for ax in axes[-1]: self.label(ax,x=("求解时间（s）","Solver time (s)"))
        self.legend(fig,self.arm_handles(ARMS,"line"),4)
        self.save(fig,"06_coverage_over_time",["tables/steps.csv","tables/cells.csv"])


def configure():
    def available(names):
        for name in names:
            try: return font_manager.FontProperties(fname=font_manager.findfont(name,fallback_to_default=False)).get_name()
            except ValueError: pass
        raise RuntimeError("Missing font family: "+", ".join(names))
    serif=available(("Times New Roman","Liberation Serif","STIXGeneral"))
    song=available(("SimSun","Noto Serif CJK SC","Noto Serif SC","Source Han Serif SC"))
    plt.rcParams.update({"font.family":[serif,song],"svg.fonttype":"none","svg.hashsalt":"formal-ch3-energy",
                        "axes.unicode_minus":False,
                        "font.size":9,"axes.titlesize":10,"axes.labelsize":9.5,"legend.fontsize":9,
                        "axes.spines.top":False,"axes.spines.right":False,"axes.linewidth":.75,
                        "axes.axisbelow":True,"axes.grid":True,"axes.grid.axis":"y",
                        "grid.linewidth":.45,"grid.color":"#d6dbdc","hatch.linewidth":.4,
                        "figure.constrained_layout.w_pad":.04,"figure.constrained_layout.h_pad":.055})
    return [serif,song]


def main():
    output=OUT/"figures"
    warnings.filterwarnings("error", message=r"Glyph .* missing from font")
    warnings.filterwarnings("error", message=r"constrained_layout not applied.*")
    fonts=configure()
    started=time.perf_counter();cpu=time.process_time()
    outputs=[]
    with tempfile.TemporaryDirectory() as scratch:
        physical=PhysicalEvidence(Path(scratch),TYPICAL)
        for lang in ("zh","en"):
            f=Figures(lang,output)
            f.total_energy();f.paired_savings();f.safe_rates();f.by_size();f.by_load();f.anytime()
            draw_temperatures(f,physical);draw_components(f,physical);draw_schedule(f,physical)
            outputs.extend(f.outputs)
    source_paths={s for row in outputs for s in row["sources"] if ":" not in s}
    source_sha256={s:digest((OUT/s).read_bytes()) for s in sorted(source_paths)}
    dump(output/"manifest.json",dict(fonts=fonts,png_dpi=320,page_width_mm=155,source_sha256=source_sha256,
         matplotlib=matplotlib.__version__,cpu_s=time.process_time()-cpu,wall_s=time.perf_counter()-started,
         files=outputs))


if __name__=="__main__":
    main()
