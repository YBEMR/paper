"""Certified seed and retiming outcomes for the registered 49.6 °C condition."""
from pathlib import Path
import gzip
import json
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager

HERE=Path(__file__).resolve().parent
name="thermal_PHHI_49.6.json.gz"
if (HERE/"results"/name).is_file():
    record=json.loads(gzip.decompress((HERE/"results"/name).read_bytes()))
else:
    record=json.loads(gzip.decompress((HERE/"evidence.json.gz").read_bytes()))[name]
a=record["arms"]["HotEnergy"]
v=a["certificates"]
font=next((f for f in ("SimSun","Noto Serif CJK SC") if any(x.name==f for x in font_manager.fontManager.ttflist)),"DejaVu Serif")
plt.rcParams.update({"font.family":["Times New Roman",font],"font.size":10,"pdf.fonttype":42,
                     "axes.spines.top":False,"axes.spines.right":False,"axes.unicode_minus":False})
fig,ax=plt.subplots(figsize=(5.55,2.85),layout="constrained")
for row in a["refinements"]:
    first,last=v[row["origin"]],v[row["result"]]
    ax.annotate("",xy=(last["peak"],last["J"]),xytext=(first["peak"],first["J"]),
                arrowprops=dict(arrowstyle="->",color=".64",lw=.8,shrinkA=3,shrinkB=4))
ax.scatter([v[k]["peak"] for k in a["seeds"]],[v[k]["J"] for k in a["seeds"]],s=20,
           facecolors="none",edgecolors=".38",label="构造种子")
for safe,marker,color,label in [(True,"o","#307564","调频后通过"),(False,"x","#794b31","调频后超限")]:
    vs=[v[s["result"]] for s in a["refinements"] if v[s["result"]]["safe"]==safe]
    ax.scatter([w["peak"] for w in vs],[w["J"] for w in vs],s=28,marker=marker,color=color,label=label,zorder=3)
ax.axvline(record["limit_C"],ls="--",lw=1,color=".3",label="温限")
ax.set_xlabel("事件峰温（°C）")
ax.set_ylabel("整机能耗（J）")
ax.legend(frameon=False,fontsize=8,ncol=2,loc="best")
folder=HERE.parent.parent/"latex"/"figures"/"x1_candidate_recovery"
folder.mkdir(parents=True,exist_ok=True)
fig.savefig(folder/"recovery.pdf",bbox_inches="tight",pad_inches=.04)
