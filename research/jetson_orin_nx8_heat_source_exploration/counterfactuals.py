"""Replay the selected combined case across its component settings and legacy pool."""
import json
from collections import defaultdict

from continuous import Study,unpack
from io_heat import OUT,R,save
from thermal_replay import event_power,intervals,make_schedule,status

def main():
    selection=json.loads((OUT/"algorithm_selection.json").read_text(encoding="utf8"))
    c=next((r for r in selection["cases"] if r["selected_family"]=="combined"),None)
    if not c:
        return
    study=Study()
    pair,f,h,p=c["pair"],c["flow"],c["s"],c["permission"]
    ambient,lim=int(c["ambient_C"]),int(c["limit_C"])
    controls=("symmetric","dla_local","dla5_t0.55","dla5_t0.55_all","dla8_t0.55",
            "dla8_t0.55_bg","dla8_t0.55_gamma","dla8_t0.55_temp",
            "dla8_t0.55_all","dla8_t0.55_bg_control","combined_strong","combined_weak")
    result=[]
    for r in study.recipes:
        if (r["pair"],r["flow"],r["s"],r["permission"])!=(pair,f,h,p):
            continue
        if r["common"]!="True" and r["legacy"]!="True":
            continue
        phases,recipe=unpack(r)
        schedule=make_schedule(pair,phases,recipe,p)
        assert schedule[3]>=-1e-9
        base=study.engine(pair,p,"symmetric")
        t=intervals(schedule,base.el.clocks)
        for name in controls:
            replay=study.engine(pair,p,name)
            entry,history=study.entry(pair,p,name,ambient,c["entry"]=="history60")
            info,_,_=replay.result(event_power(t,replay.el),entry,ambient)
            history_safe=(not history or history["history_hot_hi_C"]<=lim and history["history_pcb_C"]<=R["pcb_C"])
            result.append(dict(case=c["case"],pair=pair,flow=f,permission=p,id=r["id"],
                         setting=name,ambient_C=ambient,limit_C=lim,entry=c["entry"],common=r["common"],
                         legacy=r["legacy"],actions=r["actions"],status=status(info,lim),history_safe=history_safe,**info))
    grouped=defaultdict(list)
    for r in result:
        for scope in ("common","legacy"):
            if r[scope]=="True":
                grouped[r["setting"],scope].append(r)
    overview=[]
    for (v,pool),rows in sorted(grouped.items()):
        found=[r for r in rows if r["status"]=="safe"]
        best=min(rows,key=lambda r:(r["energy_J"],r["id"]))
        low=min(found,key=lambda r:(r["energy_J"],r["id"])) if found else None
        overview.append(dict(setting=v,pool=pool,candidates=len(rows),safe=len(found),
             min_id=best["id"],min_J=best["energy_J"],min_peak_C=best["hot_hi_C"],
             min_status=best["status"],lowest_peak_C=min(r["hot_hi_C"] for r in rows),
             safe_id=low["id"] if low else None,safe_J=low["energy_J"] if low else None,
             safe_peak_C=low["hot_hi_C"] if low else None,history_safe=best["history_safe"]))
    save("case_factor_certificates.csv.gz",result)
    save("case_factor_comparison.csv",overview)
    print("Bridge",len(result),"matched certificates",flush=True)

if __name__=="__main__":
    main()
