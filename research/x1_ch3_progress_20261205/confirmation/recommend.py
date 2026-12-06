"""Select the smallest confirmed budget subject to coverage and energy evidence."""
import json
from pathlib import Path

HERE=Path(__file__).resolve().parent


def recommend():
    from study_params import spec
    candidates=[]
    decisions=HERE/"matrix_decisions.json"
    if decisions.exists():
        candidates.extend(json.loads(decisions.read_bytes()))
    for cap in (384,768):
        f=HERE/f"check{cap}_decision.json"
        if f.exists():
            candidates.append(json.loads(f.read_bytes()))
    eligible=[d for d in candidates if all(x["pass_gate"] for x in d["panels"].values())]
    if not eligible:
        return "Default"
    def order(d):
        config=spec(d["arm"])
        worst=max(v["worst_pct"] for v in d["panels"].values())
        return (round(max(0.,worst),6),config["checks"],config["seeds"],config["pool"],d["arm"] not in ("Check384","Check768"))
    return min(eligible,key=order)["arm"]


def matrix_path(arm):
    if arm in ("Check384","Check768"):
        return arm.lower()+"_regression.csv"
    return "regression.csv"
