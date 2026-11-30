"""Restore an archived schedule with the original request factory bound to its frozen CSV."""
import argparse
from hashlib import sha256
import importlib.util
import io
import json
import os
from pathlib import Path
import sys

import numpy as np

from registered import HERE, REG, REGISTRATION, parse
from deadline_adapter import source_variant

spec = importlib.util.spec_from_file_location("ambient_restore",HERE.parent/"ch4_formal_ambient_evaluation/restore.py")
prior = importlib.util.module_from_spec(spec)
spec.loader.exec_module(prior)
read_archive = prior.read_archive


def restore(data, row, obj):
    frozen = Path(os.environ["FAST_SCRATCH"])/"nt/research/m1_transient_thermal_quota_20261126/frozen/p1"
    if str(frozen) not in sys.path:
        sys.path.insert(0,str(frozen))
    import heat
    import model

    key, sc = row["plan"], row["certificate_sha256"]
    raw, cert = data[f"plans/{key}.json"], data[f"certificates/{sc}.json"]
    assert sha256(raw.strip()).hexdigest()==key and sha256(cert).hexdigest()==sc
    plan = json.loads(raw)
    name = plan["case"]
    assert name==obj["case"]
    source = (REG/"inputs"/obj["input"]).read_bytes()
    assert sha256(source).hexdigest()==obj["input_sha256"]
    requests = parse(source,obj["deadline_ms"])
    assert len(plan["rows"])==3*len(requests)==3*obj["requests"]
    native = model.Problem.__init__
    entries = model.CFG["instances"]
    old = entries.get(name)
    def input_for(case):
        assert case==name
        return [r.copy() for r in requests]
    model.Problem.__init__=source_variant(native,[("seconds*10000+3010","seconds*10000+tail_ticks",1)],
        dict(requests=input_for,tail_ticks=obj["tail_ms"]*10),[])
    entries[name]=[list(obj["word"]),1,35,1]
    try:
        p=model.Problem(name)
        assert p.req==requests and p.ta==35 and p.horizon==obj["horizon_ticks"]
        actual=heat.evaluate(p,(plan["rows"],{tuple(v) for v in plan["low"]}),cert=True,trace=True)
    finally:
        model.Problem.__init__=native
        if old is None:
            entries.pop(name)
        else:
            entries[name]=old
    events=np.asarray(actual.pop("events"))
    assert actual==json.loads(cert)["metrics"]
    assert sha256(events.tobytes()).hexdigest()==row["trace_sha256"]
    trace=data.get(f"traces/{key}.npz")
    if trace:
        with np.load(io.BytesIO(trace),allow_pickle=False) as saved:
            assert np.array_equal(events,saved["events"])
    else:
        buffer=io.BytesIO()
        np.savez_compressed(buffer,events=events)
        trace=buffer.getvalue()
    return raw,cert,trace


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("deadline",type=int,choices=(200,300,400))
    p.add_argument("case")
    p.add_argument("arm",choices=("Ch4","Ch3-20","Ch3-60"))
    p.add_argument("repeat",type=int,choices=(1,2,3))
    p.add_argument("destination",type=Path)
    p.add_argument("--step",type=int,default=-1)
    opt = p.parse_args()
    obj = REGISTRATION[opt.case,opt.deadline]
    root = HERE/"results"/f"D{opt.deadline}"
    rows = json.loads((root/"audit"/f"{opt.case}.json").read_bytes())["steps"]
    row = [r for r in rows if r["arm"]==opt.arm and r["rep"]==opt.repeat][opt.step]
    restored=restore(read_archive(root/"evidence"/f"{opt.case}.tar.gz"),row,obj)
    opt.destination.mkdir(parents=True,exist_ok=False)
    for n,b in zip(("plan.json","certificate.json","trace.npz"),restored):
        (opt.destination/n).write_bytes(b)


if __name__=="__main__":
    main()
