"""Preserve energy anchors and spend remaining slots on estimated post-retiming energy."""
from time import perf_counter
from runtime import CFG,HERE,PROJECT,np,px,x,read,write,source
import sys
sys.path.insert(0,str(PROJECT/"mapping_diversity"))
# This module belongs to the pinned mapping-diversity tree.
from experiment import Study,packed
from policy import potential


def candidates(study,arm):
    start=perf_counter()
    pool,raw=study.pool(False)
    seeds=pool[:20]
    def credit(p):
        return potential(study.j,p,study.width,len(study.sections),study.thermal,px)
    if arm in ("Reserve","Combined") and len(pool)>12:
        seeds=pool[:12]
        used={c["bits"] for c in seeds}
        remaining=pool[12:]
        def projection(i):
            p=remaining[i]["plan"]
            return x.ref_fast(study.j,p,study.H,study.entry)-credit(p),i
        selected=set()
        for i in sorted(range(len(remaining)),key=projection):
            c=remaining[i]
            if c["bits"] in used:
                continue
            seeds.append(c)
            used.add(c["bits"])
            selected.add(i)
            if len(seeds)==20:
                break
        seeds.extend(c for i,c in enumerate(remaining) if i not in selected)
        seeds=seeds[:20]
    ids=[study.certify(s["plan"]) for s in seeds]
    safe=[k for k in ids if study.data[k]["safe"]]
    energy=sorted(safe,key=lambda k:(study.data[k]["J"],k))
    prediction={k:study.data[k]["J"]-credit(study.plans[k]) for k in safe}
    order=energy
    if arm in ("Nominate","Combined"):
        anchors=[]
        maps=set()
        for k in energy:
            if study.data[k]["mapping"] not in maps:
                anchors.append(k)
                maps.add(study.data[k]["mapping"])
            if len(anchors)==2:
                break
        order=anchors+sorted(safe,key=lambda k:(prediction[k],k))
    picks=[]
    maps=set()
    for k in order:
        m=study.data[k]["mapping"]
        if m not in maps:
            picks.append(k)
            maps.add(m)
        if len(picks)==4:
            break
    after=[study.refine(k) for k in picks]
    tested=set(ids+after)
    w=min((k for k in tested if study.data[k]["safe"]),key=lambda k:(study.data[k]["J"],k),default=None)
    assert len(ids)<=20 and len(after)<=4 and len(tested)<=24 and perf_counter()-start<600
    return dict(seeds=ids,picks=picks,refined=after,certificates={k:study.data[k] for k in sorted(tested)},
                prediction=prediction,winner=w,plan=packed(study.plans[w],study.j) if w else None,
                raw_paths=raw,pool=len(pool),elapsed_s=perf_counter()-start)


def main(cid):
    path=HERE/"results"/f"candidate_{cid}.json.gz"
    if path.exists():
        return
    old=read(source(cid))
    study=Study(old["case"],old)
    assert x.schedule_hash(study.j)==old["jobs_hash"] and np.allclose(study.ini,old["initial_rise_K"]) and study.h["safe"]
    arms={a:candidates(study,a) for a in ("Energy","Reserve","Nominate","Combined")}
    oldwinner=old["methods"]["Proposed"]["winner"]
    assert arms["Energy"]["winner"]==oldwinner
    assert arms["Energy"]["seeds"]==[e["id"] for e in old["methods"]["Proposed"]["events"] if e["stage"]=="construct"]
    write(path,dict(case=old["case"],jobs_hash=old["jobs_hash"],entry=study.entry,initial=study.ini,arms=arms))
    print(cid,[(a,round(r["certificates"][r["winner"]]["J"],6) if r["winner"] else None) for a,r in arms.items()],flush=True)


if __name__=="__main__":
    import subprocess
    if len(sys.argv)>1:
        main(sys.argv[1])
    else:
        from concurrent.futures import ThreadPoolExecutor
        def worker(cid):
            subprocess.run([sys.executable,"-u",__file__,cid],check=True)
        with ThreadPoolExecutor(3) as workers:
            list(workers.map(worker,CFG["discovery"]+CFG["validation"]))
