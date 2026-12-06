"""One bounded neighborhood around the best accepted schedule. No iterative tuning."""
from study_io import *
from audit_energy import Audit
from numba import njit
from collections import Counter
from evaluate import one as frozen_evaluation
import evaluate as frozen
from unittest.mock import patch

@njit
def surrogate(j,p,H,entry,temps,beta,idle,ib,act,bs):
    # Accelerator part of full energy at time-averaged inherited seed temperatures.
    t=np.zeros(2,np.int64)
    clock=entry.copy()
    total=0.
    for i in range(len(p)):
        f,s,e=p[i]
        u=int(f>=8)
        prev=clock[u]
        total+=(s-t[u])*(idle[prev]+ib[prev]*temps[u]*beta)
        total+=(e-s)*(idle[f]+act[j[i,1],f]+bs[j[i,1],f]*temps[u]*beta)
        total+=3.75*int(prev!=f)
        t[u]=e
        clock[u]=f
    for u in range(2):total+=(H-t[u])*(idle[clock[u]]+beta*ib[clock[u]]*temps[u])
    return total/10000.

def spread(ids,n,phase):
    if len(ids)<n:return None
    return ids[np.floor((np.arange(n)+phase)*len(ids)/n).astype(int)]

def edits(j,p,seconds):
    typ=j[:,1]
    sec=j[:,0]//10000
    dev=p[:,0]>=8
    for scene in range(2):
        start=scene*seconds
        for width in CFG["mapping"]["window_seconds"]:
            for offset in range(0,seconds-width+1,width):
                windows=[list(range(start+offset,start+offset+width))]
                if offset==0 and width==1: windows.append(list(range(start,start+seconds)))
                for times in windows:
                    for kind in (0,1):
                        for source in (0,1):
                            for n in CFG["mapping"]["quota_changes_per_second"]:
                                for phase in CFG["mapping"]["phase_offsets"]:
                                    left=[]
                                    right=[]
                                    can_swap=True
                                    for t in times:
                                        a=spread(np.flatnonzero((sec==t)&(typ==kind)&(dev==source)),n,phase)
                                        if a is None:break
                                        left.extend(a)
                                        pool=list(np.flatnonzero((sec==t)&(typ!=kind)&(dev!=source)))
                                        if len(pool)<n:can_swap=False
                                        if can_swap:
                                            for i in a:
                                                v=min(pool,key=lambda z:(abs(int(j[z,0]-j[i,0])),z))
                                                right.append(v)
                                                pool.remove(v)
                                    if len(left)!=n*len(times):continue
                                    meta=dict(scene=scene,seconds=times,task_class=kind,source_device=source,
                                              per_second=n,phase=phase)
                                    yield "quota",np.array(left),meta
                                    if can_swap:yield "swap",np.array(left+right),meta

