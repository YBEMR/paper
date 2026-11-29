"""Restore one verified plan, continuous certificate and trace from the published index."""
import argparse
import hashlib
import json
import tarfile
import zlib
from pathlib import Path
import numpy as np

def restore(folder,plan,destination):
    index=json.loads((folder/"index.json").read_bytes())
    record=index["plans"][plan]
    wanted={"blocks/"+k for k in record["blocks"]}|{plan+"/plan",plan+"/certificate"}
    parts={}
    for archive in {record["archive"],*[index["blocks"][k] for k in record["blocks"]]}:
        with tarfile.open(folder/archive,"r|") as pack:
            for item in pack:
                if item.name in wanted:
                    parts[item.name]=zlib.decompress(pack.extractfile(item).read())
    schedule=parts[plan+"/plan"]
    certificate=parts[plan+"/certificate"]
    trace=b"".join(parts["blocks/"+k] for k in record["blocks"])
    digest=lambda b:hashlib.sha256(b).hexdigest()
    assert digest(schedule.strip())==plan and digest(schedule)==record["plan_sha"]
    assert digest(certificate)==record["cert_sha"] and digest(trace)==record["trace_sha"]
    array=np.frombuffer(trace,dtype=np.float64).reshape(record["shape"])
    destination.mkdir(parents=True,exist_ok=False)
    (destination/"plan.json").write_bytes(schedule)
    (destination/"certificate.json").write_bytes(certificate)
    np.savez_compressed(destination/"trace.npz",events=array)

if __name__=="__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("case");cli.add_argument("plan");cli.add_argument("destination",type=Path)
    args=cli.parse_args()
    restore(Path(__file__).resolve().parent/"results/physical"/args.case,args.plan,args.destination)

