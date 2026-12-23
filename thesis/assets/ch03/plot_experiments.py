#!/usr/bin/env python3
"""Rebuild chapter 3 figures from the frozen MixedPrefix records; does not run a scheduler.
From repository root: python thesis/assets/ch03/plot_experiments.py
Optionally provide --data DIR with the explicitly listed archived inputs (see DATA).
"""
import argparse, gzip, hashlib, io, json, os, runpy, subprocess, tempfile
from pathlib import Path
from functools import lru_cache
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
import numpy as np
import pandas as pd
from scipy.linalg import expm
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager
from matplotlib.lines import Line2D
from matplotlib.patches import Patch
from matplotlib.ticker import MaxNLocator

EXACT="918a0f0c99a3547c71da99d31889cee1aacfe87c"
SUP="4fec731fb28861ee8b3d5000379eb3046159be40"
CORE="1e9231485906af8860b72158d0994e4cb42b14a8"
A="research/x1_ch3_simplified_candidate_20261217/localstudy/tables/"
B="research/x1_ch3_exact_supplement_20261217/exact_add/"
C="research/x1_ch3_core_candidate_20261214/algorithm/engine/"
DATA={"formal_energy.csv":(EXACT,A+"formal_energy.csv"),"paper127.csv":(SUP,B+"tables/paper127.csv"),"cold9.csv":(SUP,B+"tables/cold9.csv"),"cold.csv":(SUP,B+"tables/cold.csv"),"templates.csv":(EXACT,A+"templates.csv"),
      "cold1--four_mix_8.json.gz":(SUP,B+"out/cold1--four_mix_8.json.gz"),"profile_x1.py":(CORE,C+"profile_x1.py"),"four.json":(CORE,C+"four.json"),"variants.json":(CORE,C+"variants.json")}
parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument("--repo",type=Path,default=Path.cwd())
parser.add_argument("--data",type=Path)
parser.add_argument("--out",type=Path,default=Path(__file__).resolve().parent)
args=parser.parse_args()
args.out.mkdir(parents=True,exist_ok=True)
def read(name):
    if args.data:return (args.data/name).read_bytes()
    ref,p=DATA[name]
    return subprocess.check_output(["git","-C",str(args.repo),"show",f"{ref}:{p}"])
def csv(name):return pd.read_csv(io.BytesIO(read(name)),encoding="utf-8-sig")
E=csv("formal_energy.csv").set_index("tag")
R=csv("paper127.csv").set_index("tag")
cold=csv("cold.csv").set_index("tag")
C9=csv("cold9.csv")
assert len(E)==88 and len(R)==127 and R.normalized_hash.nunique()==115
cols=["Exact","Zhou","Li","cauws","niknafs"]
names=["MixedPrefix","Zhou","Li","CAuWS","Niknafs"]
colors=["#A13D39","#426D99","#5B8758","#B28A3C","#77718D"]
marks=["o","s","^","D","v"]
styles=["-","--","-.",":",(0,(5,2,1,2))]
hatches=["","//","\\\\","..","xx"]
# Use serif Latin and Song-like CJK. Fall back to the fonts installed on the plotting machine.
available={f.name for f in font_manager.fontManager.ttflist}
latin=next((n for n in ["Times New Roman","Liberation Serif","DejaVu Serif"] if n in available),"DejaVu Serif")
# XeLaTeX/PDF viewers must receive a genuine TrueType face, not a CFF/OTF
# face declared as TrueType. Convert the installed Noto Serif SC glyphs to
# quadratic outlines using the same approach as the chapter's existing figures.
from fontTools.ttLib import TTCollection, TTFont
from fontTools.fontBuilder import FontBuilder
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.pens.cu2quPen import Cu2QuPen
font_temp=tempfile.TemporaryDirectory()
def chinese_font(dest):
    source=Path(subprocess.check_output(["fc-match","-f","%{file}","Noto Serif CJK SC:style=Regular"],text=True))
    if source.suffix.lower()==".ttc":
        selected=next(f for f in TTCollection(source).fonts if "Noto Serif CJK SC" in f["name"].getDebugName(1))
    else:
        selected=TTFont(source)
    # Include all non-ASCII characters in the script's chart labels, and ASCII.
    chars={chr(i) for i in range(32,127)}|{c for c in Path(__file__).read_text(encoding="utf-8") if ord(c)>127}
    cmap={c:g for c,g in selected.getBestCmap().items() if chr(c) in chars}
    if not all(ord(c) in cmap for c in chars if '\u4e00'<=c<='\u9fff'):
        raise RuntimeError("Missing Chinese glyphs from the installed SC font")
    gs=selected.getGlyphSet(); order=[".notdef"]+sorted(set(cmap.values())-{".notdef"})
    glyphs={}
    for n in order:
        pen=TTGlyphPen(gs)
        gs[n].draw(Cu2QuPen(pen,max_err=.7,reverse_direction=True))
        glyphs[n]=pen.glyph()
    fb=FontBuilder(selected["head"].unitsPerEm,isTTF=True)
    fb.setupGlyphOrder(order);fb.setupCharacterMap(cmap);fb.setupGlyf(glyphs)
    fb.setupHorizontalMetrics({g:selected["hmtx"][g] for g in order})
    fb.setupHorizontalHeader(ascent=selected["hhea"].ascent,descent=selected["hhea"].descent)
    fb.setupNameTable({"familyName":"Noto Serif CJK SC Experiment Subset","styleName":"Regular","uniqueFontIdentifier":"NotoSerifCJKSCExperiment","fullName":"Noto Serif CJK SC Experiment Subset","psName":"NotoSerifCJKSCExperiment"})
    fb.setupOS2(sTypoAscender=selected["OS/2"].sTypoAscender,sTypoDescender=selected["OS/2"].sTypoDescender,usWinAscent=selected["OS/2"].usWinAscent,usWinDescent=selected["OS/2"].usWinDescent)
    fb.setupPost()
    face=dest/"NotoSerifCJKSCExperiment.ttf";fb.save(face);return face
