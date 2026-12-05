"""Interfaces to the frozen Xavier model, timing pipeline and event certificates."""
from dataclasses import dataclass
from hashlib import sha256
import csv
import gzip
import json
from pathlib import Path
import sys

import numpy as np

HERE = Path(__file__).resolve().parent
PRIOR = HERE.parent / "jetson_sustainable_service_feasibility"
sys.path.insert(1, str(PRIOR))
import core as C
import xavier_frequency as frequency

R, H = C.R, C.H
REG = json.loads((HERE/"REGISTRATION.json").read_text(encoding="utf-8-sig"))
NODES = C.NODES
MODELS = REG["models"]
CAPS = (2,4,8,None)


def write(name, value):
    raw = json.dumps(value, ensure_ascii=False, allow_nan=False, default=lambda x:x.item(),
                     indent=None if name.endswith(".gz") else 2) + "\n"
    destination = HERE/name
    if name.endswith(".gz"):
        destination.write_bytes(gzip.compress(raw.encode("utf-8"),mtime=0))
    else:
        destination.write_text(raw,encoding="utf-8",newline="\n")


def read(name):
    return H.read(name,HERE)


def table(name, rows):
    keys = list(dict.fromkeys(k for row in rows for k in row))
    with (HERE/name).open("w",encoding="utf-8",newline="") as out:
        writer = csv.DictWriter(out,fieldnames=keys,lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def frozen():
    p,h,hashes = C.frozen()
    files = ["core.py","capacity.py","anchors.py","capacity.json","verification.json"]
    known = {item.split("  ")[1]:item.split("  ")[0] for item in
             (PRIOR/"SHA256SUMS.txt").read_text(encoding="ascii").splitlines()}
    for name in files:
        assert sha256((PRIOR/name).read_bytes()).hexdigest()==known[name],name
    assert R.DEADLINE == 350 and R.W == 10000 and R.SWITCH == 5
    assert tuple(R.E["gpu_MHz"]) == (900,1377) and abs(R.SWITCH_J-.000375)<1e-12
    power = {}
    for m in MODELS:
        assert np.all(R.LIMIT[NODES] == 80) and R.TEMP==35
        assert p[m].dc[0].min()>=-1e-12 and p[m].beta.min()>=0
        power[m]=p[m]
    return power,h,hashes | {f"previous/{name}":known[name] for name in files}


def demand(rate):
    assert rate%2 == 0
    return rate//2,rate//2


def switch_count(clocks,initial):
    return int(np.count_nonzero(np.diff(np.r_[initial,clocks])))


def recipe_hash(arrays):
    return sha256(b"".join(np.asarray(a,dtype="<i8").tobytes() for a in arrays)).hexdigest()


def build(rate, quotas, gpu_routes, initial=None, *, verify_all=True):
    """Regenerate the entire CPU/GPU/DLA schedule across all windows."""
    windows = [demand(rate)]*len(quotas)
    job = R.jobs(windows)
    recipe = tuple((0,*q) for q in quotas)
    who, clocks = R.map_jobs(job,windows,recipe)
    route = np.concatenate([np.asarray(a,dtype=np.int64) for a in gpu_routes])
    assert len(route)==int((who==0).sum()) and len(route)>0
    clocks[who==0]=route
    clock_in = int(route[-1]) if initial is None else initial
    timing = R.schedule(job,who,clocks,clock_in)
    slack = int(np.min(job.release+R.DEADLINE-timing[1][:,2]))
    drained = int(timing[1][:,2].max())<=job.horizon
    if not drained or slack<0:
        return None
    if verify_all:
        assert R.verify(job,timing,who,clocks,clock_in)==(slack,True)
    events = R.ledger(job,timing,who,clocks,clock_in)
    identity = recipe_hash((job.release,job.kind,who,clocks,*timing[:3],
                            [clock_in,timing[3],job.horizon]))
    return H.Plan(recipe,job,who,clocks,clock_in,timing,slack,events,identity)


def runs(route):
    if len(route)==0:
        return []
    steps = np.r_[0,np.flatnonzero(np.diff(route))+1,len(route)]
    return [(int(route[a]),int(b-a)) for a,b in zip(steps,steps[1:])]


def expand(code):
    return np.concatenate([np.repeat(f,n) for f,n in code])


def ref_j(plan):
    t,q,_ = plan.events
    return float(np.diff(t)@q.sum(axis=1)*R.TICK + plan.job.horizon*R.TICK*R.E["external_W"])


def route_counts(plan):
    gpu = plan.who==0
    choices = np.where(gpu,plan.clocks,2)
    return np.bincount(plan.job.kind*3+choices,minlength=6)


@dataclass
class Period:
    cycle: object
    steady: np.ndarray
    full_J: float
    rho: float

    @property
    def plan(self):
        return self.cycle.plan


def period(physics, plan):
    c = C.Cycle(physics,plan)
    horizon = plan.job.horizon*R.TICK
    c.op[8,9] += (horizon-1)*R.E["external_W"]
    a = c.op[:8,:8]
    rho = float(max(abs(np.linalg.eigvals(a))))
    fixed = np.linalg.solve(np.eye(8)-a,c.op[:8,9])
    assert np.min(fixed)>=0
    return Period(c,fixed,float((c.op@np.r_[fixed,0.,1.])[8]),rho)


def ongoing(physics,p):
    t,q,k=p.events
    horizon=p.job.horizon*R.TICK
    w=np.diff(t)*R.TICK
    occ=np.bincount(k,weights=w,minlength=3)
    mean=w@q/horizon
    idle=(physics.dc[0]@C.BASE)[1]
    mean[1]+=physics.beta@occ*idle/horizon
    return float(np.max((physics.dc[0]@mean)[NODES]+R.TEMP))


def cert(item,x=None):
    start = item.steady if x is None else x
    ending,lo,hi,heat,balance,_,_ = item.cycle.walk(start)
    horizon = item.plan.job.horizon*R.TICK
    energy = heat+horizon*R.E["external_W"]
    assert balance<=1e-7
    approx = item.cycle.at(start,1)
    np.testing.assert_allclose(np.r_[ending,energy],approx[:9],atol=1e-7,rtol=0)
    if x is None:
        np.testing.assert_allclose(ending,start,atol=2e-8,rtol=0)
    return {"status":R.classify(lo,hi),"lo_C":lo.tolist(),"hi_C":hi.tolist(),
            "peak_lo_C":float(max(lo[NODES])),"peak_hi_C":float(max(hi[NODES])),
            "full_J":energy,"balance_J":balance,"end_C":(ending+R.TEMP).tolist()}


def pin_threads():
    return time.thread_time()

def gpu_kernel_floor(physics, seconds):
    """Lower envelope of the passive periodic impulse response at the GPU."""
    rates = physics.mode[0]
    amplitudes = (physics.vectors[0,1,:,None] * physics.inverse[0] /
                  (-np.expm1(-rates*seconds))[:,None] / physics.net.c[None,:])
    when = np.linspace(0,seconds,257)
    modal = np.exp(-when[:,None]*rates[None,:])[:,:,None]*amplitudes[None,:,:]
    floor = np.maximum(0,np.minimum(modal[:-1],modal[1:]).sum(axis=1).min(axis=0)-1e-10)
    # Independent matrix exponential and positive DC kernel checks.
    from scipy.linalg import expm
    operator = -physics.net.k / physics.net.c[:,None]
    start = np.linalg.solve(np.eye(8)-expm(operator*seconds),np.diag(1/physics.net.c))
    for t in np.linspace(0,seconds,31):
        exact = (expm(operator*t)@start)[1]
        assert np.all(floor<=exact+1e-10)
    assert np.all(floor*seconds<=physics.dc[0,1]+1e-9)
    return floor

def per_second_switches(plan):
    starts = plan.timing[2][:,0]
    starts = starts[starts>=0]
    return np.bincount(starts//R.W,minlength=plan.job.horizon//R.W).tolist()
