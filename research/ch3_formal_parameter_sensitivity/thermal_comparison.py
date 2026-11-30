"""Compare prediction grids on identical event tables at shared physical times."""
from pathlib import Path
from statistics import mean
import sys
import tempfile

import numpy as np
from scipy.linalg import expm

from settings import GROUPS

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "ch3_formal_energy_evaluation"))
import formal_data as data

data.OUT = HERE / "results"
data.TABLES = data.OUT / "tables"
from restore_formal import restore



def propagate(temp, moment, ticks, p):
    # Same affine four-node model and coordinates as the frozen planning propagator.
    matrix = np.zeros((5, 5))
    matrix[:4, :4] = (np.diag(moment[4:]) - p.G) / p.cap[:, None]
    matrix[:4, 4] = moment[:4] / p.cap
    motion = expm(ticks / 10000 * matrix)
    return 35 + motion[:4, :4] @ (temp - 35) + motion[:4, 4]


def moments(trace, left, right):
    start = np.searchsorted(trace[:,1], left, side="right")
    end = np.searchsorted(trace[:,0], right)
    block = trace[start:end]
    weights = np.minimum(block[:,1],right) - np.maximum(block[:,0],left)
    assert weights.sum() == right-left and (weights > 0).all()
    return weights @ block[:,2:10]/(right-left)


def reference(trace, tick, p):
    if tick == trace[-1, 1]:
        return trace[-1,18:22]
    i = np.searchsorted(trace[:,0], tick, side="right") - 1
    return propagate(trace[i,14:18], trace[i,2:10], tick-trace[i,0], p)


def compare(root):
    frozen = HERE.parent / "m1_transient_thermal_quota_20261126/frozen/p1"
    sys.path.insert(0, str(frozen))
    import model
    assert Path(model.__file__).resolve() == (frozen / "model.py").resolve()
    reps = {(r["case"], r["arm"]):r for r in data.read("representatives")}
    cells = {(r["case"],r["arm"],r["rep"]):r for r in data.read("cells")}
    safe_cases = [obj for obj in data.CASES if all(reps[obj["id"], arm]["reliable"] == "1" for arm in GROUPS["heat"])]
    errors, summary = [], []
    for obj in safe_cases:
        case = obj["id"]
        arm = "Default"
        r = reps[case, arm]
        row = cells[case,arm,r["rep"]]
        folder = root / case
        restore(case,arm,int(r["rep"]),folder)
        plan = data.read_json(folder/"plan.json")
        model.CFG["instances"][obj["case"]] = [list(obj["word"]),1,35,1]
        p = model.Problem(obj["case"])
        with np.load(folder/"trace.npz",allow_pickle=False) as z:
            tr = z["events"]
        electrical, _, _ = model.event_arrays(p,plan["rows"],{tuple(x) for x in plan["low"]})
        assert np.array_equal(electrical,tr[:,:14])
        nominal_end = p.horizon-3010
        common = set(range(0,nominal_end+1,5000)) | {p.horizon}
        truth = {t:reference(tr,t,p) for t in sorted(common)}
        for size in (1250,2500,5000):
            temp, peak = tr[0,14:18].copy(), float(max(tr[0,14:18]))
            abs_errors = []
            # The last planning window includes the physical tail and ends at the horizon.
            edges = sorted(set(range(0,p.horizon,size)) | {p.horizon})
            for a,b in zip(edges,edges[1:]):
                temp = propagate(temp,moments(tr,a,b),b-a,p)
                peak = max(peak,float(max(temp)))
                if b in common:
                    for node, (pred, ref) in enumerate(zip(temp,truth[b])):
                        abs_errors.append(abs(pred-ref))
                        errors.append(dict(case=case, plan=r["plan"], grid_ms=size//10,
                            tick=b, node=("CPU1","CPU2","GPU","NPU")[node],
                            prediction_C=pred, continuous_C=ref, error_C=pred-ref))
            summary.append(dict(case=case,plan=r["plan"],grid_ms=size//10,
                n=len(abs_errors), mae_C=mean(abs_errors), max_abs_C=max(abs_errors),
                aggregated_grid_peak_C=peak, continuous_upper_C=float(row["peak_C"])))
    data.table("thermal_same_schedule",errors,("case","plan","grid_ms","tick","node","prediction_C","continuous_C","error_C"))
    data.table("thermal_error_summary",summary,("case","plan","grid_ms","n","mae_C","max_abs_C",
                                                "aggregated_grid_peak_C","continuous_upper_C"))


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as root:
        compare(Path(root))