face=chinese_font(Path(font_temp.name));font_manager.fontManager.addfont(str(face))
chinese=font_manager.FontProperties(fname=str(face)).get_name()
plt.rcParams.update({"font.family":[latin,chinese],"font.size":10,"axes.labelsize":10.2,"xtick.labelsize":9.5,"ytick.labelsize":9.5,
 "legend.fontsize":9.2,"axes.linewidth":0.75,"axes.unicode_minus":False,"lines.linewidth":1.15,"lines.markersize":4.4,
 "xtick.direction":"in","ytick.direction":"in","xtick.major.size":3,"ytick.major.size":3,"pdf.fonttype":42,
 "hatch.linewidth":0.4,"savefig.facecolor":"white"})
def save(fig,name):
    fig.savefig(args.out/(name+".pdf"),bbox_inches="tight",pad_inches=.035)
    plt.close(fig)
def axstyle(ax, ylabel="系统总能耗（J）",xlabel=None, grid=True):
    ax.set_ylabel(ylabel)
    if xlabel:ax.set_xlabel(xlabel)
    if grid:ax.grid(axis="y",color="#D5D5D5",linewidth=.45,linestyle=":",zorder=0)
    ax.set_axisbelow(True)
    ax.tick_params(top=False,right=False)
def sub(ax,s):ax.set_title(s,fontsize=10.5,pad=5)
def legends(fig,handles=None,ncol=5,loc=(.5,.995)):
    if handles is None: handles=[Line2D([0],[0],color=colors[i],marker=marks[i],linestyle=styles[i],label=names[i],markerfacecolor="white" if i else colors[i],markeredgewidth=.8) for i in range(5)]
    fig.legend(handles=handles,loc="upper center",bbox_to_anchor=loc,frameon=False,ncol=ncol,handlelength=2.3,columnspacing=1.2)
def line_group(ax,tags,x):
    for i,col in enumerate(cols):
        y=E.loc[tags,col].to_numpy(float)
        if np.isfinite(y).any():
            ax.plot(x,y,color=colors[i],marker=marks[i],linestyle=styles[i],markerfacecolor="white" if i else colors[i],markeredgewidth=.85,zorder=5-i,label=names[i])
    ax.set_xticks(x)
    ax.set_ylim(bottom=0)
    ax.yaxis.set_major_locator(MaxNLocator(5))
