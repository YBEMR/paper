"""Render bilingual model-response figures from the reproducible calculations."""
import argparse
import csv
import gzip
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import FuncFormatter, FixedLocator, NullFormatter
import numpy as np

from run import map_heat
from thermal import HERE, from_payload, read_json


PALETTE = {"p1":"#43536A", "design":"#236D92", "cauws":"#A85435", "lump":"#2F7A62"}


def style(language):
    fonts = ["SimSun","Microsoft YaHei","DejaVu Sans"] if language == "zh" else [
        "Times New Roman","DejaVu Serif"]
    plt.rcParams.update({"font.family":fonts, "axes.unicode_minus":False, "font.size":9,
                         "svg.fonttype":"none", "svg.hashsalt":"xavier-reference-v1",
                         "pdf.fonttype":42, "axes.spines.top":False, "axes.spines.right":False,
                         "axes.linewidth":.8, "axes.labelpad":4, "legend.frameon":False})


def log_ticks(ax):
    ax.xaxis.set_major_locator(FixedLocator([.001,.01,.1,1,10,100,1000]))
    ax.xaxis.set_major_formatter(FuncFormatter(lambda value,_: f"{value:g}"))
    ax.xaxis.set_minor_formatter(NullFormatter())


def step_plot(models, label):
    f, panels = plt.subplots(1,2,figsize=(8.0,3.3),layout="constrained")
    a,b = panels
    lump = models["CAuWS_lumped"]
    t = np.linspace(0,600,241)
    for q,c in zip((5,15,25),("#43687D","#248174","#AC5638")):
        heat = lump.trajectory([0.],[q],t)[:,0]
        cool = lump.trajectory([heat[-1]],[0.],t)[:,0]
        a.plot(np.r_[t,t[1:]+600],35+np.r_[heat,cool[1:]],label=f"{q} W",color=c)
    a.axhline(85.,linewidth=.8,linestyle=":",color="#474747",label=label("85°C 诊断线","85°C diagnostic"))
    a.axvline(600,color="#777777",linestyle=":",linewidth=.7)
    a.set(xlabel=label("时间（s）","Time (s)"),ylabel=label("集总温度（°C）","Lumped temperature (°C)"),
          title=label("(a) CAuWS 集总升温与冷却","(a) CAuWS lumped heating and cooling"),xlim=(0,1200))
    a.legend(loc="upper right",ncol=2,fontsize=8)

    t = np.geomspace(1e-3,1200,330)
    for key, title, color, ls in [
        ("P1","P1",PALETTE["p1"],"-"),("central_design",label("Xavier 设计边界","Xavier design"),PALETTE["design"],"-"),
        ("central_pcb",label("Xavier 设计边界加 PCB","Xavier design + PCB"),PALETTE["design"],"--"),
        ("central_cauws",label("Xavier 静室匹配","Xavier still-room match"),PALETTE["cauws"],"-")]:
        m=models[key]
        response=m.trajectory(np.zeros(len(m.nodes)),map_heat(m,[0,1,0,0]),t)
        b.semilogx(t,response[:,m.nodes.index("GPU")],label=title,color=color,linestyle=ls)
    b.set(xlabel=label("时间（s）","Time (s)"),ylabel=label("GPU 温升（K）","GPU temperature rise (K)"),
          title=label("(b) 相同 GPU 热输入 1 W","(b) Common 1 W GPU heat step"))
    log_ticks(b)
    b.legend(loc="upper left",fontsize=8)
    return f


def switch_plot(models, label):
    f, panels = plt.subplots(1,2,figsize=(8.0,3.3),layout="constrained")
    t=np.geomspace(1e-3,1200,340)
    for i,ax in enumerate(panels):
        def relief(key):
            m=models[key]
            gpu=m.nodes.index("GPU")
            state=m.dc @ map_heat(m,[0,1,0,0])
            switched=m.trajectory(state,map_heat(m,[0,0,1,0]),t)
            return (state[gpu]-switched[:,gpu]) if i==0 else (max(state[:4])-switched[:,:4].max(axis=1))
        family=np.array([relief(k) for k in models if k.endswith("_pcb") and "cauws" not in k])
        ax.fill_between(t,family.min(axis=0),family.max(axis=0),color="#DCEAF2",label=label("设计边界模型族","Design-boundary family"))
        ax.semilogx(t,relief("central_pcb"),color=PALETTE["design"],label=label("Xavier 代表配置","Xavier central"))
        ax.semilogx(t,relief("P1"),color=PALETTE["p1"],linestyle="--",label="P1")
        ax.axhline(0,color="#757575",linewidth=.7)
        log_ticks(ax)
        ax.set(xlabel=label("换源后时间（s）","Time after transfer (s)"),ylabel=label("温降（K）","Temperature relief (K)"))
        for marker in (.25,1,10):
            ax.axvline(marker,color="#A6A6A6",linestyle=":",linewidth=.6)
    panels[0].set_title(label("(a) GPU 节点温降","(a) GPU temperature relief"))
    panels[1].set_title(label("(b) 当前最热节点温降","(b) Hottest-node temperature relief"))
    panels[0].legend(fontsize=8,loc="upper left")
    return f


def carry_plot(label):
    f, panels = plt.subplots(1,2,figsize=(8.0,3.3),layout="constrained")
    with gzip.open(HERE / "inheritance.csv.gz","rt",encoding="utf-8") as source:
        table = list(csv.DictReader(source))
    for ax,name,color,title in [
        (panels[0],"P1",PALETTE["p1"],label("(a) 原 P1","(a) Original P1")),
        (panels[1],"central_cauws",PALETTE["cauws"],label("(b) Xavier 静室匹配","(b) Xavier still-room match"))]:
        data = [row for row in table if row["condition"]=="common_low" and row["model"]==name]
        time = [float(row["time_s"]) for row in data]
        for col,legend,ls in [
            ("continuous_rise_C",label("连续继承","Continuous state"),"-"),
            ("reset_rise_C",label("每场景重置","Reset each scene"),"--")]:
            ax.plot(time,[35+float(row[col]) for row in data],color=color,label=legend,linestyle=ls)
        for boundary in (120,240,360,480):
            ax.axvline(boundary,color="#A2A2A2",linestyle=":",linewidth=.7)
        ax.set(xlim=(0,600),title=title,xlabel=label("时间（s）","Time (s)"),
               ylabel=label("最热节点温度（°C）","Hottest-node temperature (°C)"))
        ax.legend(fontsize=8)
    return f


def save(figure, folder, slug, preview):
    svg = folder / (slug+".svg")
    figure.savefig(svg, metadata={"Date":None})
    cleaned = "\n".join(line.rstrip() for line in svg.read_text(encoding="utf-8").splitlines())+"\n"
    svg.write_text(cleaned,encoding="utf-8",newline="\n")
    if preview is not None:
        figure.savefig(preview/(slug+".png"),dpi=300)
        figure.savefig(preview/(slug+".pdf"))
    plt.close(figure)


def main(preview=None):
    models={k:from_payload(v) for k,v in read_json("models.json").items()}
    folder = HERE / "figures"
    folder.mkdir(exist_ok=True)
    if preview is not None:
        preview.mkdir(parents=True,exist_ok=True)
    for language in ("zh","en"):
        style(language)
        def label(zh,en):
            return zh if language=="zh" else en
        save(step_plot(models,label),folder,"temperature_"+language,preview)
        save(switch_plot(models,label),folder,"transfer_"+language,preview)
        save(carry_plot(label),folder,"inheritance_"+language,preview)


if __name__ == "__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--preview-dir",type=Path)
    main(p.parse_args().preview_dir)
