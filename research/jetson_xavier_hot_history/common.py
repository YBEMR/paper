"""Frozen inputs, event plans and positive affine periodic replay."""
import csv
from dataclasses import dataclass
import gzip
from hashlib import sha1, sha256
import json
from pathlib import Path
import sys

import numpy as np

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parent / "jetson_xavier_reference_model"
sys.path.insert(0, str(SOURCE))

import xavier_campaign as C
from xavier_runtime import E, LIMIT, TEMP, TICK, Physics, background, classify, jobs, ledger, map_jobs, schedule, verify

HIGH = (1,195,0)
LOW = (0,226,20)
OLD = "63548b0ca133dbe5550b4eb6430548ec5f173c7f"
BLOBS = {
    "XAVIER_STUDY.json":"88a38a94458cb938668bf837e54b3633dc967bed",
    "five_family_models.json":"3be83a296b588aec421f3f6aa6cf208aea44b7bf",
    "xavier_campaign.py":"d6989ff09f0d153c938bc410b78c0a1bcd7df540",
    "xavier_frequency.py":"863b3fb08758c04af475552c3c980ad5b1da1bb1",
    "xavier_long_conditions.json":"9d1aeb5e2703c81adb758dc03463bda533cfa825",
    "xavier_long_replay.py":"b2398a5f6cebc9d063c67bece07789f277b4345b",
    "xavier_preflight.json":"72223ea735165e01b15f83fedb161b1805ff2b5c",
    "xavier_runtime.py":"3a5d1336ca844f0b0a48d52d07cff66b6ef591d6",
    "xavier_trials_summary.csv":"faa1620c12a6ccc3457accb39d13d6db199186e8",
}


def read(name, folder=HERE):
    path = folder / name
    if name.endswith(".gz"):
        with gzip.open(path, "rt", encoding="utf-8") as src:
            return json.load(src)
    return json.loads(path.read_text(encoding="utf-8"))


def write(name, value):
    compact = name.endswith(".gz")
    payload = json.dumps(value, ensure_ascii=False, allow_nan=False,
                         indent=None if compact else 2, separators=(",",":") if compact else None,
                         default=lambda x:x.item())+"\n"
    if compact:
        (HERE/name).write_bytes(gzip.compress(payload.encode("utf-8"),mtime=0))
    else:
        (HERE/name).write_text(payload,encoding="utf-8",newline="\n")