# 1: entire 18-case primary load grid (missing are explicitly marked).
fig,axes=plt.subplots(2,1,figsize=(6.25,4.45),sharex=True,sharey=True)
x=np.arange(9); w=.158
for ax,z,cap in zip(axes,"IW",["(a) 空闲热平衡初始状态","(b) 历史负载初始状态"]):
    tags=[f"P{i}{j}{z}" for i in "LMH" for j in "LMH"]
    for i,col in enumerate(cols):
        y=E.loc[tags,col].to_numpy(float); pos=x+(i-2)*w;valid=np.isfinite(y)
        ax.bar(pos[valid],y[valid],w*.94,color=colors[i],alpha=.83,edgecolor="#303030",linewidth=.45,hatch=hatches[i],zorder=3)
        ax.scatter(pos[~valid],np.full((~valid).sum(),3.5),marker="x",s=14,color=colors[i],linewidths=.85,zorder=4)
    sub(ax,cap);axstyle(ax);ax.set_ylim(0,235);ax.set_xticks(x,["低-低","低-中","低-高","中-低","中-中","中-高","高-低","高-中","高-高"]);ax.tick_params(labelbottom=True)
    ax.grid(axis="y",linestyle=":",linewidth=.45,color="#CFCFCF")
axes[-1].set_xlabel("前后场景负载组合")
bar_handles=[Patch(facecolor=colors[i],edgecolor="#303030",linewidth=.5,alpha=.83,hatch=hatches[i],label=names[i]) for i in range(5)]
legends(fig,bar_handles,loc=(.5,.995))
fig.subplots_adjust(top=.875,bottom=.125,left=.105,right=.99,hspace=.40)
save(fig,"ch03_exp_load")
# 2: three matched deadline scans, same method order. Missing points left blank.
fig=plt.figure(figsize=(6.25,3.95));gs=fig.add_gridspec(2,2)
ax1=fig.add_subplot(gs[0,0]);ax2=fig.add_subplot(gs[0,1],sharey=ax1);ax3=fig.add_subplot(gs[1,:])
for ax,p,ds,cap in [(ax1,"D1_",[25,30,35,40],"(a) 两类任务流 I"),(ax2,"D2_",[25,30,35,40],"(b) 两类任务流 II"),(ax3,"same_flow_",[19,20,21,22,23,24],"(c) 四类任务流")]:
    line_group(ax,[p+str(x) for x in ds],ds);sub(ax,cap);axstyle(ax,xlabel="相对截止时间（ms）")
ax1.set_ylim(0,205);ax2.set_ylabel("");ax3.set_ylim(0,105)
legends(fig,loc=(.5,.995));fig.subplots_adjust(top=.865,bottom=.14,left=.115,right=.985,wspace=.27,hspace=.69)
save(fig,"ch03_exp_deadline")
# 3: environment temperature controlled experiment and thermal-limit experiment.
fig,axs=plt.subplots(1,2,figsize=(6.25,2.6))
ax=axs[0]
temps=[25,35,40]
for i,pr,label in [(0,"None","空闲热平衡"),(1,"2600","历史负载")]:
    vals=[]
    for t in temps:
        tag="PHHI_"+pr+"_"+str(t)+"_80_Proposed_1"
        vals.append(float(R.loc[tag,"J"]))
    ax.plot(temps,vals,color=colors[i],linestyle=styles[i],marker=marks[i],markerfacecolor="white" if i else colors[i],label=label)
