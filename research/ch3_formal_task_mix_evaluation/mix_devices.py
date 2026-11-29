"""Partition actual certified work by device and request type, with event-integrated busy energy."""
from collections import Counter
from fractions import Fraction
import csv
import gzip
import hashlib
import io
import numpy as np
from mix_data import OUT
from schedule_diagnostics import extract, UNIT_NAMES, UNIT_DOMAINS

def device_observations(row,obj,req,plan,cert,folder,index,files,profiles,frequency):
    record=index["plans"][row["plan"]]
    raw=b"".join(extract(folder,files,(index["blocks"][b],"blocks/"+b)) for b in record["blocks"])
    assert hashlib.sha256(raw).hexdigest()==row["trace_sha256"]==record["trace_sha"]
    events=np.frombuffer(raw,np.float64).reshape(record["shape"])
    horizon=obj["horizon_ticks"]
    assert events.shape[1]==31 and events[0,0]==0 and events[-1,1]==horizon
    endpoints={int(t):i for i,t in enumerate(np.r_[events[:,0],horizon])}
    integrated=np.vstack((np.zeros((1,4)),np.cumsum(events[:,26:30],axis=0)))
    counts,ticks,active,total=Counter(),Counter(),Counter(),Counter()
    slot_rows=[]
    for j,r in enumerate(req):
        kind=r["kind"]
        for s,stage in enumerate(("pre","main","post")):
            u,k,start=plan["rows"][3*j+s]
            device=UNIT_NAMES[u]
            p=profiles[kind+"."+stage,UNIT_DOMAINS[u],k]
            dt=int(p["duration_ticks"]); end=start+dt
            increment=float(Fraction(dt,10000)*(Fraction(p["busy_W"])-Fraction(p["idle_W"])))
            actual=integrated[endpoints[end],u]-integrated[endpoints[start],u]
            key=(kind,device)
            ticks[key]+=dt;active[key]+=increment;total[key]+=actual
            if s==1:
                assert device in ("gpu","npu")
                counts[key]+=1
                slot_rows.append(dict(request=j,stream=r["stream"],kind=kind,scene=r["scene"],device=device,
                                      opp=k,start_tick=start,end_tick=end,activity_J=increment,busy_energy_J=actual))
    meta={k:row[k] for k in ("mix_pct","case","arm","rep","plan")}
    path=OUT/"assignments"/f'A{meta["mix_pct"]}'/meta["case"]/(meta["arm"]+".csv.gz")
    path.parent.mkdir(parents=True,exist_ok=True)
    text=io.StringIO(newline="")
    w=csv.DictWriter(text,fieldnames=slot_rows[0],lineterminator="\n")
    w.writeheader();w.writerows(slot_rows)
    path.write_bytes(gzip.compress(text.getvalue().encode(),mtime=0))
    n=Counter(r["kind"] for r in req)
    allocations=[]
    for kind in ("A","B"):
        assert sum(counts[kind,device] for device in ("gpu","npu"))==n[kind]
        for device in ("gpu","npu"):
            key=kind,device
            allocations.append(dict(**meta,kind=kind,device=device,type_total=n[kind],requests_on_device=counts[key],
                 share_within_type=counts[key]/n[kind],busy_s=ticks[key]/10000,activity_J=active[key],
                 busy_energy_J=total[key],assignment_file=path.relative_to(OUT).as_posix()))
    devices=[]
    for u,dev in enumerate(UNIT_NAMES):
        busy=sum(ticks[k,dev] for k in n)/10000
        transit=sum(x["transition_s"] for x in frequency if x["domain"]==UNIT_DOMAINS[u])
        idle=horizon/10000-busy-transit
        assert idle>=-1e-7
        devices.append(dict(**meta,device=dev,busy_s=busy,switch_s=transit,idle_s=idle,
              horizon_s=horizon/10000,utilization=busy*10000/horizon,peak_upper_C=cert["metrics"]["peak_hi"][u],
              activity_J=sum(active[k,dev] for k in n),busy_energy_J=sum(total[k,dev] for k in n),
              integrated_node_J=integrated[-1,u]))
    assert abs(sum(x["activity_J"] for x in devices)-cert["metrics"]["activity_J"])<2e-7
    assert abs(sum(x["integrated_node_J"] for x in devices)+cert["metrics"]["external_J"]-cert["metrics"]["E_J"])<2e-7
    return allocations,devices
