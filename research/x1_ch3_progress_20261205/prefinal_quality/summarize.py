"""Rebuild scientific tables and graphics from per-flow solver output."""
from study_io import *
import csv
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import MaxNLocator

def table(name,rows):
    with (HERE/(name+".csv")).open("w",encoding="utf8",newline="") as stream:
        wr=csv.DictWriter(stream,fieldnames=list(rows[0]))
        wr.writeheader()
        wr.writerows(rows)
def read(name):return json.loads((OUT/name).read_text())
def gap(u,l):return 100*(u/l-1)
def main():
    bounds=[];maps=[];pairs=[];port=[]
    for cid in CFG["focus"]:
        d=read(cid+"_bounds.json")
        b=max([d["old_lower_J"]]+[z[k]["energy_lower_J"] for z in d["grids"] for k in ["energy_safe","energy_no_temp_cap"] if z[k]["status"]==0])
        u=d["incumbent"];m=read(cid+"_mapping.json")
        assert m["best_J"]>=b-1e-6
        bounds.append(dict(flow=cid,old_lower_J=d["old_lower_J"],tight_lower_J=b,old_upper_J=u,
                           best_upper_J=m["best_J"],old_gap_pct=gap(u,d["old_lower_J"]),
                           tight_gap_pct=gap(u,b),final_gap_pct=gap(m["best_J"],b),
                           possible_saving_cap_pct=gain(m["best_J"],b)))
    for cid in CFG["focus"] + [c["id"] for c in CFG["holdouts"]]:
        p=OUT/(cid+"_mapping.json")
        if not p.exists():continue
        m=json.loads(p.read_text());row=dict(flow=m["case"]["id"],incumbent_J=m["incumbent"]["J"],
             same_map_J=m["same_mapping_J"],best_J=m["best_J"],winner=m["winner"],
             total_saving_pct=m["total_pct"],mapping_saving_pct=m["increment_pct"])
        for k in CFG["mapping"]["templates"]:
            row[k+"_best_J"]=m["best_by_family"].get(k,{}).get("J")
            row[k+"_increment_pct"]=m["family_gain_pct"].get(k)
            row[k+"_generated"]=m["counts"][k]["generated"]
            row[k+"_legal_maps"]=m["counts"][k]["distinct_legal_maps"]
            row[k+"_sweeps"]=sum(r["family"]==k for r in m["records"])
        maps.append(row)
    for cid in CFG["controlled_flows"]:
        r=read(cid+"_thermal.json")
        port.append(dict(flow=cid,matched_seeds=len(r["pairs"]),reference_J=r["portfolio"]["ref"][0],
                         thermal_J=r["portfolio"]["thermal"][0],saving_pct=r["portfolio_saving_pct"]))
        for z in r["pairs"]:
            pairs.append(dict(flow=cid,seed=z["seed"]["id"],mapping=z["mapping"],seed_J=z["seed"]["J"],
                              ref_J=z["ref"]["J"],thermal_J=z["thermal"]["J"],ref_accepted_J=z["ref"]["accepted_J"],
                              thermal_accepted_J=z["thermal"]["accepted_J"],saving_pct=z["saving_pct"],
                              ref_safe=z["ref"]["safe"],thermal_safe=z["thermal"]["safe"],
                              ref_witness=z["ref"]["id"],thermal_witness=z["thermal"]["id"]))
    table("bounds",bounds);table("mapping",maps);table("same_seed",pairs);table("thermal_flows",port)
    plt.rcParams.update({"font.family":"serif","font.serif":["Times New Roman","DejaVu Serif"],
                         "font.size":10,"svg.fonttype":"none","svg.hashsalt":"x1-prefinal-quality"})
    fig,ax=plt.subplots(3,1,figsize=(6.7,7.2),layout="constrained")
    xs=np.arange(len(bounds))
    for i,(key,label,fc,hatch) in enumerate([("old_gap_pct","Original bound","#a2acb1","//"),
                                      ("tight_gap_pct","Tighter bound","#40647c","")]):
        ax[0].bar(xs+(i-.5)*.31,[r[key] for r in bounds],width=.31,label=label,color=fc,edgecolor=".2",lw=.6,hatch=hatch)
    ax[0].set_xticks(xs,[r["flow"] for r in bounds]);ax[0].set_ylabel("Incumbent gap (%)")
    xs=np.arange(len(maps))
    for i,(key,label,marker) in enumerate([("quota_increment_pct","Class quota","o"),("swap_increment_pct","Coordinated swap","x")]):
        ax[1].plot(xs+(i-.5)*.12,[r[key] if r[key] is not None else np.nan for r in maps],marker=marker,
                   ls="none",ms=6,color=["#214864","#965133"][i],label=label,markerfacecolor="white")
    ax[1].set_xticks(xs,[r["flow"] for r in maps]);ax[1].set_ylabel("Mapping saving (%)")
    ax[1].axhline(0,lw=.7,color=".5")
    ax[2].bar([r["flow"] for r in port],[r["saving_pct"] for r in port],color="#447185",width=.63)
    ax[2].set_ylabel("Thermal saving (%)");ax[2].set_xlabel("Task flow")
    for a in ax:
        a.spines[["top","right"]].set_visible(False)
        a.grid(axis="y",alpha=.22);a.set_axisbelow(True);a.yaxis.set_major_locator(MaxNLocator(5))
    for a in ax[:2]:a.legend(frameon=False,ncol=2,loc="upper left",bbox_to_anchor=(0,1.25))
    fig.savefig(HERE/"quality.svg",metadata={"Date":None})
    fig.savefig(HERE/"quality.png",dpi=300)
    plt.close(fig)
if __name__=="__main__":main()
