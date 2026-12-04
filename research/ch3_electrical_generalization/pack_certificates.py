"""Seal a compact native evidence record from a previously completed artifact."""

import argparse
import base64
import gzip
import hashlib
import json
from pathlib import Path


def run(args):
    root = args.artifact
    members = []
    examples = {}
    for name in ("witnesses","certificates"):
        for cert in sorted((root/name).rglob("certificate.json")):
            folder = cert.parent
            plan = folder/"plan.json"
            trace = folder/"trace.npz"
            assert plan.is_file() and trace.is_file()
            native = json.loads(cert.read_bytes())
            key = hashlib.sha256(plan.read_bytes().strip()).hexdigest()
            assert native["plan_sha256"]==key==folder.name
            record = dict(path=folder.relative_to(root).as_posix(),certificate=native,
                          plan_sha256=hashlib.sha256(plan.read_bytes()).hexdigest(),
                          certificate_sha256=hashlib.sha256(cert.read_bytes()).hexdigest(),
                          trace_sha256=hashlib.sha256(trace.read_bytes()).hexdigest())
            status = native["metrics"]["status"]
            if status in {"SAFE","HOT"} and status not in examples:
                examples[status] = record["path"]
                record["plan"] = json.loads(plan.read_bytes())
            members.append(record)
    receipts = {p.parent.relative_to(root).as_posix():json.loads(p.read_bytes())
                for p in sorted((root/"formal").rglob("receipt.json"))}
    optimization = {}
    for packet in sorted((root/"formal").rglob("metric_events.json.gz")):
        detail = json.loads(gzip.decompress(packet.read_bytes()))
        pairs = detail["optimization_pairs"]
        if pairs:
            optimization[packet.parent.relative_to(root).as_posix()] = pairs
    metadata = {}
    for filename in ("admission.json","runtime_account.json","pair_account.json","preparation/kernels.json"):
        path = root/filename
        if path.is_file():
            metadata[filename] = json.loads(path.read_bytes())
    out = dict(model=args.model,receipts=receipts,examples=examples,members=members,
               optimization=optimization,metadata=metadata)
    packed = gzip.compress(json.dumps(out,separators=(",",":"),sort_keys=True,allow_nan=False).encode(),mtime=0)
    data = base64.b64encode(packed).decode()
    # Bounded lines keep the packaged evidence accessible in a decoded hosted job log.
    print("EVIDENCE_INFO",len(packed),hashlib.sha256(packed).hexdigest(),len(members),len(receipts))
    for index,offset in enumerate(range(0,len(data),12000)):
        print(f"EVIDENCE_DATA {index} {data[offset:offset+12000]}")


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--artifact",type=Path,required=True)
    parser.add_argument("--model",required=True)
    run(parser.parse_args())
