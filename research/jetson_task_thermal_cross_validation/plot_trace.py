"""Reproduce matched heat-source controls and a registered near-capacity trace."""

import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.font_manager import FontProperties, findfont

from cross_validation import (HERE, OUT, CASES, Action, MODELS, ThermalReplay,
    csv_rows, decode, model_data, phase_book, read, replay_result, save, steady, trace_sample)


def matched():
    rows=[]
    quota=Action(816.,1228.8,30,3)
    for mode,rpa in CASES:
        for pair in ("frozen","unet_match"):
            for rate in ((40,40),(40,60)):
                axes=pair,"uniform",mode,rpa
                grid,_,_=steady(*axes,rate)
                target=np.array([quota.gpu,quota.dla,quota.a,quota.b])
                i=np.flatnonzero((grid.quota==target).all(1))
                assert len(i)==1
                i=int(i[0])
                p=model_data(*axes)[2]["frozen"]
                powers=grid.heat[i]
                idle=p.el.base_w(*quota.freq,0.)
                z=np.linalg.solve(p.net.g,powers)+p.net.ambient
                row=dict(pair=pair,mode=mode,rpa=rpa,a=rate[0],b=rate[1],action=quota.text,
                         nonthermal=bool(grid.allowed[i]),gpu_w=powers[1],dla_w=powers[2],
                         gpu_activity_w=powers[1]-idle[1],dla_activity_w=powers[2]-idle[2],
                         gpu_minus_dla_activity_w=(powers[1]-idle[1])-(powers[2]-idle[2]),
                         gpu_rise_over_ttp_k=z[1]-z[4],dla_rise_over_ttp_k=z[2]-z[4])
                if grid.allowed[i]:
                    problem=ThermalReplay(p,((*rate,16),),None,0.)
                    s=problem.make((quota,)*16)
                    row.update({k:v for k,v in replay_result(problem,s).items() if k in
                                ("status","hot_hi","ttp_hi","power_w","energy_j","minimum_inclusive_slack_s")})
                rows.append(row)
    save(OUT/"matched_heat_sources.csv",rows)


def view():
    axes="unet_match","uniform","maxn","1"
    label,entry="norm85","scaled65"
    payload=OUT if (OUT/"events.csv.gz").is_file() else OUT/"cases"/"_".join(axes)
    probe=[r for r in csv_rows(payload/"events.csv.gz") if (r["pair"],r["power_family"],r["mode"],r["rpa"])==axes
           and r["flow"]==label and r["entry"]==entry]
    histories={r["heat_model"]:r for r in read(payload/"histories.json") if
               (r["pair"],r["power_family"],r["mode"],r["rpa"])==axes and r["entry"]==entry and r["legal"]}
    _,_,variants=model_data(*axes)
    case=phase_book(axes[0],axes[2])[label]
    series=[]
    audit=[]
    for name in MODELS:
        old=histories[name]
        h=old | dict(action=decode(old["action"])[0],pending=[tuple(x) for x in old["pending"]])
        p=ThermalReplay(variants[name],case,h,0. if name=="frozen" else .002)
        for policy in ("energy","capacity_balance"):
            row=next(r for r in probe if r["heat_model"]==name and any(x.endswith("/"+policy) for x in r["roles"].split("|")))
            s=p.make(decode(row["recipe"]))
            series.extend(trace_sample(p,s,dict(model=name,policy=policy),"same_recipe"))
            audit.append({k:row[k] for k in ("heat_model","recipe","roles","status","hot_hi","ttp_hi","energy_j")})
    save(OUT/"near_capacity_trace.csv",series)
    save(OUT/"near_capacity_certificate.csv",audit)

    try:
        findfont("SimSun",fallback_to_default=False)
        font=FontProperties(family="SimSun")
    except ValueError:
        font=FontProperties(family="Noto Serif CJK SC")
    colors=("#484848","#26668c","#127569")
    styles=("-","--","-.")
    names=("冻结热网","热容重分布","几何中间模型")
    plt.rcParams.update({"font.family":font.get_name(),"font.size":10,"axes.unicode_minus":False,
                         "axes.spines.right":False,"axes.spines.top":False,
                         "svg.fonttype":"none","svg.hashsalt":"jetson-cross-thermal"})
    fig,plot=plt.subplots(2,2,figsize=(8,5.5),sharex=True,sharey="row")
    for col,policy in enumerate(("energy","capacity_balance")):
        for name,color,line,text in zip(MODELS,colors,styles,names):
            rows=[r for r in series if r["model"]==name and r["policy"]==policy]
            t=[r["time_s"] for r in rows]
            hot=[max(r[n+"_c"] for n in ("CPU","GPU","DLA")) for r in rows]
            y=[r["TTP_c"] for r in rows]
            plot[0,col].plot(t,hot,c=color,ls=line,lw=1.25,label=text)
            plot[1,col].plot(t,y,c=color,ls=line,lw=1.25,label=text)
        plot[0,col].set_title("(a) 最低能耗配额" if col==0 else "(b) 容量均衡配额",loc="left",fontproperties=font)
        for row, limit in ((0,97),(1,80)):
            plot[row,col].axhline(limit,c="#8E4846",ls=":",lw=1.)
            plot[row,col].grid(True,alpha=.22)
            plot[row,col].set_xlim(0,16.3)
        plot[1,col].set_xlabel("时间（s）",fontproperties=font)
    plot[0,0].set_ylabel("热点温度（°C）",fontproperties=font)
    plot[1,0].set_ylabel("导热板温度（°C）",fontproperties=font)
    handles, labels=plot[0,0].get_legend_handles_labels()
    fig.legend(handles,labels,loc="lower center",ncol=3,frameon=False,prop=font,bbox_to_anchor=(.5,.015))
    fig.subplots_adjust(left=.11,bottom=.15,right=.97,top=.93,wspace=.13,hspace=.13)
    figures=HERE/"figures"
    figures.mkdir(exist_ok=True)
    svg=figures/"new_profile_same_recipe.svg"
    fig.savefig(svg,metadata={"Date":None})
    text=svg.read_text(encoding="utf8")
    svg.write_text("\n".join(line.rstrip() for line in text.splitlines())+"\n",encoding="utf8",newline="\n")
    fig.savefig(svg.with_suffix(".png"),dpi=300)
    plt.close(fig)


if __name__=="__main__":
    matched()
    view()
