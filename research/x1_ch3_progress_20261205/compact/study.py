"""Run fixed-profile batches for energy, and one fresh worker per timing measurement."""
import argparse
import base64
import csv
import gzip
import json
import os
import subprocess
import sys
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from pathlib import Path
from time import perf_counter

HERE=Path(__file__).resolve().parent
PROJECT=HERE.parent
CFG=json.loads((HERE/"design.json").read_bytes())
for lib in ("OPENBLAS","OMP","MKL","NUMBA"):
    os.environ[lib+"_NUM_THREADS"]="1"


def table(name):
    with (PROJECT/name).open(encoding="utf-8-sig",newline="") as f:
        return list(csv.DictReader(f))


def cases():
    sys.path.insert(0,str(PROJECT))
    from synthesis.worker import case_for
    return case_for


@lru_cache(None)
def condition(tag):
    name,_,value=tag.partition("@")
    case_for=cases()
    if name in CFG["holdouts"]:
        spec=CFG["holdouts"][name]
        c=case_for(spec["template"])
        c=dict(c,id=name,counts=[c["counts"][i] for i in spec["indices"]])
    else:
        c=case_for(name)
    return dict(c,limit_C=float(value or 80))


def path_for(tag,arm,rep):
    return HERE/("samples" if rep else "receipts")/f"{tag}_{arm}_{rep}.json.gz"


def read(path):
    return json.loads(gzip.decompress(path.read_bytes()))


def worker(arm,tags,rep):
    import numpy as np
    from types import SimpleNamespace
    configs=[condition(tag) for tag in tags]
    from synthesis.worker import algorithm,formal,x
    sys.path.insert(0,str(PROJECT/"prefinal_quality"))
    from audit_energy import Audit
    start=perf_counter()
    stream=algorithm.records(configs,map_rule=arm)
    for tag,c in zip(tags,configs):
        r=next(stream)
        wall=perf_counter()-start
        m=r["methods"].get("Proposed",{})
        v=algorithm.delivery(r)
        cert=v["certificate"] or {}
        p=v["plan"];j=r["jobs"]
        events=m.get("events",[])
        picks=m.get("seeds_for_joint",[]);joint=m.get("joint_results",[])
        cs=r["certificates"]
        win=v["winner"]
        safe=[k for k in cs if cs[k]["safe"]]
        assert win==min(safe,key=lambda k:(cs[k]["J"],k),default=None)
        assert all(cs[k]["mapping"]==cs[l]["mapping"] for k,l in zip(picks,joint))
        seeds=[e["id"] for e in events if e["stage"]=="construct"]
        attempts=m.get("screen_attempts",m.get("attempts",0))
        assert len(picks)==len(joint)<=4 and len(seeds)<=20 and len(cs)<=24 and attempts<=1536
        assert not m.get("timeout") and wall<600
        row=dict(tag=tag,arm=arm,rep=rep,case=c,status=v["status"],winner=win,J=cert.get("J"),
                 peak_C=cert.get("peak"),upper_C=cert.get("upper"),jobs_hash=r["jobs_hash"],
                 attempts=attempts,seeds=len(seeds),maps=len({cs[k]["mapping"] for k in seeds}),
                 nominations=len(picks),certificates=len(cs),recovery=m.get("hot_recovery",False),
                 route=m.get("route"),wall_s=wall,first_safe_s=m["first_safe_clock"]-start if m.get("first_safe_clock") else None,
                 stages=m.get("stage_s",{}))
        if rep:
            assert len(tags)==1
        else:
            row.update(initial=r["initial_rise_K"],history=r["history"],entry=r["entry"],events=events,
                       picks=picks,joint=joint,certs=cs,diagnosis=v["diagnosis"])
            if win:
                assert x.schedule_hash(p)==win and cert["upper"]<=c["limit_C"]+1e-7
                plant,entry,ini,_,jobs,horizon=formal.setup(c)
                assert np.array_equal(jobs,j) and np.allclose(ini,r["initial_rise_K"])
                row["independent_error_J"]=Audit(SimpleNamespace(j=j,H=horizon,entry=entry,ini=ini,plant=plant)).check(p,cert)
                a=np.column_stack((p[:,0],p[:,1]-j[:,0],p[:,2]-p[:,1]))
                assert a.min()>=0 and a.max()<65536
                row["packed_u16le"]=base64.b64encode(a.astype("<u2").tobytes()).decode()
        dest=path_for(tag,arm,rep);dest.parent.mkdir(exist_ok=True)
        temp=dest.with_suffix(".tmp")
        temp.write_bytes(gzip.compress(json.dumps(row,default=x.cm.serial,separators=(",",":"),allow_nan=False).encode(),mtime=0))
        temp.replace(dest)
        print(tag,arm,row["status"],row["J"],flush=True)
        start=perf_counter()
    stream.close()


