"""Isolated old-platform representative replay; no Orin imports."""

import json
from pathlib import Path
import sys

root=Path(__file__).resolve().parents[1]/"platform_electrothermal_attribution"
sys.path.insert(0,str(root))
import event_attribution as legacy

p=legacy.p1.Problem("D2")
x=min((r for r in legacy.load_plans() if r["case"]=="D2"),key=lambda r:r["frozen_energy_j"])
events,_=legacy.p1.independent_events(p,list(map(tuple,x["rows"])),frozenset(map(tuple,x["low"])))
r,_=legacy.Propagator(p.G,p.cap,p.ta).execute(p,events,False,False)
assert abs(r["energy_j"]-x["frozen_energy_j"])<1e-6
assert r["status"]==x["frozen_status"].lower()
assert r["peak_lower_c"]<=x["frozen_peak_upper_c"]+1e-6
print(json.dumps(dict(case="legacy_D2",status=r["status"],energy_error_j=abs(r["energy_j"]-x["frozen_energy_j"]))))
