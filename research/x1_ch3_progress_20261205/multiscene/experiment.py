"""Run one registered case in its own interpreter; emit a compact replayable record."""
import argparse
import base64
import gzip
import json
import sys
from functools import partial
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "four_task_tight"))
import four
from four import formal, np, x

DESIGN = json.loads((HERE / "design.json").read_text())
OUT = HERE / "results"


def condition(name, length):
    row = DESIGN["profiles"][name].copy()
    cycle = row.pop("cycle")
    return dict(row, id=f"{name}_{length}", counts=[cycle[i % len(cycle)] for i in range(length)],
                scene_s=DESIGN["seconds"], entry_clock="history_pair")


def read(path):
    return json.loads(gzip.decompress(path.read_bytes()))


def packed(plan, jobs):
    # Store frequency and release-relative start / service ticks without rounding.
    columns = np.column_stack((plan[:,0], plan[:,1]-jobs[:,0], plan[:,2]-plan[:,1]))
    assert columns.min() >= 0 and columns.max() < 65536
    return base64.b64encode(columns.astype("<u2").tobytes()).decode("ascii")


def run(name, length):
    c = condition(name, length)
    methods = DESIGN["arms"]
    if "profile" in c:
        stream = four.solve_records(c["profile"], [c], deadline_bounds=True, methods=methods)
        r = next(stream)
        builder = None
    else:
        builder = partial(formal.menu, deadline_bounds=True)
        r = formal.solve_case(c, methods, builder)
    if name in DESIGN["quality_probe"]["profiles"] and r["history"]["safe"]:
        wide = formal.solve_case(c, ("Proposed",), builder, seed_limit=DESIGN["quality_probe"]["seeds"])
        seeds = lambda m: [e["id"] for e in m["events"] if e["stage"]=="construct"]
        normal = seeds(r["methods"]["Proposed"])
        assert normal == seeds(wide["methods"]["Proposed"])[:len(normal)]
        r["methods"]["Quality40"] = wide["methods"]["Proposed"]
        r["methods"]["Quality40-seed"] = wide["methods"]["Proposed-no-joint"]
        r["certificates"].update(wide["certificates"])
        r["plans"].update(wide["plans"])
    j = r.pop("jobs")
    plans = r.pop("plans")
    winners = {m["winner"] for m in r["methods"].values()} - {None}
    r["winner_modes_times"] = {k:packed(plans[k], j) for k in sorted(winners)}
    r["requests"] = len(j)
    key = r["methods"].get("Proposed", {}).get("winner")
    if key:
        plan = plans[key]
        L = x.cm.ledger(j, plan, r["H_ticks"], r["entry"])
        cert, tr = x.cm.evaluate(c["plant"], L, r["initial_rise_K"])
        assert abs(cert["J"]-r["certificates"][key]["J"]) < 1e-7
        t = np.unique(np.r_[np.arange(0,r["H_ticks"],2500),r["H_ticks"]])
        # For plotting only. Continuous safety comes from the unresampled event trace.
        r["trace"] = np.column_stack([t,*[35+np.interp(t,L[0],tr[:,i]) for i in (1,2,6,7)]])
        r["boundaries"] = []
        for b in np.arange(1,length)*c["scene_s"]*10000:
            prior = (j[:,0] < b) & (plan[:,2]+2 > b)
            row = dict(tick=b,carry=prior.sum(),tail_ms=max([0,*(plan[prior,2]+2-b)])/10,
                       GPU_C=35+np.interp(b,L[0],tr[:,1]),DLA_C=35+np.interp(b,L[0],tr[:,2]))
            for u, label in enumerate(("GPU","DLA")):
                ids = np.flatnonzero((plan[:,0]>=8)==bool(u))
                prior_ids = ids[plan[ids,1]<b]
                row[label+"_clock_in"] = plan[prior_ids[np.argmax(plan[prior_ids,1])],0] if len(prior_ids) else r["entry"][u]
            r["boundaries"].append(row)
        assert r["certificates"][key]["cross_per_boundary"]==[q["carry"] for q in r["boundaries"]]
    OUT.mkdir(exist_ok=True)
    dest=OUT/(c["id"]+".json.gz")
    tmp=dest.with_suffix(".tmp")
    tmp.write_bytes(gzip.compress(json.dumps(r,default=x.cm.serial,separators=(",",":"),allow_nan=False).encode(),mtime=0))
    tmp.replace(dest)
    print(c["id"], "safe" if key else "undelivered", r["certificates"].get(key,{}).get("J"),flush=True)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("profile", choices=DESIGN["profiles"])
    ap.add_argument("length", type=int, choices=DESIGN["lengths"])
    args = ap.parse_args()
    run(args.profile,args.length)
