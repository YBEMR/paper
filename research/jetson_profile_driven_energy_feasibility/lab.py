"""Frozen physical inputs and isolated configurable electrical event binding."""
import csv
import gzip
import io
import json
from contextlib import contextmanager
from functools import lru_cache
from hashlib import sha256
from pathlib import Path
import sys

import numpy as np
from scipy.optimize import linprog

HERE=Path(__file__).resolve().parent
MX=HERE.parent/"jetson_mixed_frequency_capacity"
sys.path.insert(1,str(MX))
import base as M

R,C,H=M.R,M.C,M.H
SPEC=json.loads((HERE/"REGISTRATION.json").read_text(encoding="utf-8-sig"))
E0=R.E.copy()
TEMPS=SPEC["diagnostics"]["temperature_C"]
NODES=C.NODES
LIMITS=R.LIMIT[NODES]
MODEL=SPEC["cases"]["model"]
TICK_MS=R.TICK*1000
PROFILE_NAMES=tuple(SPEC["profiles"])


def read(name):
    return H.read(name,HERE)


def write(name,value):
    dest=HERE/name
    raw=json.dumps(value,ensure_ascii=False,indent=None if name.endswith(".gz") else 2,
                   allow_nan=False,default=lambda x:x.item(),separators=(",",":") if name.endswith(".gz") else None)+"\n"
    if name.endswith(".gz"):
        dest.write_bytes(gzip.compress(raw.encode(),mtime=0))
    else:
        dest.write_text(raw,encoding="utf-8",newline="\n")


def csvwrite(name,rows):
    cols=list(dict.fromkeys(k for row in rows for k in row))
    with io.StringIO(newline="") as out:
        writer=csv.DictWriter(out,cols,lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
        raw=out.getvalue().encode("utf-8")
    path=HERE/name
    path.write_bytes(gzip.compress(raw,mtime=0) if name.endswith(".gz") else raw)


def csvread(name):
    file=HERE/name
    opener=gzip.open if name.endswith(".gz") else open
    with opener(file,"rt",encoding="utf-8-sig",newline="") as src:
        return list(csv.DictReader(src))


def ticks(value):
    return np.ceil(np.asarray(value)/TICK_MS-1e-9).astype(np.int64)


def profile(name,pert=None):
    src=SPEC["profiles"][name]
    perturb=pert or {}
    e=E0 | {"classes":src["tasks"],"gpu_ms_at_1377":src["gpu_ms"],"dla0_ms_fixed":src["dla_ms"]}
    modes=np.outer(e["gpu_ms_at_1377"],e["gpu_MHz"][-1]/np.array(e["gpu_MHz"]))
    gpu=ticks(modes)+perturb.get("gpu_delay_ticks",0)
    dla=ticks(e["dla0_ms_fixed"])+perturb.get("dla_delay_ticks",0)
    contention=perturb.get("contention_upper_scale",1)
    gpu=np.ceil(gpu*contention-1e-10).astype(np.int64)
    dla=np.ceil(dla*contention-1e-10).astype(np.int64)
    e["gpu_increment_W"]=(np.array(e["gpu_increment_W"])*perturb.get("power_scale",1)).tolist()
    e["dla0_increment_W"]*=perturb.get("power_scale",1)
    e["gpu_active_beta_W_K"]=(np.array(e["gpu_active_beta_W_K"])*perturb.get("beta_scale",1)).tolist()
    switch=int(ticks(e["gpu_switch_ms"]))+perturb.get("switch_delay_ticks",0)
    return {"E":e,"CPU_PRE":ticks(e["cpu_pre_ms"]),"CPU_POST":ticks(e["cpu_post_ms"]),"GPU":gpu,
            "DLA":dla,"GPU_IDLE":np.array(e["gpu_idle_W"]),"GPU_ACTIVE":np.array(e["gpu_increment_W"]),
            "SWITCH":switch,"SWITCH_J":switch*R.TICK*e["gpu_switch_increment_W"]}


@contextmanager
def bind(profile_name,pert=None):
    new=profile(profile_name,pert)
    previous={k:getattr(R,k) for k in new}
    try:
        for key,value in new.items():
            setattr(R,key,value)
        yield
    finally:
        for key,value in previous.items():
            setattr(R,key,value)


@lru_cache(maxsize=1)
def physical_inputs():
    _,h,hashes=M.frozen()
    payloads=H.read("five_family_models.json",folder=H.SOURCE)["main"]
    return payloads,h,hashes


def physics(name=MODEL):
    payloads,_,_=physical_inputs()
    return R.Physics(payloads[name])


def history(model,label):
    _,h,_=physical_inputs()
    row=h[model][label]
    assert row["admitted"] and row["drained"]
    return np.array(row["temperature_C"])-R.TEMP,row["clock"]


def capacity(name):
    s=profile(name)
    gp=s["GPU"][:,1]*R.TICK
    dl=s["DLA"]*R.TICK
    var=np.array([[gp[0],0,gp[1],0],[0,dl[0],0,dl[1]],
                  np.repeat(s["CPU_PRE"]*R.TICK,2),np.repeat(s["CPU_POST"]*R.TICK,2)])
    out=linprog(-np.ones(4),A_ub=var,b_ub=np.ones(4),A_eq=[[1,1,-1,-1]],b_eq=[0],
                method="highs")
    assert out.success
    return -float(out.fun)


def cases():
    rates=SPEC["cases"]["base_rates"]
    historic=SPEC["cases"]["history"]
    caps={name:capacity(name) for name in PROFILE_NAMES}
    return [{"id":f"{name}-{symbol}","profile":name,"stage":symbol,"source_rate":base,
             "rate":2*round((base*caps[name]/caps["P0"])/2),
             "history":hist,"seconds":SPEC["cases"]["anchor_horizon_s"],
             "profile_compute_upper_rps":caps[name]} for name in PROFILE_NAMES
            for symbol,base,hist in zip(("L","M","H","N"),rates,historic)]


@lru_cache(maxsize=60)
def job_for(rate):
    return R.jobs([(rate//2,rate//2)])


def mapping(rate,q):
    job=job_for(rate)
    who,_=R.map_jobs(job,[(rate//2,rate//2)],[(0,*q)])
    return job,who


def construct(rate,q,code,initial=None):
    j,who=mapping(rate,q)
    clocks=np.zeros(len(who),dtype=np.int64)
    individual=M.expand(code) if code else np.array([],dtype=np.int64)
    assert len(individual)==(who==0).sum()
    clocks[who==0]=individual
    f=int(individual[-1]) if len(individual) else 1
    initial=f if initial is None else initial
    timing=R.schedule(j,who,clocks,initial)
    late=int(np.min(j.release+R.DEADLINE-timing[1][:,2]))
    if late<0 or np.max(timing[1][:,2])>j.horizon:
        return None
    assert R.verify(j,timing,who,clocks,initial)==(late,True)
    ledger=R.ledger(j,timing,who,clocks,initial)
    digest=M.recipe_hash((j.release,j.kind,who,clocks,*timing[:3],
                          [initial,timing[3],j.horizon]))
    return H.Plan(((0,*q),),j,who,clocks,initial,timing,late,ledger,digest)


def case_release_hash(rate):
    j=job_for(rate)
    return M.recipe_hash((j.release,j.kind))