def table(name, rows):
    with (HERE/name).open("w",encoding="utf-8",newline="") as out:
        writer = csv.DictWriter(out,fieldnames=list(dict.fromkeys(k for r in rows for k in r)),
                                lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def inputs():
    hashes = {}
    for name, sha in BLOBS.items():
        raw = (SOURCE/name).read_bytes()
        # Git canonical bytes allow a checkout with core.autocrlf enabled.
        canonical = raw.replace(b"\r\n",b"\n")
        blob = sha1(f"blob {len(canonical)}\x00".encode()+canonical).hexdigest()
        assert blob == sha, (name, blob)
        hashes[name] = sha256(canonical).hexdigest()
    scope, source = C.binding()
    menus = {n:C.menus(n,scope["synthesize"]) for n in (C.LIGHT,C.HEAVY)}
    old = read("xavier_preflight.json", SOURCE)
    assert source == {k: v | {"executed_functions":tuple(v["executed_functions"])}
                      for k,v in old["sources"].items()}
    for n, menu in menus.items():
        assert len(menu) == 20
        assert [a.key for a in menu] == [tuple(a["action"]) for a in old["menus"][str(n)]]
        np.testing.assert_allclose([a.score_j for a in menu],
                                   [a["reference_J"] for a in old["menus"][str(n)]],atol=1e-12,rtol=0)
    return scope,menus,read("five_family_models.json",SOURCE)["main"],hashes


@dataclass
class Plan:
    recipe: tuple
    job: object
    who: np.ndarray
    clocks: np.ndarray
    initial: int
    timing: tuple
    slack: int
    events: tuple | None
    digest: str


def make(windows,recipe,initial,clock_runs=None):
    job=jobs(windows)
    who,clocks=map_jobs(job,windows,recipe)
    if clock_runs is not None:
        clocks[who==0]=np.concatenate([np.repeat(f,n) for f,n in clock_runs])
    timing=schedule(job,who,clocks,initial)
    slack,legal=verify(job,timing,who,clocks,initial)
    events=ledger(job,timing,who,clocks,initial) if legal else None
    data=[job.release,job.kind,who,clocks,*timing[:3],np.array([initial,timing[3],job.horizon])]
    digest=sha256(b"".join(np.asarray(a,dtype="<i8").tobytes() for a in data)).hexdigest()
    return Plan(recipe,job,who,clocks,initial,timing,slack,events,digest)


def numeric(physics, plan, x):
    if plan.events is None:
        return {"status":"deadline" if plan.slack<0 else "cross_cycle_pending",
                "slack_ms":plan.slack*TICK*1000}
    result=physics.walk(plan.events,x)
    ticks,w,_=plan.events
    ref=float(np.diff(ticks)@w.sum(axis=1)*TICK+plan.job.horizon*TICK*E["external_W"])
    full=float(result[3]+plan.job.horizon*TICK*E["external_W"])
    assert result[4]<1e-7
    return {"status":classify(result[1],result[2]),"reference_J":ref,
            "temperature_J":full-ref,"energy_J":full,"hot_lo_C":float(max(result[1][:5])),
            "hot_hi_C":float(max(result[2][:5])),"TTP_hi_C":float(result[2][6]),
            "slack_ms":plan.slack*TICK*1000,"switches":int(np.sum(plan.timing[2][:,0]>=0))}


class Cycle:
    def __init__(self,physics,plan):
        assert plan.events is not None
        self.physics,self.plan=physics,plan
        zero=self.walk(np.zeros(8))
        response=[self.walk(v) for v in np.eye(8)]
        self.op=np.eye(10)
        self.op[:8,:8]=np.column_stack([r[0]-zero[0] for r in response])
        self.op[:8,9]=zero[0]
        self.op[8,:8]=[r[3]-zero[3] for r in response]
        self.op[8,9]=zero[3]+plan.job.horizon*TICK*E["external_W"]
        assert self.op[:8,:8].min()>-1e-9
        assert np.max(abs(np.linalg.eigvals(self.op[:8,:8])))<1
        independent=self.walk(np.linspace(1.,8.,8))
        unit=self.op@np.r_[np.linspace(1.,8.,8),0.,1.]
        np.testing.assert_allclose(unit[:8],independent[0],atol=3e-9,rtol=0)
        assert abs(unit[8]-independent[3]-plan.job.horizon*TICK*E["external_W"])<3e-9

    def walk(self,x):
        return self.physics.walk(self.plan.events,x)

    def at(self,x,n):
        return np.linalg.matrix_power(self.op,n) @ np.r_[x,0.,1.]

    def periodic(self):
        assert self.plan.initial==self.plan.timing[3]
        fixed=np.linalg.solve(np.eye(8)-self.op[:8,:8],self.op[:8,9])
        np.testing.assert_allclose(self.walk(fixed)[0],fixed,atol=2e-8,rtol=0)
        return fixed,numeric(self.physics,self.plan,fixed)


def cycles(physics,first,steady,x,limit=600):
    """Certify each complete block, starting with the real incoming clock."""
    assert first.timing[3]==steady.initial and steady.timing[3]==steady.initial
    a,b=Cycle(physics,first),Cycle(physics,steady)
    after=a.at(x,1)
    powers=np.r_[x,0.,1.]
    history=[]
    for i in range(1,limit+1):
        cycle=a if i==1 else b
        lohi=cycle.walk(powers[:8])
        metadata={"period":i,"status":classify(lohi[1],lohi[2]),"low_C":lohi[1].tolist(),
                  "high_C":lohi[2].tolist()}
        powers=cycle.op@powers
        np.testing.assert_allclose(powers[:8],lohi[0],atol=2e-8,rtol=0)
        metadata.update(end_C=(powers[:8]+TEMP).tolist(),system_J=float(powers[8]))
        history.append(metadata)
    fixed,cert=b.periodic()
    assert np.allclose(history[0]["end_C"],after[:8]+TEMP,atol=1e-10,rtol=0)
    return history,{"state_C":(fixed+TEMP).tolist(),**cert}
