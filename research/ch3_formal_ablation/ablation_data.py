"""Registered endpoints and offline I/O for the nine-arm ablation."""
import csv
import hashlib
from importlib.util import find_spec
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE / "results"
TABLES = OUT / "tables"
PRIOR = HERE.parent / "ch3_formal_energy_evaluation"
# The frozen portable Python stores its NumPy distribution in a sibling site directory.
portable_site = Path(sys.prefix).parent / "site"
if find_spec("numpy") is None and (portable_site / "numpy").is_dir():
    sys.path.insert(0, str(portable_site))
sys.path.insert(0, str(PRIOR))
from formal_data import CASES, PARTS, PEAKS, POINT, REG, TIMES, digest, dump, read_json, records

ARMS = ("Full", "No-Analytic-Quota", "No-Thermal-Risk", "Energy-Only-Beam",
        "No-Global-DVFS", "No-Thermal-DVFS", "Clustered-Assignment", "Single-Safe-Map", "Safe-Maps-Only")
PAIRS = (
    ("analytic_quota", "Full", "No-Analytic-Quota"),
    ("thermal_risk", "Full", "No-Thermal-Risk"),
    ("multi_feature_beam", "Full", "Energy-Only-Beam"),
    ("global_DVFS", "Full", "No-Global-DVFS"),
    ("thermal_DVFS", "Full", "No-Thermal-DVFS"),
    ("interleaving", "Full", "Clustered-Assignment"),
    ("multiple_safe_maps", "Safe-Maps-Only", "Single-Safe-Map"),
    ("hot_nomination", "Full", "Safe-Maps-Only"),
    ("combined_multi_map", "Full", "Single-Safe-Map"),
)


def file_hash(path):
    h = hashlib.sha256()
    with path.open("rb") as src:
        for block in iter(lambda: src.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def write(name, rows, fields=()):
    return save(TABLES / (name + ".csv"), rows, fields)


def save(path, rows, fields=()):
    path.parent.mkdir(parents=True, exist_ok=True)
    keys = list(dict.fromkeys([*fields, *(k for row in rows for k in row)]))
    if not keys:
        raise ValueError(f"No schema for {path.name}")
    with path.open("w", encoding="utf8", newline="") as dest:
        writer = csv.DictWriter(dest, keys, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def read(name):
    with (TABLES / (name + ".csv")).open(encoding="utf8", newline="") as source:
        return list(csv.DictReader(source))


def unit(row):
    return row["case"], row["arm"], int(row["rep"])


def cutoff(arm, events, wall, budget=60.):
    end = min(wall, budget)
    safe = any(e["stream"] == "search" and e["status"] == "SAFE" and e["t"] is not None
               and e["t"] < min(55., end) for e in events)
    return min(55., end) if arm != "No-Global-DVFS" and safe else end


def interval_outcome(left, right):
    if float(left["hi"]) < float(right["lo"]):
        return "win"
    if float(right["hi"]) < float(left["lo"]):
        return "loss"
    return "overlap"


def change(left, right):
    return 100. * (float(right) - float(left)) / float(right)
