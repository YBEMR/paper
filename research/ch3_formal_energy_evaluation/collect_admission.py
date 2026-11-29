"""Archive all neutral receipts, including any admission attempt that stopped early."""
import json
import os
from pathlib import Path

here = Path(__file__).resolve().parent
base = Path(os.environ.get("WARM_ROOT", Path.home() / "ch3_formal_energy_eval_20261129_v1"))
rows = []
for path in sorted(base.glob("preflight-*")):
    def read(name):
        return json.loads((path/name).read_bytes())
    receipts = [json.loads(p.read_bytes()) for p in sorted(path.glob("admission/*/receipt.json"))]
    prep = read("preparation_account.json")
    full = read("admission.json") if (path/"admission.json").is_file() else {}
    cpu_floor = prep["cpu_s"]+sum(r["cpu_s"] for r in receipts)
    rows.append(dict(run=path.name, formal_cells=0, passed=full.get("passed",False),
                     measured_total_cpu_s=full.get("cpu_s"), measured_total_wall_s=full.get("wall_s"),
                     observed_cpu_lower_bound_s=cpu_floor, preparation=prep, receipts=receipts))
(here/"config/admission_account.json").write_text(json.dumps(rows,indent=2)+"\n",encoding="utf8")