def search(c,best,initial):
    flow=Flow(c);j,H,entry=flow.j,flow.H,flow.entry
    base,L,tr=flow.cert(initial)
    assert base["safe"] and abs(base["J"]-best["J"])<1e-7 and base["id"]==best["id"]
    mean=np.average(.5*(tr[1:,1:3]+tr[:-1,1:3]),axis=0,weights=np.diff(L[0]))
    original_modes=initial[:,0]
    dev=original_modes>=8
    sec=j[:,0]//(c["scene_s"]*10000)
    target=np.zeros((2,2,2),int)
    for s in (0,1):
        for k in (0,1):
            for u in (0,1):
                ids=np.where((sec==s)&(j[:,1]==k)&(dev==u))[0]
                choices=original_modes[ids]
                if not len(choices):choices=original_modes[(sec==s)&(dev==u)]
                target[s,k,u]=np.bincount(choices).argmax() if len(choices) else (7,11)[u]
    counters={name:Counter() for name in CFG["mapping"]["templates"]}
    ranks={name:{} for name in counters}
    # Score distinct legal proposals and keep the best representative for each edit set.
    for family,ids,meta in edits(j,initial,c["scene_s"]):
        for policy in CFG["mapping"]["device_modes"]:
            stats=counters[family]
            stats["generated"]+=1
            mode=original_modes.copy()
            dest=(~dev[ids]).astype(int)
            mode[ids]=target[sec[ids],j[ids,1],dest] if policy=="typical" else np.where(dest,11,7)
            p,ok=x.cm.replay(j,mode,H,entry)
            if not ok:continue
            stats["timing_legal"]+=1
            key=tuple(sorted(map(int,ids)))
            score=surrogate(j,p,H,entry,mean,flow.plant.beta,x.px.idle,x.px.ib,x.px.act,x.px.bs)
            d=ranks[family].get(key)
            if d is None or score<d[0]:
                ranks[family][key]=(score,dict(meta,frequency_policy=policy))
    audit=Audit(flow)
    wins={"incumbent":(base,initial)}
    records=[]
    def trial(p,family,tag,**info):
        v,ledger,trace=flow.cert(p)
        q=flow.sweep(p,ledger,trace)
        a,_,_=flow.cert(q)
        row=dict(family=family,tag=tag,raw=v,sweep=a,changed_tasks=int(np.sum((p[:,0]>=8)!=dev)),**info)
        records.append(row)
        for item,plan in [(v,p),(a,q)]:
            if item["safe"] and (family not in wins or item["J"]<wins[family][0]["J"]):
                wins[family]=(item,plan.copy())
    trial(initial,"control","incumbent")
    q,ok=x.cm.replay(j,original_modes,H,entry)
    if ok and x.schedule_hash(q)!=base["id"]:trial(q,"control","earliest-replay")
    for family,buf in ranks.items():
        counters[family]["distinct_legal_maps"]=len(buf)
        order=sorted(buf.items(),key=lambda v:(v[1][0],v[0]))[:CFG["mapping"]["sweep_per_template"]]
        for ix,(key,(score,meta)) in enumerate(order):
            ids=np.array(key);dest=(~dev[ids]).astype(int);mode=original_modes.copy()
            mode[ids]=target[sec[ids],j[ids,1],dest] if meta["frequency_policy"]=="typical" else np.where(dest,11,7)
            p,ok=x.cm.replay(j,mode,H,entry)
            assert ok
            trial(p,family,ix,indices=key,metadata=meta,surrogate_J=score)
    control=min(wins[n][0]["J"] for n in ["incumbent","control"])
    best_family=min(wins,key=lambda k:wins[k][0]["J"])
    gains={k:gain(control,min(control,v[0]["J"])) for k,v in wins.items() if k in ranks}
    data=dict(case=c,counts=counters,incumbent=base,same_mapping_J=control,
              winner=best_family,best_J=wins[best_family][0]["J"],increment_pct=gain(control,wins[best_family][0]["J"]),
              total_pct=gain(base["J"],wins[best_family][0]["J"]),family_gain_pct=gains,records=records,
              best_by_family={k:v[0] for k,v in wins.items()},
              direct_errors_J={k:audit.check(p,v) for k,(v,p) in wins.items()})
    write(OUT/(c["id"]+"_mapping.json"),data)
    write(OUT/(c["id"]+"_witnesses.json"),{v["id"]:p for v,p in wins.values()})
    print(c["id"],data["winner"],data["increment_pct"],data["total_pct"],flush=True)
    return data

def main():
    discovery=[search(CASES[cid],*original(cid)) for cid in CFG["focus"]]
    gains=[r["increment_pct"] for r in discovery]
    trigger=max(gains)>=.05 or sum(v>=.02 for v in gains)>=2
    held=[]
    if trigger:
        for c in CFG["holdouts"]:
            with patch.object(frozen,"OUT",OUT):
                r=frozen_evaluation(c)
            assert r["history"]["safe"] and r["arms"]["Proposed"]["safe"]
            a=r["arms"]["Proposed"]
            write(OUT/(c["id"]+"_frozen.json"),r)
            p=np.array(json.loads((OUT/(c["id"]+"_plans.json")).read_text())[a["id"]],dtype=np.int64)
            held.append(search(c,a,p)["increment_pct"])
    write(OUT/"decision.json",dict(discovery=gains,trigger=trigger,holdout=held,
                                    adopt=sum(v>=.10 for v in held)>=2))
if __name__=="__main__":main()