ax.set_xticks(temps);ax.set_ylim(120,143);sub(ax,"(a) 环境温度与能耗");axstyle(ax,xlabel="环境温度（℃）");ax.legend(loc="upper left",frameon=False,fontsize=8.8)
ax=axs[1]; lims=[49.55,49.6,49.65,50];tags=["PHHI@49.55","PHHI@49.6","PHHI@49.65","PHHI@50"]
positions=np.arange(len(lims))
ax.plot(positions,lims,color="#444444",linestyle="--",label="温度上限")
ax.plot(positions,R.loc[tags,"peak_C"],color=colors[1],marker="s",markerfacecolor="white",label="采样峰温")
ax.plot(positions,R.loc[tags,"upper_C"],color=colors[0],marker="o",label="连续温度上界")
ax.scatter([0],[49.51],marker="x",color="black",s=18,zorder=4);ax.set_xticks(positions,["49.55","49.60","49.65","50.00"],rotation=0);ax.set_ylim(49.49,50.06);ax.set_xlim(-.28,3.28)
ax.set_yticks([49.5,49.6,49.7,49.8,49.9,50.0]);sub(ax,"(b) 温限与峰温");axstyle(ax,ylabel="温度（℃）",xlabel="温度上限（℃）");ax.legend(loc="upper left",frameon=False,fontsize=8)
fig.subplots_adjust(wspace=.43,left=.11,right=.98,top=.89,bottom=.21);save(fig,"ch03_exp_heat")
# 4: replay only the power-event trajectory of the archived schedule. Model equations from
# CORE engine profile_x1.py, platform_four.py, joint_plant.py and Exact pilot/review.py.
def thermal_trace():
    record=json.loads(gzip.decompress(read("cold1--four_mix_8.json.gz")))
    d=record["delivery"]; c=d["case"]; s=record["summary"]
    assert s["status"]=="safe" and s["tag"]=="four_mix_8" and c["profile"]=="central"
    assert d["winner"]==str(R.loc["four_mix_8","winner"])
    plan=np.asarray(d["plan"],dtype=np.int64)
    assert hashlib.sha256(plan.astype("<i8").tobytes()).hexdigest()==d["winner"]
    with tempfile.TemporaryDirectory() as tmp:
        path=Path(tmp)/"profile_x1.py";path.write_bytes(read("profile_x1.py"));px=runpy.run_path(str(path))
    v=next(x for x in json.loads(read("variants.json")) if x["name"]==c["plant"])
    assert v["name"]=="P0-S-E0"
    cfg=json.loads(read("four.json"))
    dur,act,bs=px["dur"].copy(),px["act"].copy(),px["bs"].copy();idle,ib=px["idle"],px["ib"]
    for i,k in enumerate(("VGG19_DLA_activity_factor","InceptionResNetV2_DLA_activity_factor")):
        fac=v[k];act[i,8:]*=fac;bs[i,8:]=ib[8:]+(bs[i,8:]-ib[8:])*fac
    anchors=np.asarray(cfg["xavier_latency_ms"]);eff=cfg["batch1_images_per_J_approx"]
    D,A,B=list(dur),list(act),list(bs)
    for i in (2,3):
        dd=[];aa=[];bb=[]
        for u,sl in enumerate((slice(0,8),slice(8,12))):
            shapes=dur[:2,sl]/dur[:2,sl][:,-1,None]
            ticks=np.ceil(10*anchors[i,u]*np.sqrt(shapes.prod(axis=0))-1e-10).astype(int)
            factor=eff["VGG19"]/eff[cfg["task_names"][i]]*anchors[0,u]/anchors[i,u]
            if u:factor*=cfg["dla_activity_multiplier"][c["profile"]]
            dd.extend(ticks);aa.extend(act[0,sl]*factor);bb.extend(ib[sl]+(bs[0,sl]-ib[sl])*factor)
        D.append(dd);A.append(aa);B.append(bb)
    dur,act,bs=map(np.asarray,(D,A,B))
    cap,_=px["thermal"]("sym");K=np.zeros((8,8));local=np.array([.375,.24375*v["gpu_factor"],.24375*v["dla_factor"],.20625,.2625]);rsp=.275-(local[1]+local[2]-2*.24375)/25
    for a,b,r in [(i,5,r) for i,r in enumerate(local)]+[(5,6,rsp),(6,7,.4006722054380664*v["external_R_factor"])]:
        K[a,a]+=1/r;K[b,b]+=1/r;K[a,b]-=1/r;K[b,a]-=1/r
    K[7,7]+=1/(2.27047583081571*v["external_R_factor"])
    beta=v["beta_factor"];ambient=K@np.full(8,c.get("ambient_C",35)-35.)
    # Independently build the release calendar and membership-based power event ledger.
    rates=np.asarray(c["counts"],dtype=np.int64);scenes,kinds=rates.shape;sec=c["scene_s"];events=[]
    for (i,k),r in np.ndenumerate(rates):
        if r:events.append(np.column_stack((i*sec*10000+((np.arange(r*sec)*kinds+k)*10000+r*kinds-1)//(r*kinds),np.full(r*sec,k))))
    rel,k=np.concatenate(events).T;order=np.lexsort((k,rel));rel,k=rel[order],k[order]
    offset=np.arange(len(rel))*3;start=np.maximum.accumulate(rel-offset)+offset
    j=np.column_stack((rel,k,rel+c["deadline_ms"]*10,start,start+3)).astype(np.int64)
    assert hashlib.sha256(j.astype("<i8").tobytes()).hexdigest()==d["jobs_hash"]
    H=d["H_ticks"]; cl=np.asarray(d["entry"]); f,a,e=plan.T
    assert np.all(e-a==dur[j[:,1],f]) and np.all(a>=j[:,4]) and np.all(e+2<=np.minimum(H,j[:,2])) and np.all(np.diff(np.sort(e))>=2)
    boundaries=[np.array([0,H]),j[:,3],j[:,4],e,e+2,a];by=[]
    for u in range(2):
        ids=np.flatnonzero((f>=8)==u);ids=ids[np.argsort(a[ids])];by.append(ids)
        changed=f[ids]!=np.r_[cl[u],f[ids[:-1]]]
        assert np.all(a[ids]-changed*5>=np.r_[0,e[ids[:-1]]])
        boundaries.append(a[ids[changed]]-5)
    ts=np.unique(np.concatenate(boundaries));assert ts[0]==0 and ts[-1]==H
    t=ts[:-1]
    def busy(starts,length):
        starts=np.sort(starts);return np.searchsorted(starts,t,side="right")-np.searchsorted(starts,t-length,side="right")
    code=busy(j[:,3],3)+2*busy(e,2);sw=0
    for u,ids in enumerate(by):
        pos=a[ids];cnt=np.searchsorted(pos,t,side="right");mode=np.r_[cl[u],f[ids]][cnt]
        active=t<np.r_[0,e[ids]][cnt];changed=f[ids]!=np.r_[cl[u],f[ids[:-1]]]
        ss=pos[changed]-5;sw+=len(ss)
        state=busy(ss,5)+active*np.r_[0,2+j[ids,1]][cnt];spec=mode+12*state
        code+=spec*(4 if u==0 else 512)
    assert sw==d["certificate"]["switches"]
    @lru_cache(None)
    def M(code,ticks):
        p=np.array([.6+1.3*(code&1)+.85*((code>>1)&1),0,0,.3,.85,0,0,0]);b=np.array([.004,0,0,0,0,0,0,0])
        for u,pos in [(1,2),(2,9)]:
            state,f=divmod((code>>pos)&127,12);p[u],b[u]=idle[f],ib[f]
            if state==1:p[u]+=.75
            if state>=2:p[u]+=act[state-2,f];b[u]=bs[state-2,f]
        A=np.zeros((10,10));A[:8,:8]=(np.diag(beta*b)-K)/cap[:,None];A[:8,8]=(p+ambient)/cap;A[9,:8]=beta*b;A[9,8]=p.sum()+.3
        return expm(A*(ticks/10000.))
    obs=[0,1,2,3,4,6];z=np.empty((len(ts),10));z[0]=np.r_[d["initial_rise_K"],1.,0.]
    for i,(n,cod) in enumerate(zip(np.diff(ts),code)):z[i+1]=M(int(cod),int(n))@z[i]
    peak=z[:,obs].max()+35;energy=z[-1,9]
    assert abs(energy-d["certificate"]["J"])<1e-6,(energy,d["certificate"]["J"])
    assert abs(peak-d["certificate"]["peak"])<1e-6,(peak,d["certificate"]["peak"])
    print(f"four_mix_8: events={len(ts)-1}, J={energy:.9f}, peak={peak:.9f}, validated against receipt")
    # All event endpoints, no smoothing. Thin vector paths (not a thermal certificate).
    return ts/10000,z[:,obs]+35,c["limit_C"],sec,scenes
ts,T,limit,sec,scenes=thermal_trace()
fig,ax=plt.subplots(figsize=(6.25,2.65))
for i,(name,co,sty) in enumerate(zip(["CPU","GPU","NPU","PVA","DRAM","$S_2$"],["#444444","#A13D39","#426D99","#5B8758","#B28A3C","#77718D"],["--","-","-","-.",":",(0,(6,2,1,2))])):
    ax.plot(ts,T[:,i],color=co,linestyle=sty,linewidth=.86,label=name)
for i in range(1,scenes): ax.axvline(i*sec,color="#999999",linewidth=.55,linestyle=":",zorder=0)
ax.axhline(limit,color="#151515",linestyle=(0,(6,3)),linewidth=.95,label="温度上限")
ax.set_xticks(range(0,scenes*sec+1,sec));ax.set_xlim(0,ts[-1]);ax.set_ylim(np.floor(T.min()/5)*5-1,limit+2)
axstyle(ax,ylabel="温度（℃）",xlabel="时间（s）",grid=False)
ax.legend(loc="lower center",bbox_to_anchor=(.5,1.0),ncol=4,frameon=False,columnspacing=1.15,handlelength=2)
fig.subplots_adjust(left=.105,right=.99,bottom=.19,top=.77)
save(fig,"ch03_exp_temperature_trace")
# 5: exact enumeration count and energy decrease due to refinement.
fig,axs=plt.subplots(1,2,figsize=(6.25,2.8))
ax=axs[0];templates=csv("templates.csv");base=templates[templates.arm=="Base"]
assert len(base)==76 and base.pairs.sum()==2092 and base.visits.sum()==737684325
# Once-enumerated total from the archived local study report.
q=np.array([base.visits.sum(),169675694])/1e6
bars=ax.bar([0,1],q,width=.56,color=["#B0B0B0","#426D99"],edgecolor="#303030",linewidth=.6,hatch=["//",""])
ax.bar_label(bars,fmt="%.2f",padding=3,fontsize=9);ax.set_ylim(0,855);ax.set_xticks([0,1],["分档重复枚举","一次枚举"]);axstyle(ax,ylabel="有效配额处理数（百万）");sub(ax,"(a) 分类配额枚举")
ax=axs[1];tags=["PLLI","heavy_8","four_mix_8"];vals=[float(C9[C9.tag==t].saving_pct.iloc[0]) for t in tags]
bars=ax.bar(range(3),vals,width=.55,color=["#7597AD","#7A9D72","#B67B54"],edgecolor="#404040",linewidth=.6,hatch=["//","..","\\\\"])
ax.bar_label(bars,fmt="%.3f",padding=3,fontsize=9);ax.set_ylim(0,6.25);ax.set_xticks(range(3),["两场景\n轻载","八场景\n重载","八场景\n交替"]);axstyle(ax,ylabel="第二阶段节能率（%）");sub(ax,"(b) 频率与时序优化")
fig.subplots_adjust(left=.12,right=.985,bottom=.22,top=.88,wspace=.42);save(fig,"ch03_exp_mechanisms")
# 6: all 15 scene-count cases. Five panels with a single shared legend.
fig,axs=plt.subplots(3,2,figsize=(6.25,4.80),sharex=True,sharey=True)
for ax,p,cap in zip(axs.flat,["alternate","hot","heavy","ratio","four_mix"],["(a) 交替负载（空闲入口）","(b) 交替负载（历史入口）","(c) 持续高负载","(d) 两类任务比例变化","(e) 四类任务比例变化"]):
    line_group(ax,[f"{p}_{n}" for n in [3,4,8]],[3,4,8]);sub(ax,cap);axstyle(ax,xlabel="场景数量");ax.tick_params(labelbottom=True,labelleft=True);ax.set_ylim(0,800)
    ax.set_yticks([0,200,400,600,800])
axs.flat[-1].axis("off")
# Put legend in unused panel, preserving data panel sizes and avoiding overlap.
handles=[Line2D([0],[0],color=colors[i],marker=marks[i],linestyle=styles[i],label=names[i],markerfacecolor="white" if i else colors[i],markeredgewidth=.8) for i in range(5)]
axs.flat[-1].legend(handles=handles,loc="center",frameon=True,edgecolor="#666666",ncol=1,handlelength=3.1,labelspacing=.65)
fig.subplots_adjust(top=.95,bottom=.09,left=.105,right=.985,wspace=.40,hspace=.78)
save(fig,"ch03_exp_scale")
# 7: count summary is deliberately kept in a table; runtime includes all three cold repeats.
fig,ax=plt.subplots(figsize=(6.25,2.65))
tags=["PLLI","heavy_8","four_mix_8"];x=np.arange(3)
mid=cold.loc[tags,"median_s"].to_numpy();lo=cold.loc[tags,"min_s"].to_numpy();hi=cold.loc[tags,"max_s"].to_numpy()
ax.bar(x,mid,width=.49,color="#7696B0",edgecolor="#303030",linewidth=.65,zorder=2)
ax.errorbar(x,mid,yerr=np.vstack((mid-lo,hi-mid)),fmt="none",ecolor="#252525",elinewidth=1,capsize=4,zorder=4)
for i,val in enumerate(mid):ax.text(i,hi[i]+.24,f"{val:.3f}",ha="center",va="bottom",fontsize=9.5)
ax.set_ylim(0,13.5);ax.set_xticks(x,["两场景轻载\n800 个请求","八场景重载\n6400 个请求","八场景交替\n5600 个请求"])
axstyle(ax,ylabel="求解时间（s）")
fig.subplots_adjust(left=.105,right=.99,bottom=.23,top=.95);save(fig,"ch03_exp_runtime")
