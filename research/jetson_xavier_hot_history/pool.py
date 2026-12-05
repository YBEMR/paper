"""Independent 20/400 common candidate pools, assembled from verified phase ledgers."""
from concurrent.futures import ProcessPoolExecutor
from time import perf_counter
import os

import numpy as np

from common import C, E, Physics, TEMP, TICK, classify, inputs, make, numeric, read, write, table
from physical import frontier


def combine(a,b):
    if a["status"] in ("deadline","cross_cycle_pending"):
        return a
    if b["status"] in ("deadline","cross_cycle_pending"):
        return b
    order={"safe":0,"unresolved":1,"hot":2}
    return ({k:a[k]+b[k] for k in ("energy_J","reference_J","temperature_J","switches")}
            |{k:max(a[k],b[k]) for k in ("hot_lo_C","hot_hi_C","TTP_hi_C")}
            |{"slack_ms":min(a["slack_ms"],b["slack_ms"]),
              "status":max((a["status"],b["status"]),key=order.get)})


def task(name, payload, hist, action_sets):
    start=perf_counter()
    phy=Physics(payload)
    light,heavy=action_sets
    initial=next(iter(hist.values()))["clock"]
    assert all(data["clock"]==initial for data in hist.values())
    L=(C.LIGHT,)*8
    H=(C.HEAVY,)*8
    h16={a:make(H+H,(a,)*16,initial) for a in heavy}
    l8={a:make(L,(a,)*8,initial) for a in light}
    h8={(a,f):make(H,(a,)*8,f) for a in heavy for f in range(2)}

    def open_path(l,h):
        # All legal prefix jobs are drained by the seam. The only scheduler
        # state at the seam is the actual outgoing GPU clock.
        a,b=l8[l],h8[h,l8[l].timing[3]]
        return a,b

    def merge(a,b,x):
        ra=numeric(phy,a,x)
        if a.events is None or b.events is None:
            return ra if a.events is None else numeric(phy,b,x)
        end=phy.walk(a.events,x)[0]
        return combine(ra,numeric(phy,b,end))

    seed=(min(light,key=light.get),min(heavy,key=heavy.get))
    rows, summaries={},[]
    for label,data in hist.items():
        if not data["admitted"]:
            continue
        x=np.asarray(data["temperature_C"])-TEMP
        first={}
        for l,a in l8.items():
            first[l]=(numeric(phy,a,x),phy.walk(a.events,x)[0] if a.events is not None else None)
        for flow,keys in (("heavy",[(None,a) for a in heavy]),
                          ("light_heavy",[(l,h) for l in light for h in heavy])):
            rec=[]
            for l,h in keys:
                if l is None:
                    r=numeric(phy,h16[h],x)
                else:
                    a,b=open_path(l,h)
                    base,end=first[l]
                    r=base if end is None else combine(base,numeric(phy,b,end))
                rec.append({"id":str((l,h)),"light":l,"heavy":h,"seed":h==seed[1] and
                            (l is None or l==seed[0]),**r})
            legal=[r for r in rec if "energy_J" in r]
            safe=[r for r in legal if r["status"]=="safe"]
            row={"model":name,"history":label,"flow":flow,"total":len(rec),"legal":len(legal),
                 **{v:sum(r["status"]==v for r in legal) for v in ("safe","hot","unresolved")},
                 "minimum":min(legal,key=lambda r:(r["energy_J"],r["id"]),default=None),
                 "safe_minimum":min(safe,key=lambda r:(r["energy_J"],r["id"]),default=None),
                 "coolest":min(legal,key=lambda r:(r["hot_hi_C"],r["id"]),default=None),
                 "seed":next(r for r in rec if r["seed"]),
                 "frontier":frontier(rec)}
            rows[label+"/"+flow]=rec
            summaries.append(row)
        # Check a reference and a clock-changing pairing against a completely
        # unsplit replay, including the actual GPU seam before the heavy phase.
        for l,h in (seed,(next(x for x in light if x[0]==1),seed[1])):
            f=make(L+H,(l,)*8+(h,)*8,initial)
            a,b=open_path(l,h)
            independent=numeric(phy,f,x)
            sliced=merge(a,b,x)
            assert independent["status"]==sliced["status"]
            if "energy_J" in independent:
                for k in ("energy_J","hot_lo_C","hot_hi_C","TTP_hi_C","reference_J","switches"):
                    assert abs(independent[k]-sliced[k])<1e-8,(name,k)
    return name,rows,summaries,perf_counter()-start


def main():
    start=perf_counter()
    _,menus,models,_=inputs()
    histories=read("histories.json")
    action_sets=tuple({a.key:a.score_j for a in menus[ct]} for ct in (C.LIGHT,C.HEAVY))
    workers=min(len(models),max(1,min(os.cpu_count() or 1,5)))
    rows,summaries,costs={},{},{}
    with ProcessPoolExecutor(max_workers=workers) as pool:
        futures={name:pool.submit(task,name,payload,histories[name],action_sets)
                 for name,payload in models.items()}
        for name,future in futures.items():
            key,data,roll,elapsed=future.result()
            rows[key]=data
            summaries[key]=roll
            costs[key]=elapsed
            print(key,len(data),round(elapsed,2),flush=True)
    write("pool_records.json.gz",rows)
    write("pool_summary.json.gz",[row for group in summaries.values() for row in group])
    table("pool_counts.csv",[{**{k:v for k,v in r.items() if k in
          ("model","history","flow","total","legal","safe","hot","unresolved")},
        "seed":r["seed"]["status"],"minimum_status":(r["minimum"] or {}).get("status"),
        "minimum_J":(r["minimum"] or {}).get("energy_J"),
        "safe_minimum_J":(r["safe_minimum"] or {}).get("energy_J"),
        "coolest_hi_C":(r["coolest"] or {}).get("hot_hi_C"),"frontier_size":len(r["frontier"])}
        for group in summaries.values() for r in group])
    write("pool_timing.json",{"wall_s":perf_counter()-start,"workers":workers,"by_model_s":costs})


if __name__=="__main__":
    main()
