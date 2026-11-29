"""Shared I/O and frozen field names for the offline formal-energy analysis."""
import csv
import gzip
import hashlib
import json
from pathlib import Path
from statistics import median

HERE = Path(__file__).resolve().parent
OUT = HERE / "results"
TABLES = OUT / "tables"
REG = HERE.parent / "ch4_independent_final/registration"
CASES = json.loads((REG / "cases.json").read_bytes())["cases"]
ARMS = ("Proposed", "Zhou", "Li", "GA", "C2", "ZQ", "LQ")
TIMES = (5, 10, 20, 30, 60)
PARTS = ("base_J", "activity_J", "switch_J", "temperature_J", "external_J")
PEAKS = ("peak_cpu1_C", "peak_cpu2_C", "peak_gpu_C", "peak_npu_C")
POINT = ("t", "plan", "stage", "certificate_sha256", "trace_sha256", "J", "lo", "hi",
         "peak_C", "slack_ms", *PARTS, *PEAKS)


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def dump(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf8")


def read_json(path):
    return json.loads(path.read_bytes())


def records(path):
    """Only complete newline-terminated records were delivered to the online log."""
    if not path.is_file():
        return []
    raw = path.read_bytes()
    if path.suffix == ".gz":
        raw = gzip.decompress(raw)
    return [json.loads(s) for s in raw.splitlines(keepends=True) if s.endswith(b"\n")]


def table(name, rows, fallback=()):
    TABLES.mkdir(parents=True, exist_ok=True)
    fields = list(dict.fromkeys(k for r in rows for k in r)) or list(fallback)
    if not fields:
        raise ValueError(f"Missing schema for {name}")
    with (TABLES / (name + ".csv")).open("w", encoding="utf8", newline="") as f:
        w = csv.DictWriter(f, fields, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def read(name):
    with (TABLES / (name + ".csv")).open(encoding="utf8", newline="") as f:
        return list(csv.DictReader(f))


def num_median(rows, name):
    values = [float(r[name]) for r in rows if r.get(name) not in (None, "")]
    return median(values) if values else None
