"""One case per fresh worker. Reuse parent data for comparison and check hashes."""
import csv
import gzip
import json
from functools import partial
from pathlib import Path
import sys
from time import perf_counter,process_time

HERE=Path(__file__).resolve().parent
PROJECT=HERE.parent
sys.path[:0]=[str(PROJECT),str(PROJECT/"mapping_diversity"),str(PROJECT/"final_algorithm")]
from experiment import archive,packed,four,formal,x,np
from mapping_diversity import policy
from mapspace.search import MapSearch
from final_algorithm import algorithm

CFG=json.loads((HERE/"design.json").read_text())
OUT=HERE/"results"


def condition(cid):
    if cid in CFG["new_cases"]:
        spec=CFG["new_cases"][cid]
        return dict(archive(spec["template"])["case"],id=cid,counts=spec["sequence"])
    return archive(cid)["case"]


def read(cid,name):
    return json.loads(gzip.decompress((OUT/cid/(name+".json.gz")).read_bytes()))


def expected(cid):
    with (PROJECT/"mapping_diversity/entry_regression.csv").open() as f:
        for row in csv.DictReader(f):
            if row["case"]==cid:
                return row["jobs_hash"], row["winner"] or None
    if cid not in CFG["new_cases"]:
        o=archive(cid)
        if len(o["case"]["counts"][0])==2:return o["jobs_hash"],o["methods"]["Proposed"]["winner"]
    return None


def direct(c,arm):
    is_four=len(c["counts"][0])==4
    search=(policy if is_four else None) if arm=="Base" else MapSearch(arm)
    menu=None if is_four else partial(formal.menu,deadline_bounds=True)
    return formal.solve_case(c,("Proposed",),menu,mapping_policy=search)


def collect(r,name,timing):
    from types import SimpleNamespace
    sys.path.insert(0,str(PROJECT/"prefinal_quality"))
    from audit_energy import Audit
    c=r["case"];j=np.array(r["jobs"]);H=r["H_ticks"]
    plant,entry,ini,_,j_check,h_check=formal.setup(c)
    assert np.array_equal(j,j_check) and h_check==H
    m=r["methods"]["Proposed"];cs=r["certificates"];win=m["winner"]
    calls=dict(zip(m["seeds_for_joint"],m["joint_results"]))
    assert len(calls)==len(m["joint_results"])<=4 and m["certs"]<=24 and not m["timeout"]
    width=c["scene_s"]*10000
    parts=np.split(j,np.searchsorted(j[:,0],np.arange(1,len(c["counts"]))*width))
    ix=[x.release_index(part) for part in parts]
    seeds=[];bits=[]
    for item in m["events"]:
        if item["stage"]!="construct":continue
        modes=np.concatenate([x.assignment(js,coords,q) for js,coords,q in zip(parts,ix,item["origin"])])
        p,ok=x.cm.replay(j,modes,H,entry);k=item["id"];v=cs[k]
        assert ok and x.schedule_hash(p)==k
        s=policy.signature(modes);bits.append(s)
        thermal=plant.beta*np.repeat(ini[1:3],[8,4])
        credit=policy.potential(j,p,width,len(parts),thermal,x.px)
        z=cs[calls[k]] if k in calls else None
        if z:assert z["mapping"]==v["mapping"]
        seeds.append(dict(id=k,mapping=v["mapping"],J=v["J"],safe=v["safe"],credit_J=credit,
                       predicted_J=v["J"]-credit,post_J=z["J"] if z else None,
                       accepted_J=min(v["J"],z["J"]) if z and z["safe"] else (v["J"] if z else None),
                       post_safe=z["safe"] if z else None))
    assert len(seeds)<=20 and len(set(calls.values())|{s["id"] for s in seeds})==m["certs"]
    anchor=min((i for i,s in enumerate(seeds) if s["safe"]),key=lambda i:seeds[i]["J"],default=0)
    for seed,b in zip(seeds,bits):seed["distance_to_best_pct"]=100*(b^bits[anchor]).bit_count()/len(j)
    best=min((k for k in {i["id"] for i in m["events"]} if cs[k]["safe"]),key=lambda k:(cs[k]["J"],k),default=None)
    assert best==win
    err=None
    if win:
        err=Audit(SimpleNamespace(j=j,H=H,entry=entry,ini=ini,plant=plant)).check(r["plans"][win],cs[win])
    evidence=expected(c["id"]) if name=="Base" else None
    if evidence:assert evidence==(r["jobs_hash"],win)
    return dict(case=c,arm=name,jobs_hash=r["jobs_hash"],requests=len(j),H=H,entry=entry,initial=ini,
            winner=win,J=cs[win]["J"] if win else None,peak_C=cs[win]["peak"] if win else None,
            upper_C=cs[win]["upper"] if win else None,audit_error_J=err,archive_hash_checked=bool(evidence),
            seed_data=seeds,mean_hamming_pct=100*policy.distance(bits,len(j)),nominated=list(calls.items()),
            meta={k:v for k,v in m.items() if k not in ("events","winner","joint_results","seeds_for_joint")},
            winner_plan=packed(r["plans"][win],j) if win else None,timing=timing)


def main(cid,stage):
    c=condition(cid)
    arms=CFG["arms"] if stage=="discovery" else [json.loads((HERE/"selection.json").read_text())["finalist"]]
    dest=OUT/cid;dest.mkdir(parents=True,exist_ok=True)
    for name in ["Base",*arms]:
        start=perf_counter();cpu=process_time()
        if name=="Base":
            stream=algorithm.records([c])
            r=next(stream)
        else:r=direct(c,name)
        timing=dict(wall_s=perf_counter()-start,cpu_s=process_time()-cpu)
        data=collect(r,name,timing)
        raw=json.dumps(data,default=x.cm.serial,separators=(",",":"),allow_nan=False).encode()
        (dest/(name+".json.gz")).write_bytes(gzip.compress(raw,mtime=0))
        print(cid,name,data["J"],len({s["mapping"] for s in data["seed_data"]}),flush=True)


if __name__=="__main__":main(*sys.argv[1:])
