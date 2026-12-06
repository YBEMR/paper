"""Post-hoc stratified panel of mapping-fixed refinements, excluded from method winners."""
import csv
import sys
import subprocess
from collections import defaultdict
from trials import CFG,HERE,OUT,algorithm,condition,formal,np,policy,read,x

CASES=("four_mix_8","four_mix_4","D1_25","ratio_4")


def panel(cid):
    c=condition(cid);stream=algorithm.records([c],map_rule="MapEnergy")
    r=next(stream);arm=r["methods"]["Proposed"]
    hist=read(cid,"MapEnergy")
    assert r["jobs_hash"]==hist["jobs_hash"] and arm["winner"]==hist["winner"]
    measured={}
    for path in sorted((OUT/cid).glob("*.json.gz")):
        raw=read(cid,path.name[:-8])
        for s in raw["seed_data"]:
            if s["accepted_J"] is not None:measured[s["id"]]=s
    lookup={e["id"]:e["origin"] for e in arm["events"] if e["stage"]=="construct"}
    safe=sorted((s for s in hist["seed_data"] if s["safe"]),key=lambda s:(s["J"],s["id"]))
    selected=[]
    for band,chunk in enumerate(np.array_split(np.array(safe,dtype=object),3),1):
        by_distance=sorted(chunk,key=lambda s:(s["distance_to_best_pct"],s["id"]))
        if not by_distance:continue
        for i in np.linspace(0,len(chunk)-1,min(4,len(chunk))).round().astype(int):
            selected.append((band,by_distance[i]))
    plant,entry,ini,_,j,H=formal.setup(c)
    parts=np.split(j,np.searchsorted(j[:,0],np.arange(1,len(c["counts"]))*c["scene_s"]*10000))
    ix=[x.release_index(js) for js in parts]
    rows=[]
    for band,s in selected:
        k=s["id"]
        if k in measured:
            after=measured[k]["accepted_J"];raw_J=measured[k]["post_J"];safe_after=measured[k]["post_safe"]
        else:
            modes=np.concatenate([x.assignment(js,co,q) for js,co,q in zip(parts,ix,lookup[k])])
            p,ok=x.cm.replay(j,modes,H,entry)
            assert ok and x.schedule_hash(p)==k
            L=x.cm.ledger(j,p,H,entry);cert,tr=x.cm.evaluate(c["plant"],L,ini)
            assert abs(cert["J"]-s["J"])<1e-7
            z=x.retime(j,p,H,entry,L,tr*plant.beta)
            x.cm.validate(j,z,H,entry)
            assert np.array_equal(z[:,0]>=8,p[:,0]>=8)
            v,_=x.cm.evaluate(c["plant"],x.cm.ledger(j,z,H,entry),ini)
            raw_J=v["J"];safe_after=v["safe"];after=min(s["J"],raw_J) if safe_after else s["J"]
        rows.append(dict(case=cid,energy_band=band,seed=k,mapping=s["mapping"],distance_pct=s["distance_to_best_pct"],
                         initial_J=s["J"],forecast_J=s["predicted_J"],credit_J=s["credit_J"],post_J=raw_J,
                         safe_after=safe_after,accepted_J=after,gain_J=s["J"]-after,reused=k in measured))
    with (HERE/("panel_"+cid+".csv")).open("w",newline="") as fp:
        w=csv.DictWriter(fp,fieldnames=list(rows[0]),lineterminator="\n");w.writeheader();w.writerows(rows)


if __name__=="__main__":
    if len(sys.argv)>1:panel(sys.argv[1])
    else:
        for cid in CASES:subprocess.run([sys.executable,"-X","utf8",__file__,cid],check=True)
