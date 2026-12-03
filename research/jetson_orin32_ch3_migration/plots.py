"""Draw a shared warm-history performance trace, with an idle contrast."""

from pathlib import Path
import sys

import matplotlib as mpl
mpl.use("Agg")
import matplotlib.pyplot as plt

from runtime import HERE, OUT
from audit import csv_rows

sys.path.insert(0,str(HERE.parent/"jetson_orin_reference_mvp"))
from plot import style
style()
mpl.rcParams.update({"svg.hashsalt":"orin32-chapter3-migration","font.size":10})


def draw():
    data=csv_rows(OUT/"traces.csv.gz")
    fig,axes=plt.subplots(1,2,figsize=(8.6,3.65),layout="constrained",sharey=True)
    palette={"ordinary":("#537589","-","普通能耗"),"greedy":("#B47C2D","--","逐窗热优化"),
             "chapter3":("#A34442",":","第三章结构移植")}
    for ax,entry,title in zip(axes,("idle","warm"),("空闲入口","共同历史入口")):
        for method,(c,pattern,label) in palette.items():
            tr=[r for r in data if (r["case"],r["entry"],r["flow"],r["method"])
                 ==("P3",entry,"heavy",method)]
            if not tr:
                continue
            t=[float(r["time_s"]) for r in tr]
            h=[max(float(r[k]) for k in ("cpu","gpu","dla")) for r in tr]
            ax.plot(t,h,c=c,ls=pattern,lw=1.55,label=label)
            if method=="chapter3":
                ax.plot(t,[float(r["ttp"]) for r in tr],c="#507764",lw=1.15,ls="-.",label="第三章 TTP")
        ax.axhline(97,ls=":",lw=.8,color="#444444")
        ax.axhline(80,ls=":",lw=.8,color="#777777")
        ax.set(xlabel="优化流时间（s）",title=title)
        ax.grid(axis="y",alpha=.18)
    axes[0].set_ylabel("温度（°C）")
    axes[0].legend(frameon=False,loc="center right",bbox_to_anchor=(.99,.34))
    f=HERE/"figures"/"history_comparison"
    f.parent.mkdir(exist_ok=True,parents=True)
    fig.savefig(f.with_suffix(".png"),dpi=300)
    svg=f.with_suffix(".svg")
    fig.savefig(svg,metadata={"Date":None})
    svg.write_bytes(b"\n".join(x.rstrip() for x in svg.read_bytes().splitlines())+b"\n")
    fig.savefig(f.with_suffix(".pdf"),metadata={"CreationDate":None,"ModDate":None})
    plt.close(fig)


if __name__=="__main__":
    draw()
