"""Copy the three admitted real schedules used for neutral physical regression."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import numpy as np

HERE = Path(__file__).resolve().parent


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("raw_root",type=Path)
    raw = parser.parse_args().raw_root
    receipt = json.loads((HERE/"config/load_admission.json").read_bytes())
    gate = json.loads((HERE/"config/load_physics.json").read_bytes())
    matches = [p.parent for p in raw.glob("preflight-*/admission.json")
               if json.loads(p.read_bytes()) == receipt]
    assert len(matches) == 1
    for level, data in gate["levels"].items():
        src = matches[0]/receipt["checks"][level]["Proposed"]["first"]["source"]
        plan = (src/"plan.json").read_bytes()
        cert = json.loads((src/"certificate.json").read_bytes())
        assert hashlib.sha256(plan.strip()).hexdigest() == cert["plan_sha256"] == data["plan"]
        with np.load(src/"trace.npz", allow_pickle=False) as bundle:
            trace = bundle["events"]
            assert hashlib.sha256(trace.tobytes()).hexdigest()==data["trace_sha256"]
        assert abs(cert["metrics"]["E_J"]-data["energy"]) < 1e-10
        dest = HERE/"config/neutral_witnesses"/("L"+level)
        dest.mkdir(parents=True, exist_ok=True)
        for name in ("plan.json","certificate.json","trace.npz"):
            shutil.copyfile(src/name,dest/name)
    print("Recovered neutral plan, certificate and trace for each load.")


if __name__=="__main__":
    main()
