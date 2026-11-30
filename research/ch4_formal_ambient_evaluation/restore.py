"""Read a retained safe schedule and recover its certified temperature trace."""
import argparse
from hashlib import sha256
import io
import json
import os
from pathlib import Path
import sys
import tarfile

import numpy as np

HERE = Path(__file__).resolve().parent
REG = HERE.parent/"ch4_independent_final/registration"


def read_archive(path):
    with tarfile.open(path,"r:gz") as tar:
        index = json.load(tar.extractfile("index.json"))
        result = {m.name:tar.extractfile(m).read() for m in tar if m.name!="index.json"}
    assert {n:sha256(b).hexdigest() for n,b in result.items()} == index
    return result


def restore(data, row, word, temp):
    sys.path.insert(0,str(Path(os.environ["FAST_SCRATCH"])/"nt/research/m1_transient_thermal_quota_20261126/frozen/p1"))
    import heat
    import model

    key = row["plan"]
    raw = data[f"plans/{key}.json"]
    sc = row["certificate_sha256"]
    cert = data[f"certificates/{sc}.json"]
    assert sha256(raw.strip()).hexdigest()==key and sha256(cert).hexdigest()==sc
    plan = json.loads(raw)
    metrics = json.loads(cert)["metrics"]
    name = plan["case"]
    assert name.endswith(f"_T{temp}")
    model.CFG["instances"][name]=[list(word),1,temp,1]
    p = model.Problem(name)
    actual = heat.evaluate(p,(plan["rows"],{tuple(v) for v in plan["low"]}),cert=True,trace=True)
    events = np.asarray(actual.pop("events"))
    assert actual==metrics
    assert sha256(events.tobytes()).hexdigest()==row["trace_sha256"]
    trace = data.get(f"traces/{key}.npz")
    if trace:
        with np.load(io.BytesIO(trace),allow_pickle=False) as saved:
            assert np.array_equal(events,saved["events"])
    else:
        buffer = io.BytesIO()
        np.savez_compressed(buffer,events=events)
        trace = buffer.getvalue()
    return raw,cert,trace


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("temperature",type=int,choices=(25,35,45))
    p.add_argument("case")
    p.add_argument("arm",choices=("Ch4","Ch3-20","Ch3-60"))
    p.add_argument("repeat",type=int,choices=(1,2,3))
    p.add_argument("destination",type=Path)
    p.add_argument("--step",type=int,default=-1)
    args = p.parse_args()
    case = next(c for c in json.loads((REG/"cases.json").read_bytes())["cases"] if c["id"]==args.case)
    root = HERE/"results"/f"T{args.temperature}"
    rows = json.loads((root/"audit"/f"{args.case}.json").read_bytes())["steps"]
    row = [r for r in rows if r["arm"]==args.arm and r["rep"]==args.repeat][args.step]
    data = read_archive(root/"evidence"/f"{args.case}.tar.gz")
    restored = restore(data,row,case["word"],args.temperature)
    args.destination.mkdir(parents=True,exist_ok=False)
    for n,b in zip(("plan.json","certificate.json","trace.npz"),restored):
        (args.destination/n).write_bytes(b)


if __name__=="__main__":
    main()
