"""Only open the recovery path when no seed has a safe certificate."""
from time import perf_counter
from runtime import CFG,HERE,PROJECT,np,x,setup,source,read,write,at_limit,history_safe
from hotspot import priced_plan


def recover(case,seeds,context,limit,arm,started):
    plant,entry,ini,h,j,H=context
    certs={}
    plans={}
    log=[]
    def certify(p):
        x.cm.validate(j,p,H,entry)
        k=x.schedule_hash(p)
        if k not in certs:
            L=x.cm.ledger(j,p,H,entry)
            v,_=at_limit(case["plant"],L,ini,limit)
            v.update(mapping=x.hashlib.sha256((p[:,0]>=8).tobytes()).hexdigest())
            certs[k]=v
            plans[k]=p
        return k
    ids=[certify(p) for p in seeds]
    safe=[k for k in ids if certs[k]["safe"]]
    # Frozen safe branch: same energy order, one representative per device mapping.
    eligible=safe if safe else ids if arm!="Frozen" else []
    order=sorted(eligible,key=lambda k:(certs[k]["J"],k) if safe else (certs[k]["peak"],certs[k]["J"],k))
    unique=[]
    mappings=set()
    for k in order:
        if certs[k]["mapping"] not in mappings:
            mappings.add(certs[k]["mapping"])
            unique.append(k)
    def refine(k,price):
        if perf_counter()-started>=CFG["wall_s"]:
            raise TimeoutError("case budget")
        p=plans[k]
        L=x.cm.ledger(j,p,H,entry)
        _,tr=x.cm.evaluate(case["plant"],L,ini)
        if price:
            z,meta=priced_plan(j,p,H,entry,L,tr,plant,price)
        else:
            z=x.retime(j,p,H,entry,L,tr*plant.beta)
            meta={"price_J_K":0}
        assert np.array_equal(z[:,0]>=8,p[:,0]>=8)
        target=certify(z)
        log.append(dict(origin=k,result=target,**meta))
        return target
    if not safe and arm=="Hybrid" and unique:
        for k in unique[:2]:
            refine(k,0)
        if any(v["safe"] for v in certs.values()):
            for k in unique[2:4]:
                refine(k,0)
        else:
            for price in (2.,24.):
                origin=min(plans,key=lambda k:(certs[k]["peak"],certs[k]["J"],k))
                current=refine(origin,price)
                if certs[current]["safe"]:
                    break
    elif safe or arm!="HotPrice":
        for k in unique[:4]:
            refine(k,0)
    elif unique:
        # First try the frozen energy objective on the coolest timing-legal map.
        current=refine(unique[0],0)
        for i,price in enumerate(CFG["recovery_penalties_J_per_K"]):
            if certs[current]["safe"]:
                break
            # Re-linearize about the coolest observed plan; alternate a second map if available.
            if i==1 and len(unique)>1:
                origin=unique[1]
            else:
                origin=min(plans,key=lambda k:(certs[k]["peak"],certs[k]["J"],k))
            current=refine(origin,price)
    assert len(ids)<=20 and len(log)<=4 and len(certs)<=24 and perf_counter()-started<CFG["wall_s"]
    win=min((k for k,v in certs.items() if v["safe"]),key=lambda k:(certs[k]["J"],k),default=None)
    return dict(seeds=ids,certificates=certs,refinements=log,winner=win,plan=plans.get(win),
                status="safe" if win else "no_safe_schedule_found",elapsed_s=perf_counter()-started)


def reconstruct(old,context):
    _,entry,_,_,j,H=context
    m=old["methods"]["Proposed"]
    keys=[e["id"] for e in m["events"] if e["stage"]=="construct"]
    seeds=[]
    sections=np.split(j,np.searchsorted(j[:,0],np.arange(1,len(old["case"]["counts"]))*old["case"]["scene_s"]*10000))
    for event in (e for e in m["events"] if e["stage"]=="construct"):
        k=event["id"]
        if k in old.get("plans",{}):
            p=np.asarray(old["plans"][k])
        else:
            modes=np.concatenate([x.assignment(js,x.release_index(js),q) for js,q in zip(sections,event["origin"])])
            p,ok=x.cm.replay(j,modes,H,entry)
            assert ok
        seeds.append(p)
    assert [x.schedule_hash(p) for p in seeds]==keys
    return seeds


def main():
    for cid,limits in CFG["thermal"].items():
        old=read(source(cid))
        context=setup(old["case"])
        plant,entry,ini,h,j,H=context
        assert x.schedule_hash(j)==old["jobs_hash"] and np.allclose(ini,old["initial_rise_K"])
        seeds=reconstruct(old,context)
        for limit in limits:
            path=HERE/"results"/f"thermal_{cid}_{limit}.json.gz"
            if path.exists():
                continue
            allowed=history_safe(old["case"],h,limit,plant,entry)
            result={arm:recover(old["case"],seeds,context,limit,arm,perf_counter()) if allowed else
                    dict(status="invalid_history",winner=None,seeds=[],certificates={},refinements=[])
                    for arm in ("Frozen","HotEnergy","HotPrice")}
            write(path,dict(case=old["case"],limit_C=limit,jobs_hash=old["jobs_hash"],history=h,arms=result))
            print(cid,limit,[(a,r["certificates"].get(r["winner"],{}).get("J")) for a,r in result.items()],flush=True)


if __name__=="__main__":
    main()
