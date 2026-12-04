"""Independently certify changed safety pairs and compare effective response scales."""

from itertools import product

import numpy as np
from scipy.optimize import brentq

from common import CASES, CROSS, HERE, OUT, REG, Replay, csv_rows, decode, model_data, phase_book, read, save
from thermal_feedback import Feedback


def verify_flips():
    rows=csv_rows(OUT/"safety_changes.csv")
    histories=read(OUT/"feedback_histories.json")
    registration=read(CROSS/"results/histories.json")
    audit=[]
    for r in rows:
        pair,mode,rpa,name=(r[k] for k in ("pair","mode","rpa","thermal"))
        phases=phase_book(pair,mode)[r["flow"]]
        p=model_data(pair,"uniform",mode,rpa)[2][name]
        answers=[]
        for k in (0.,float(r["feedback"])):
            law=Feedback(p,k)
            if r["entry"]=="idle":
                h=None
            else:
                old=next(i for i in histories if
                    (i["pair"],i["mode"],i["rpa"],i["thermal"],i["entry"],i["feedback"])
                    ==(pair,mode,rpa,name,r["entry"],k))
                assert old["history_safe"]
                original=next(i for i in registration if
                    (i["pair"],i["power_family"],i["mode"],i["rpa"],i["heat_model"],i["entry"])
                    ==(pair,"uniform",mode,rpa,name,r["entry"]))
                h=dict(action=decode(original["action"])[0],rates=tuple(original["rates"]),
                       pending=[tuple(t) for t in original["pending"]],temperature=old["initial_temperature_c"])
            replay=Replay(p,phases,h)
            q=replay.slice(replay.make(decode(r["recipe"])),0,replay.horizon+replay.tail)
            y=law.idle if h is None else law.modes(np.asarray(h["temperature"]))
            result=law.independent(q,y,mesh=.002)
            if result["status"]=="unresolved":
                result=law.independent(q,y,mesh=.0005)
            answers.append(result)
        assert answers[0]["status"]==r["base_status"] and answers[1]["status"]==r["feedback_status"],r
        audit.append(r | dict(independent_zero_status=answers[0]["status"],
            independent_feedback_status=answers[1]["status"],
            independent_zero_hot_upper_c=answers[0]["peak_hot_hi_c"],
            independent_feedback_hot_upper_c=answers[1]["peak_hot_hi_c"],
            independent_zero_energy_error_j=abs(answers[0]["energy_j"]-float(r["base_j"])),
            independent_feedback_energy_error_j=abs(answers[1]["energy_j"]-float(r["feedback_j"]))))
    assert max(float(r["independent_zero_energy_error_j"]) for r in audit)<1e-6
    assert max(float(r["independent_feedback_energy_error_j"]) for r in audit)<1e-6
    save(OUT/"safety_changes_independent.csv",audit)


def evaluate(times,tau,gain):
    return -np.expm1(-np.asarray(times)[...,None]/tau)@gain


def time_scales():
    rows=csv_rows(OUT/"mode_contributions.csv")
    regimes={("total_balanced","ttp_delta_k"),("dla_to_gpu","gpu_minus_dla_delta_k")}
    metrics=[]
    curves={}
    for (mode,rpa),name,k,(kind,col) in product(CASES,REG["thermal"],REG["alphas_w_per_k"],sorted(regimes)):
        matched=[r for r in rows if (r["mode"],r["rpa"],r["thermal"],float(r["feedback"]),r["stimulus"])==
                                    (mode,rpa,name,k,kind)]
        tau=np.array([float(r["tau_s"]) for r in matched])
        gain=np.array([float(r[col]) for r in matched])
        dc=gain.sum()
        assert len(tau)==6 and dc>0
        for target in (.5,.9):
            t=brentq(lambda x:float(evaluate(x,tau,gain)-target*dc),0.,1000.)
            metrics.append(dict(mode=mode,rpa=rpa,thermal=name,feedback=k,stimulus=kind,output=col,
                steady_k_per_w=float(dc),dominant_slowest_tau_s=float(max(tau)),
                slowest_signed_share=float(gain[-1]/dc),target_fraction=target,effective_s=t))
        if mode=="maxn" and rpa=="1" and k==0:
            curves[kind,name]=(tau,gain)
    save(OUT/"effective_time_scales.csv",metrics)
    return curves


def plot(curves):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.ticker import FuncFormatter
    from matplotlib.font_manager import FontProperties,findfont
    try:
        findfont("SimSun",fallback_to_default=False)
        font=FontProperties(family="SimSun")
    except ValueError:
        font=FontProperties(family="Noto Serif CJK SC")
    plt.rcParams.update({"font.family":font.get_name(),"font.size":10,"axes.unicode_minus":False,
        "axes.spines.right":False,"axes.spines.top":False,"svg.fonttype":"none","svg.hashsalt":"jetson-feedback"})
    fig,ax=plt.subplots(1,2,figsize=(8.2,3.7),sharex=True)
    t=np.geomspace(.001,300,400)
    items=(("dla_to_gpu","(a) DLA 向 GPU 等功率转移","GPU–DLA 温差增量（K）"),
           ("total_balanced","(b) 均衡总功率阶跃","导热板温升（K）"))
    for target,(kind,title,yl) in zip(ax,items):
        for name,color,line,label in (("frozen","#4b4b4b","-","冻结热网"),
                                    ("capacity_redistributed","#29698c","--","小热容热网")):
            tau,gain=curves[kind,name]
            target.plot(t,evaluate(t,tau,gain),c=color,ls=line,lw=1.5,label=label)
        target.set_xscale("log")
        target.set_xticks([.001,.01,.1,1,10,100])
        target.xaxis.set_major_formatter(FuncFormatter(lambda value,_:f"{value:g}"))
        target.grid(True,which="major",alpha=.24)
        target.set_xlim(.001,300)
        target.set_title(title,loc="left",fontproperties=font)
        target.set_xlabel("时间（s，对数刻度）",fontproperties=font)
        target.set_ylabel(yl,fontproperties=font)
    handles, labels=ax[0].get_legend_handles_labels()
    fig.legend(handles,labels,loc="lower center",bbox_to_anchor=(.5,.003),ncol=2,frameon=False,prop=font)
    fig.subplots_adjust(left=.12,right=.98,bottom=.23,top=.89,wspace=.32)
    folder=HERE/"figures"
    folder.mkdir(exist_ok=True)
    path=folder/"effective_time_scales.svg"
    fig.savefig(path,metadata={"Date":None})
    raw=path.read_text(encoding="utf8")
    path.write_text("\n".join(l.rstrip() for l in raw.splitlines())+"\n",encoding="utf8",newline="\n")
    fig.savefig(path.with_suffix(".png"),dpi=300)
    plt.close(fig)


if __name__=="__main__":
    verify_flips()
    plot(time_scales())
