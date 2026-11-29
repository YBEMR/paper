"""Archive neutral method log receipts and physical witnesses for on-time delivery."""
import argparse
import gzip
import hashlib
import json
import shutil
from pathlib import Path
import numpy as np

HERE=Path(__file__).resolve().parent
def read(p):return json.loads(p.read_bytes())
def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("raw",type=Path)
    raw=p.parse_args().raw
    checks=read(HERE/"config/mix_admission.json")
    batch,=[p.parent for p in raw.glob("preflight-*/admission.json") if read(p)==checks]
    proofs=[]
    for level,methods in checks["checks"].items():
        for method,cell in methods.items():
            root=batch/"admission"/f"A{level}"/"NEUTRAL"/f"r1-{method}"
            dest=HERE/"config/neutral_witnesses"/f"A{level}"/method
            dest.mkdir(parents=True,exist_ok=True)
            for name in ("receipt.json","binding.json","delivery.jsonl","search.jsonl","refine.jsonl","stderr.log"):
                if (root/name).exists():
                    (dest/(name+".gz")).write_bytes(gzip.compress((root/name).read_bytes(),mtime=0))
            witnesses={}
            if cell["first"]:witnesses["first"]=batch/cell["first"]["source"]
            if method=="Proposed":
                log=[json.loads(q) for q in (root/"refine.jsonl").read_bytes().splitlines() if q]
                direct=[r for r in log if r.get("event")=="certificate" and r.get("stage","").endswith("/direct") and r["point"]["status"]=="SAFE"]
                markers=[json.loads(q) for q in (root/"delivery.jsonl").read_bytes().splitlines() if q]
                valid={(r["plan"],r["logged_t"]) for r in markers if r["stream"]=="refine" and r["t"]<=min(cell["receipt"]["bound"],cell["receipt"]["wall"])}
                pick=next(r for r in direct if (r["point"]["plan"],r["t"]) in valid)
                folder=root/pick["stage"]/"evidence"
                witnesses["direct"],=folder.glob("*/"+pick["point"]["plan"])
            for label,source in witnesses.items():
                plan=(source/"plan.json").read_bytes()
                cert=read(source/"certificate.json")
                assert hashlib.sha256(plan.strip()).hexdigest()==cert["plan_sha256"]
                with np.load(source/"trace.npz",allow_pickle=False) as pack:
                    a=pack["events"]; assert a.shape[1]==31 and a[0,0]==0
                    trace_sha=hashlib.sha256(a.tobytes()).hexdigest()
                target=dest/label;target.mkdir(exist_ok=True)
                for f in ("plan.json","certificate.json","trace.npz"):shutil.copyfile(source/f,target/f)
                proofs.append(dict(mix_pct=int(level),method=method,witness=label,plan=cert["plan_sha256"],
                                   trace_sha256=trace_sha,status=cert["metrics"]["status"],energy_J=cert["metrics"]["E_J"]))
    (HERE/"config/neutral_witnesses/index.json").write_text(json.dumps(proofs,indent=2)+"\n",encoding="utf8")
    print("verified neutral witnesses",len(proofs))

if __name__=="__main__":main()