def references():
    rows={r["case"]:r for r in table("synthesis/regression.csv")}
    for r in table("synthesis/thermal.csv")+table("synthesis/mixed_thermal.csv"):
        if r.get("arm","Adaptive")=="Adaptive":
            rows[r["case"]+"@"+format(float(r["limit_C"]),"g")]=r
    for r in table("synthesis/holdout.csv"):
        if r["arm"]=="Adaptive":rows[r["case"]]=r
    return rows


def inherited(tag,arm):
    if arm not in ("Lean","LeanPrefix","KeepAnchors"):return False
    counts=condition(tag)["counts"]
    return not 1<len(set(map(tuple,counts)))<len(counts)


def same_search(tag,arm):
    counts=condition(tag)["counts"]
    repeated=1<len(set(map(tuple,counts)))<len(counts)
    if repeated and arm in ("Lean","Mixed","Unified"):
        return ("Unified","Lean","Mixed")
    if repeated and arm in ("Prefix","LeanPrefix","MixedPrefix"):
        return ("Prefix","LeanPrefix","MixedPrefix")
    if not repeated and arm in ("Mixed","MixedPrefix"):
        return ("Mixed","MixedPrefix")
    return (arm,)


def evidence(tag,arm):
    for name in dict.fromkeys((arm,*same_search(tag,arm))):
        p=path_for(tag,name,0)
        if p.exists():return p
    return None


def batches(jobs):
    work=defaultdict(list)
    scheduled=set()
    for tag,arm,rep in jobs:
        if path_for(tag,arm,rep).exists() or (not rep and evidence(tag,arm)):continue
        key=(tag,same_search(tag,arm),rep)
        if key in scheduled:continue
        scheduled.add(key)
        c=condition(tag);dim=len(c["counts"][0])
        profile=c.get("profile",c["plant"])
        work[arm,rep,dim,profile,c["limit_C"]].append(tag)
    def run(entry):
        (arm,rep,*_),tags=entry
        cmd=[sys.executable,"-X","utf8",__file__,"worker",arm,str(rep),*tags]
        subprocess.run(cmd,check=True)
    with ThreadPoolExecutor(3) as pool:list(pool.map(run,work.items()))


if __name__=="__main__":
    stage,*args=sys.argv[1:]
    if stage=="worker":
        arm,rep,*tags=args;worker(arm,tags,int(rep))
    elif stage=="screen":
        batches((tag,arm,0) for arm in CFG["order"][:-1] for tag in CFG["development"] if not inherited(tag,arm))
    elif stage=="challenge":
        batches((tag,arm,0) for arm in ("Prefix","Unified","Mixed") for tag in CFG["challenge"])
    elif stage=="validate":
        arm=args[0]
        jobs=[(tag,arm,0) for tag in references() if not inherited(tag,arm)]
        batches(jobs)
    elif stage=="holdout":
        batches((tag,method,0) for tag in CFG["holdouts"] for method in (args[0],"Adaptive"))
    elif stage=="timing":
        arm=args[0]
        for rep in range(1,CFG["timing"]["reps"]+1):
            for ix,tag in enumerate(CFG["timing"]["cases"]):
                for method in ((arm,"Adaptive") if (rep+ix)%2 else ("Adaptive",arm)):
                    if not path_for(tag,method,rep).exists():
                        subprocess.run([sys.executable,"-X","utf8",__file__,"worker",method,str(rep),tag],check=True)
    else:raise ValueError(stage)
