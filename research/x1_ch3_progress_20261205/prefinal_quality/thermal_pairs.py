"""Identical-seed comparison, changing only the global timing/frequency cost."""
from study_io import *
from audit_energy import Audit

def one(cid):
    case=CASES[cid]; f=Flow(case); audit=Audit(f)
    r=load_result(cid); arm=r["arms"]["Proposed"]
    seeds=[s for s in arm["candidates"] if s["stage"]=="construct" and s["safe"]]
    best_seed=min(seeds,key=lambda s:(s["J"],s["id"]))
    cost={m:(best_seed["J"],best_seed["id"]) for m in ["ref","thermal"]}
    ix=x.release_index(f.j)
    split=len(f.j[f.j[:,0]<case["scene_s"]*10000])
    rows=[];seen=set()
    for s in sorted(seeds,key=lambda s:(s["J"],s["id"])):
        if s["mapping"] in seen:continue
        seen.add(s["mapping"])
        qs=s["recipe"]
        mode=np.r_[x.assignment(f.j[:split],ix[:split],qs[0]),x.assignment(f.j[split:],ix[split:],qs[1])]
        p,ok=x.cm.replay(f.j,mode,f.H,f.entry)
        assert ok and x.schedule_hash(p)==s["id"]
        v,L,tr=f.cert(p)
        assert v["safe"] and abs(v["J"]-s["J"])<1e-7
        row={"seed":v,"recipe":qs,"mapping":s["mapping"]}
        for name,trace in [("ref",None),("thermal",tr)]:
            plan=f.sweep(p,L,trace)
            a,_,_=f.cert(plan)
            a["direct_error_J"]=audit.check(plan,a)
            a["changed_modes"]=int(np.sum(p[:,0]!=plan[:,0]))
            a["changed_ends"]=int(np.sum(p[:,2]!=plan[:,2]))
            a["accepted_J"]=min(v["J"],a["J"]) if a["safe"] else v["J"]
            row[name]=a
            if a["safe"]:cost[name]=min(cost[name],(a["J"],a["id"]))
        row["saving_pct"]=gain(row["ref"]["accepted_J"],row["thermal"]["accepted_J"])
        rows.append(row)
        if len(seen)==x.REG["distinct_mappings_for_one_sweep"]:break
    assert abs(cost["thermal"][0]-arm["J"])<1e-7
    assert len(rows)==arm["sweeps"]
    result=dict(case=case,shared_best_seed_J=best_seed["J"],pairs=rows,portfolio=cost,
                portfolio_saving_pct=gain(cost["ref"][0],cost["thermal"][0]))
    write(OUT/(cid+"_thermal.json"),result)
    print(cid,len(rows),result["portfolio_saving_pct"],flush=True)
if __name__=="__main__":
    for cid in CFG["controlled_flows"]:one(cid)
