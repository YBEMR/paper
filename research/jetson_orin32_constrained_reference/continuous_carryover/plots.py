"""Paper-style figures from selected finite traces and certified period witnesses."""

import argparse
from pathlib import Path
import sys

import matplotlib as mpl
mpl.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from engine import CASES, OUT, NODE, csv_rows, fixed, ledger, make_stream, save, setup
from sweep import action_row
from thermal import Thermal

sys.path.insert(0,str(OUT.parents[2]/"jetson_orin_reference_mvp"))
from plot import style

style()
mpl.rcParams.update({"svg.hashsalt":"orin32-continuous-fifo", "font.size":10})
BLUE="#266492"
RED="#A44D40"
GREEN="#477B64"


def draw(output,figures):
    figures.mkdir(parents=True,exist_ok=True)
    rows=csv_rows(output/"constant_P3.csv.gz")
    rows=[r for r in rows if r["profile"]=="B" and r["inherited_envelope_ok"]=="1"
          and r["periodic"] in ("safe","hot","unresolved")]
    safe=[r for r in rows if r["periodic"]==r["startup_status"]=="safe"]
    ordinary=min(rows,key=lambda r:float(r["energy_j"]))
    winners=[("energy",ordinary)] + ([("safe",min(safe,key=lambda r:float(r["energy_j"])))] if safe else [])
    el,net,bypass=setup(CASES[2])
    th=Thermal(net,el,bypass)
    stream=make_stream("B",((60,12),))
    ledger_rows=[]
    for label,row in winners:
        s=fixed(stream,el,action_row(row))
        L=ledger(s,el,bypass,4,6)
        _,_,_,_,v=th.run(L,th.fixed_point(L),True)
        for t,values in zip(np.r_[4.,L[1]]-4,v):
            ledger_rows.append(dict(recipe=label,time_s=t,**dict(zip(NODE,values))))
    save(output,"periodic_trace_plot",ledger_rows,True)
    data=csv_rows(output/"strategy_traces.csv.gz")
    fig,axes=plt.subplots(1,2,figsize=(8.8,3.7),layout="constrained")
    ax=axes[0]
    for recipe in ("energy","joint"):
        trace=[r for r in data if (r["case"],r["profile"],r["flow"],r["policy"])==("P3","B","light_heavy",recipe)]
        if not trace:
            continue
        t=[float(r["time_s"]) for r in trace]
        hot=[max(float(r[n]) for n in ("cpu","gpu","dla")) for r in trace]
        ax.plot(t,hot,color=BLUE if recipe=="energy" else RED,ls="-" if recipe=="energy" else "--",
                lw=1.35,label="能耗" if recipe=="energy" else "联合")
        if recipe=="energy":
            ax.plot(t,[float(r["ttp"]) for r in trace],color=GREEN,ls=":",lw=1.25,label="能耗方案 TTP")
    ax.axvline(20,ls=":",lw=.8,color='#888888')
    ax.axhline(97,ls="--",lw=.8,color='#555555')
    ax.axhline(80,ls=":",lw=.8,color='#777777')
    ax.set(xlabel="经过时间（s）",ylabel="温度（°C）",title="(a) 轻载接重载")
    ax.legend(frameon=False,loc="lower right")
    ax=axes[1]
    for (label,_),c in zip(winners,(BLUE,RED)):
        sub=[r for r in ledger_rows if r["recipe"]==label]
        t=[r["time_s"] for r in sub]
        hot=[max(r[n] for n in ("cpu","gpu","dla")) for r in sub]
        ax.plot(t,hot,c=c,lw=1.35,label="能耗最低" if label=="energy" else "安全最低能耗")
    ax.axhline(97,ls="--",lw=.8,color='#555555')
    ax.axhline(99,ls=":",lw=.8,color='#777777')
    ax.set(xlabel="完整周期内时间（s）",ylabel="最高计算节点温度（°C）",title="(b) 持续重载热固定点")
    ax.legend(frameon=False,loc="center right")
    for ax in axes:
        ax.grid(axis="y",alpha=.20)
    name=figures/"continuous_periodic"
    fig.savefig(name.with_suffix(".png"),dpi=300)
    svg=name.with_suffix(".svg")
    fig.savefig(svg,metadata={"Date":None})
    svg.write_bytes(b"\n".join(line.rstrip() for line in svg.read_bytes().splitlines())+b"\n")
    fig.savefig(name.with_suffix(".pdf"),metadata={"CreationDate":None,"ModDate":None})
    plt.close(fig)


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--output",type=Path,default=OUT)
    p.add_argument("--figures",type=Path,default=OUT.parent/"figures")
    a=p.parse_args()
    draw(a.output,a.figures)
