"""Shared frozen runtime; one electrical profile per interpreter."""
import gzip
import json
import os
import sys
from pathlib import Path

HERE=Path(__file__).resolve().parent
PROJECT=Path(os.environ.get("X1_PROJECT", HERE.parent))
ARCHIVE=Path(os.environ.get("X1_ARCHIVE",PROJECT))
COMP=Path(os.environ.get("X1_COMPREHENSIVE", HERE.parent/"comprehensive"))
CFG=json.loads((HERE/"design.json").read_bytes())
sys.path.insert(0,str(PROJECT/"four_task_tight"))
import four
import evaluate
from four import formal,x,px,np
from functools import lru_cache

def read(path):
    return json.loads(gzip.decompress(path.read_bytes()))

def write(path,data):
    path.parent.mkdir(parents=True,exist_ok=True)
    raw=json.dumps(data,default=x.cm.serial,separators=(",",":"),allow_nan=False).encode()
    tmp=path.with_suffix(".tmp")
    tmp.write_bytes(gzip.compress(raw,mtime=0))
    tmp.replace(path)

def source(case):
    # Registered hash-verified bounded records take precedence for two-scene X1.
    import csv
    for row in csv.DictReader((COMP/"registered.csv").open(encoding="utf8")):
        if row["case"]==case and row["arm"]=="Proposed":
            return ARCHIVE/row["source"]
    return ARCHIVE/"multiscene/results"/(case+".json.gz")

def setup(c):
    if len(c["counts"][0])==2:
        return formal.setup(c)
    assert c["profile"] in four.CFG["dla_activity_multiplier"] and c["plant"]==four.CFG["plant"] and c["entry_clock"]=="history_pair"
    ref,entry,ini,h=x.plant_entry(c)
    if c["history_period"] is None:
        entry=np.asarray(x.cm.old["pair"])
        ini=ref.idle(entry)
        h=dict(safe=35+max(ini[px.obs])<80,entry_peak=35+max(ini[px.obs]))
    plant=four.activate(c["profile"])
    x.cm.matrices=px.matrices=plant.mat
    evaluate.average=four.average
    j,H=four.workload(c["counts"],c["scene_s"],10*c["deadline_ms"],10*c["tail_ms"])
    return plant,entry,ini,h,j,H

def at_limit(model,L,ini,limit):
    v,tr=x.cm.evaluate(model,L,ini)
    if limit!=80:
        if v["peak"]>limit+1e-8:
            v["safe"]=False
        elif v["upper"]<=limit-1e-7:
            v["safe"]=True
        else:
            tt,P=L[:2]
            blocks=[(int(dt),tuple(z[:8]),tuple(z[8:])) for dt,z in zip(np.diff(tt),P)]
            fine=px.eval_plan(model,blocks,ini,limit)
            assert abs(fine["J"]-v["J"])<1e-7
            v.update(safe=fine["safe"],peak=fine["peak_samples"],upper=fine["upper"],unc=fine["unc"])
    return v,tr

def history_safe(c,h,limit,plant,entry):
    if limit==80:
        return h["safe"]
    if not c["history_period"]:
        return h["entry_peak"]<=limit-1e-7
    if h["peak"]>limit+1e-8:
        return False
    if h["upper"]<=limit-1e-7:
        return True
    # Rebuild the last, hottest cycle from the inherited monotonically warming history.
    period=c["history_period"]
    j=np.asarray(x.cm.old["history_jobs"])
    p=np.zeros((len(j),3),dtype=np.int64)
    for i,u,f,s,e,*_ in x.cm.old["history_plan"]:
        p[i]=[f,s,e]
    L=x.cm.ledger(j,p,period,entry)
    transition=np.eye(9)
    for dt,z in zip(np.diff(L[0]),L[1]):
        transition=plant.mat(c["plant"],tuple(z[:8]),tuple(z[8:]),int(dt))[0][:9,:9]@transition
    last=np.linalg.matrix_power(transition,6000000//period-1)@np.r_[plant.idle(entry),1.]
    return at_limit(c["plant"],L,last[:8],limit)[0]["safe"]
