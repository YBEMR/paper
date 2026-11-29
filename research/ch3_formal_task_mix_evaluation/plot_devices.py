"""Heterogeneous resource allocation for actual representatives and matched flows."""
from statistics import mean
import matplotlib.pyplot as plt
from matplotlib.patches import Patch
import numpy as np
from figure_mix_data import FLOWS, LEVELS

METHODS=("Proposed","C2")
DEVICES=("gpu","npu")
COLORS=("#385e76","#91aaa5")
HATCHES=("", "//")
WIDTH=155/25.4

def device_figures(p):
    samples=p.d
    keys=lambda r:(int(r["mix_pct"]),r["case"],r["arm"])
    allocation={(keys(r),r["kind"],r["device"]):r for r in samples.tables["device_allocation"]}
    activity={(keys(r),r["device"]):r for r in samples.tables["device_activity"]}
    freqs={(keys(r),r["domain"],int(r["opp_index"])):r for r in samples.tables["frequency_residency"]}
    fixed=[c for c in FLOWS if all(samples.flow[t,c,m]["reliable"]=="1" for t in LEVELS for m in METHODS)]
    legend=[Patch(facecolor=co,edgecolor=".3",hatch=h,label=d.upper()) for co,h,d in zip(COLORS,HATCHES,DEVICES)]
    for case in (*FLOWS,"fixed"):
        def selected(level,method):
            return fixed if case=="fixed" else ([case] if samples.rep[level,case,method]["plan"] else [])
        def values(source,level,method,indices,column,scale=1):
            cases=selected(level,method)
            if not cases:return np.nan
            return scale*mean(float(source[((level,c,method),*indices)][column]) for c in cases)
        def labels(ax):
            pos=[i+(j-.5)*.38 for i in range(3) for j in range(2)]
            ax.set_xticks(pos,[m for t in LEVELS for m in METHODS],fontsize=8)
            ax.set_xlim(-.55,2.55)
            sec=ax.secondary_xaxis("top")
            sec.set_xticks(range(3),[f"{t}%" for t in LEVELS])
            sec.tick_params(length=0)
        fig,axes=plt.subplots(2,1,figsize=(WIDTH,4.45),layout="constrained")
        for ax,kind in zip(axes,"AB"):
            labels(ax)
            ax.set(ylabel=p.tr(f"{kind} 类分配（%）",f"Type {kind} allocation (%)"),ylim=(0,104))
            for i,t in enumerate(LEVELS):
                for j,m in enumerate(METHODS):
                    x=i+(j-.5)*.38
                    if not selected(t,m):
                        ax.plot(x,3,"x",color=".25");continue
                    bottom=0
                    for dev,co,h in zip(DEVICES,COLORS,HATCHES):
                        v=values(allocation,t,m,(kind,dev),"share_within_type",100)
                        ax.bar(x,v,width=.32,bottom=bottom,color=co,hatch=h,edgecolor=".25",linewidth=.55)
                        bottom+=v
                    assert abs(bottom-100)<1e-6
        tag=(p.tr("三比例共同可靠流","Reliable at all three mixes")+f" (n={len(fixed)})") if case=="fixed" else case
        axes[0].set_title(tag,loc="left",pad=15)
        p.legend(fig,legend,2);p.save(fig,"04_allocation_"+case)
        fig,axes=plt.subplots(2,1,figsize=(WIDTH,4.6),layout="constrained")
        for ax,col,scale,label in zip(axes,("busy_s","utilization"),(1,100),
                (p.tr("有效计算时间（s）","Busy time (s)"),p.tr("利用率（%）","Utilization (%)"))):
            labels(ax);ax.set_ylabel(label)
            if col=="utilization":ax.set_ylim(0,100)
            for i,t in enumerate(LEVELS):
                for j,m in enumerate(METHODS):
                    x=i+(j-.5)*.38
                    if not selected(t,m):
                        ax.plot(x,.035,"x",transform=ax.get_xaxis_transform(),color=".25");continue
                    for z,(dev,co,h) in enumerate(zip(DEVICES,COLORS,HATCHES)):
                        ax.bar(x+(z-.5)*.14,values(activity,t,m,(dev,),col,scale),width=.135,color=co,hatch=h,edgecolor=".25",linewidth=.55)
            if col=="busy_s":
                top=max((bar.get_height() for bar in ax.patches),default=1.0)
                ax.set_ylim(0,max(1.0,top*1.06))
                assert all(bar.get_height()<=ax.get_ylim()[1] for bar in ax.patches)
        axes[0].set_title(tag,loc="left",pad=15)
        p.legend(fig,legend,2);p.save(fig,"05_device_load_"+case)
        fig,axes=plt.subplots(3,2,figsize=(WIDTH,5.45),layout="constrained")
        for j,m in enumerate(METHODS):
            for i,(dom,n) in enumerate((("cpu",3),("gpu",10),("npu",3))):
                ax=axes[i,j]; levels=range(n); matrix=np.full((3,n),np.nan)
                for k,t in enumerate(LEVELS):
                    cs=selected(t,m)
                    if cs:
                        for opp in levels:
                            matrix[k,opp]=100*mean(float(freqs[(t,c,m),dom,opp]["residency_s"])/float(freqs[(t,c,m),dom,opp]["horizon_s"]) for c in cs)
                        assert abs(sum(matrix[k])-100)<1e-6
                im=ax.pcolormesh(np.arange(n+1)-.5,np.arange(4)-.5,matrix,shading="flat",cmap="Blues",vmin=0,vmax=100,rasterized=False)
                ax.set_ylim(2.5,-.5)
                for k,t in enumerate(LEVELS):
                    if not selected(t,m):ax.text((n-1)/2,k,"×",ha="center",va="center",color=".3")
                ax.set_xticks(list(levels),list(levels));ax.set_yticks(range(3),["30%","50%","70%"])
                ax.set_ylabel(dom.upper() if dom!="cpu" else p.tr("共享 CPU","Shared CPU"))
                if i==0:ax.set_title(m)
                if i==2:ax.set_xlabel(p.tr("频档编号","Frequency index"))
                ax.grid(False)
        fig.suptitle(tag)
        colorbar=fig.colorbar(im,ax=axes.ravel().tolist(),orientation="horizontal",shrink=.7,aspect=40,
                     label=p.tr("频档驻留比例（%）","Frequency residency (%)"))
        colorbar.solids.set_rasterized(False)
        p.save(fig,"06_frequency_"+case)
