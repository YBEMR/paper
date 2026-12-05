"""Bilingual capacity, switching and paired thermal-objective figures."""
import ast
import os

import matplotlib as mpl
mpl.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager
import numpy as np

from base import HERE, read
from audit import lines

MODELS=["gpu_hot_B","symmetric_B","dla_hot_B"]
COLORS=["#36628f","#525252","#96704b"]
MARKS=["o","s","^"]
CAPS=["2","4","8","unrestricted"]


def labels(zh):
    return ["GPU 聚热 B","对称 B","DLA 聚热 B"] if zh else ["GPU-hot B","Symmetric B","DLA-hot B"]


def save(fig, stem, zh):
    directory=HERE/"figures"
    directory.mkdir(exist_ok=True)
    path=directory/f"{stem}_{'zh' if zh else 'en'}"
    fig.savefig(path.with_suffix(".png"),dpi=300)
    svg=path.with_suffix(".svg")
    fig.savefig(svg,metadata={"Date":None})
    text="\n".join(line.rstrip() for line in svg.read_text(encoding="utf-8").splitlines())+"\n"
    svg.write_text(text,encoding="utf-8",newline="\n")
    plt.close(fig)


def selectable(long):
    by={}
    for r in long:
        if r.get("digest"):
            by.setdefault((r["model"],r["digest"]),[]).append(r)
    return by


def capacity(zh, selections, long, relaxation):
    fig,ax=plt.subplots(figsize=(7.2,3),layout="constrained")
    for idx,(m,c,k) in enumerate(zip(MODELS,COLORS,MARKS)):
        y=2-idx
        steady=max((int(r["rate"]) for r in selections if r["model"]==m and r["status"]=="safe" and r["seconds"]=="1"),
                   default=468)
        inherited=max((int(n[0]["rate"]) for (name,_),n in long.items() if name==m and
                       n[0]["seconds"]=="1" and len(n)==2 and all(r["finite_status"]==r["tail_status"]=="safe" for r in n)),
                      default=468)
        integer=max(r["integer_service_upper_rps"] for r in relaxation if r["model"]==m
                    and r["rate"] is None and r["seconds"]==1)
        ax.hlines(y,468,integer,color="#cfcfcf",linewidth=1)
        ax.plot(468,y,"o",mfc="white",mec="#333333",markersize=5,
                label=("固定频率见证" if zh else "Fixed-frequency witness") if idx==0 else None)
        ax.plot(steady,y,k,color=c,markersize=7,mfc="none",
                label=("混合周期见证" if zh else "Mixed periodic witness") if idx==0 else None)
        ax.plot(inherited,y,k,color=c,markersize=4,
                label=("两种历史可进入" if zh else "Reachable from both histories") if idx==0 else None)
        ax.plot(integer,y,"|",color="#222222",markersize=13,
                label=("1 秒整数上界" if zh else "1 s integer upper bound") if idx==0 else None)
    ax.set_yticks([2,1,0],labels(zh))
    ax.set_ylim(-.5,2.4)
    ax.set_xlabel("服务率（请求/秒）" if zh else "Service rate (requests/s)")
    ax.grid(axis="x",color="#eeeeee")
    ax.legend(loc="upper left",bbox_to_anchor=(0,1.05),frameon=False,ncol=2,fontsize=8)
    save(fig,"capacity_comparison",zh)


