"""Trace the 18 archived controlled panels to exact physical inputs or run missing ones."""
import gzip
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from pathlib import Path
import subprocess
from study import HERE, PROJECT, condition, table, references

ROWS=table("synthesis/controlled.csv")


def config(row):
    base=row["case"]
    source="PHHI" if base in ("size2","size8","mix60","mix100") else base
    c=condition(source)
    return dict(c,id=base,counts=json.loads(row["counts"]),scene_s=int(row["scene_s"]),
                history_period=int(row["history_period"]) if row["history_period"] else None,
                ambient_C=float(row["ambient_C"]),limit_C=float(row["limit_C"]))


def signature(c):
    return (tuple(map(tuple,c["counts"])),c["deadline_ms"],c["tail_ms"],c["scene_s"],c["plant"],c.get("profile"),
            c["entry_clock"],c["history_period"],c.get("ambient_C",35),c.get("limit_C",80))


@lru_cache(None)
def registry():
    return {signature(condition(tag)):tag for tag in references()}


def target(name,arm):
    return HERE/"controls"/(name+"_"+arm+".json.gz")


def one(row,arm):
    import numpy as np
    from scipy.linalg import expm
    c=config(row)
    from synthesis.worker import algorithm,formal,x
    v=algorithm.solve_one(c,map_rule=arm)
    # Four-class and multiscene rows have an exact same-input registry reference.
    assert len(c["counts"])==2 and len(c["counts"][0])==2
    plant,entry,_,_,j,H=formal.setup(c)
    assert x.schedule_hash(j)==row["jobs_hash"]
    win=v["winner"]
    d=dict(run=row["run"],case=c,arm=arm,status=v["status"],winner=win,jobs_hash=row["jobs_hash"])
    if win:
        cert=v["certificate"];plan=np.asarray(v["plan"]);ini=np.asarray(v["initial_rise_K"])
        assert np.array_equal(entry,v["entry"]) and x.schedule_hash(plan)==win and v["jobs_hash"]==row["jobs_hash"]
        x.cm.validate(j,plan,H,entry)
        L=x.cm.ledger(j,plan,H,entry)
        delta=c["ambient_C"]-35
        z=np.r_[ini-delta,1.,0.]
        @lru_cache(None)
        def transform(dt,p,b):
            b=np.asarray(b)*plant.beta
            pa=np.asarray(p)+delta*b
            M=np.zeros((10,10))
            M[:8,:8]=(-plant.K+np.diag(b))/plant.C[:,None]
            M[:8,8]=pa/plant.C;M[9,:8]=b;M[9,8]=pa.sum()+.3
            return expm(M*dt/10000)
        for dt,power in zip(np.diff(L[0]),L[1]):
            z=transform(int(dt),tuple(power[:8]),tuple(power[8:]))@z
        err=abs(float(z[9])-cert["J"])
        assert err<1e-6 and cert["safe"] and cert["upper"]<=c["limit_C"]+1e-7
        d.update(J=cert["J"],peak_C=cert["peak"],upper_C=cert["upper"],independent_error_J=err,
                 certificate=cert,plan=plan.tolist(),search=v["search"])
    else:d["diagnosis"]=v["diagnosis"]
    dest=target(row["run"],arm);dest.parent.mkdir(exist_ok=True)
    dest.write_bytes(gzip.compress(json.dumps(d,default=x.cm.serial,separators=(",",":"),allow_nan=False).encode(),mtime=0))
    print(row["run"],arm,d["status"],d.get("J"),flush=True)


if __name__=="__main__":
    arm=sys.argv[1]
    if len(sys.argv)>2:
        one(next(r for r in ROWS if r["run"]==sys.argv[2]),arm)
    else:
        names=[r["run"] for r in ROWS if signature(config(r)) not in registry() and not target(r["run"],arm).exists()]
        with ThreadPoolExecutor(3) as pool:
            list(pool.map(lambda n:subprocess.run([sys.executable,"-X","utf8",__file__,arm,n],check=True),names))
