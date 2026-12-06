"""Build paired tables and figure directly from frozen per-flow records."""
from platform_x1 import *
import csv
import statistics
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import MaxNLocator

METHODS=["Zhou-based","Li-based","CAuWS-based","Niknafs-based","Reference","Proposed-no-joint","Proposed"]
def percentage(base,target):return 100*(base-target)/base

def table(path,rows):
    with path.open("w",encoding="utf-8",newline="") as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)

def summarize():
    records=[json.loads((ROOT/"results"/(c["id"]+".json")).read_text()) for c in REG["cases"]]
    metrics=[]
    pairs=[]
    for r in records:
        cid=r["case"]["id"]
        for name,m in r["arms"].items():
            e=m.get("J")
            gap=None if e is None else 100*(e-r["lower_J"])/r["lower_J"]
            metrics.append(dict(flow=cid,method=name,requests=r["requests"],seconds=r["H_ticks"]/10000,
                safe=int(m["safe"]),energy_J=e,reference_J=m.get("reference_J"),
                temperature_dependent_J=None if e is None else e-m["reference_J"],
                lower_J=r["lower_J"],gap_over_lower_pct=gap,peak_C=m.get("peak"),
                upper_C=m.get("upper"),cross=m.get("cross_boundary"),switches=m.get("switches"),
                deadline_slack_ms=m.get("deadline_slack_ms"),certs=m["certs"],attempts=m["attempts"],
                wall_s=m.get("wall_s"),timeout=m.get("timeout"),winner_stage=m.get("stage"),
                plan=m.get("id"),mapping=m.get("mapping")))
        for base,target in [(b,"Proposed") for b in METHODS[:-1]]+[("Reference-no-joint","Proposed-no-joint")]:
            a,b=r["arms"].get(base,{}),r["arms"].get(target,{})
            gain=percentage(a["J"],b["J"]) if a.get("safe") and b.get("safe") else None
            pairs.append(dict(flow=cid,base=base,target=target,gain_pct=gain))
    table(ROOT/"flows.csv",metrics)
    table(ROOT/"paired.csv",pairs)
    summary=[]
    for tag,ids in [("new",set(c["id"] for c in REG["cases"] if c["id"].startswith("N"))),("regression",{"R01","R02"}),("long",{"L01","L02"}),("all",set(c["id"] for c in REG["cases"]))]:
        for base,target in dict.fromkeys((x["base"],x["target"]) for x in pairs):
            gains=[x["gain_pct"] for x in pairs if x["flow"] in ids and (x["base"],x["target"])==(base,target) and x["gain_pct"] is not None]
            tol=REG["tie_percent"]
            summary.append(dict(group=tag,base=base,target=target,n=len(gains),total=len(ids),
                mean=statistics.mean(gains) if gains else None,median=statistics.median(gains) if gains else None,
                minimum=min(gains,default=None),maximum=max(gains,default=None),wins=sum(x>tol for x in gains),
                ties=sum(abs(x)<=tol for x in gains),losses=sum(x< -tol for x in gains)))
    table(ROOT/"summary.csv",summary)
    ids=[c["id"] for c in REG["cases"] if c["id"].startswith("N")]
    plt.rcParams.update({"font.family":"serif","font.serif":["Times New Roman","DejaVu Serif"],
                         "font.size":10,"svg.fonttype":"none","svg.hashsalt":"x1-integration-20261206"})
    fig,axes=plt.subplots(3,1,figsize=(7.1,6.9),sharex=True,layout="constrained")
    for ax,names,labels in zip(axes,[METHODS[:2],METHODS[2:4],METHODS[4:6]],
               [["Zhou-based","Li-based"],["CAuWS-based","Niknafs-based"],
                ["Temperature-aware ranking","Joint timing and frequency"]]):
        for i,(base,label) in enumerate(zip(names,labels)):
            ys=[next(x["gain_pct"] for x in pairs if x["flow"]==cid and x["base"]==base and x["target"]=="Proposed") for cid in ids]
            ax.plot(ids,ys,marker=["o","x"][i],markersize=5,markerfacecolor="white",lw=1,
                    color=["#214864","#9c5234"][i],ls=["-","--"][i],label=label)
        ax.axhline(0,color=".45",lw=.7)
        ax.set_ylabel("Saving (%)")
        ax.grid(axis="y",alpha=.2)
        ax.yaxis.set_major_locator(MaxNLocator(5))
        ax.legend(loc="upper left",bbox_to_anchor=(0,1.25),ncol=2,frameon=False,fontsize=9)
        ax.spines[["right","top"]].set_visible(False)
    axes[-1].set_xlabel("New task flow")
    fig.savefig(ROOT/"savings.svg",metadata={"Date":None})
    fig.savefig(ROOT/"savings.png",dpi=300)
    plt.close(fig)
if __name__=="__main__":summarize()