def caps(zh, selections, long):
    fig,ax=plt.subplots(figsize=(7,3.15),layout="constrained")
    for idx,(m,c,k) in enumerate(zip(MODELS,COLORS,MARKS)):
        shift=(idx-1)*.09
        labeled=False
        for i,cap in enumerate(CAPS):
            choices=[r for r in selections if (r["model"],r["cap_per_s"],r["status"],r["seconds"])
                     ==(m,cap,"safe","1")]
            if not choices:
                continue
            best=max(int(r["rate"]) for r in choices)
            x=i+shift
            ax.plot(x,best,k,mfc="none",mec=c,ms=8,
                    label=labels(zh)[idx] if not labeled else None)
            labeled=True
            entry=[]
            for (model,_),h in long.items():
                if model!=m or len(h)!=2 or h[0]["seconds"]!="1":
                    continue
                if not all(n["finite_status"]==n["tail_status"]=="safe" for n in h):
                    continue
                if cap=="unrestricted" or all(max(ast.literal_eval(n["entry_switch_by_second"])+
                       ast.literal_eval(n["period_switch_by_second"]))<=int(cap) for n in h):
                    entry.append(int(h[0]["rate"]))
            if entry:
                ax.plot(x,max(entry),k,mfc=c,mec=c,ms=4)
    ax.axhline(468,color="#444444",linestyle=":",linewidth=1.05,
               label="固定频率 468" if zh else "Fixed-frequency 468")
    ax.set_xticks(range(4),["2","4","8","不另设上限"] if zh else ["2","4","8","Unrestricted"])
    ax.set_xlabel("每秒 GPU 切换上限" if zh else "GPU switches allowed per second")
    ax.set_ylabel("服务率（请求/秒）" if zh else "Service rate (requests/s)")
    ax.set_title("空心为周期，实心为两种历史均可按上限进入" if zh else
                 "Open: periodic. Filled: both histories within the cap.",fontsize=9)
    ax.grid(axis="y",color="#ececec")
    ax.legend(loc="best",fontsize=8,ncol=2,frameon=False)
    save(fig,"switch_caps",zh)


def pairs(zh,selections):
    fig,axes=plt.subplots(1,2,figsize=(7.4,3.2),layout="constrained")
    chosen=[r for r in selections if (r["model"],r["rate"],r["seconds"],r["cap_per_s"])
            ==("gpu_hot_B","470","1","unrestricted")]
    for j,(method,col,mark) in enumerate(zip(("Mixed-Ref","Mixed-Energy","Mixed-Thermal"),COLORS,MARKS)):
        group=sorted((r for r in chosen if r["method"]==method and r.get("digest")),key=lambda x:x["seed"])
        x=np.asarray([int(r["seed"])+1 for r in group])+(j-1)*.10
        for ax,key in zip(axes,("peak_hi_C","full_J")):
            ax.plot(x,[float(r[key]) for r in group],mark,color=col,label=method,ms=6)
            ax.set_xticks([1,2,3])
            ax.grid(axis="y",color="#ececec")
    axes[0].axhline(80,color="#242424",linestyle="--",linewidth=1)
    axes[0].set_ylabel("连续峰温上界（°C）" if zh else "Continuous peak upper bound (°C)")
    axes[1].set_ylabel("完整周期能耗（J）" if zh else "Full energy per period (J)")
    axes[0].legend(loc="lower left",frameon=False,fontsize=8)
    fig.supxlabel("配对重复，GPU 聚热 B，470 请求/秒" if zh else
                  "Paired runs, GPU-hot B, 470 requests/s")
    save(fig,"paired_470",zh)


if __name__=="__main__":
    policy=lines("mixed_results.csv")
    h=selectable(lines("replay_600s.csv"))
    bounds=read("integer_relaxation.json")
    for zh in (True,False):
        fonts=["Times New Roman","DejaVu Serif"]
        if zh:
            user=os.environ.get("XAVIER_CJK_FONT")
            if user:
                font_manager.fontManager.addfont(user)
                fonts.insert(0,font_manager.FontProperties(fname=user).get_name())
            else:
                fonts.insert(0,"Microsoft YaHei" if os.name=="nt" else "Noto Sans CJK SC")
        mpl.rcParams.update({"font.family":fonts,"font.size":10,"axes.spines.top":False,
                             "axes.spines.right":False,"svg.fonttype":"none","svg.hashsalt":"xavier-mixed"})
        capacity(zh,policy,h,bounds)
        caps(zh,policy,h)
        pairs(zh,policy)
