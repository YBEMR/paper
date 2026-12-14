"""Serial, resumable 40-call design. Existing receipts are never overwritten."""
import csv
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from hybrid import FROZEN, PREV, ARMS, TAGS, digest, encoded


def plan():
    # Rotate the launch order; all measurements are in separate processes.
    order = ("HybridCore", "Base", "CoreList", "Core")
    rows = []
    for r in range(3):
        for j, tag in enumerate(("heavy_8", "four_mix_8")):
            k = (r + 2*j) % len(order)
            for arm in order[k:] + order[:k]:
                rows.append((tag, arm, r + 1))
    for j, tag in enumerate(("PLLI", "heavy_3", "PHLI@48.32", "PHHI@49.6")):
        for arm in ARMS[j:] + ARMS[:j]:
            rows.append((tag, arm, 1))
    assert len(rows) == len(set(rows)) == 40
    return [{"run": f"{i:02d}_{a}_{t}_{r}", "tag": t, "arm": a, "round": r}
            for i,(t,a,r) in enumerate(rows,1)]


def inputs():
    with (PREV / "reference_sha256.csv").open(encoding="utf-8-sig", newline="") as h:
        refs = list(csv.DictReader(h))
    assert len(refs) == 390
    for r in refs:
        assert digest((FROZEN / r["relative_path"]).read_bytes()) == r["sha256"], r
    paths = [PREV / "recheck.py", PREV / "reference_sha256.csv",
             *(PREV / "variants" / (v + ".py") for v in ["dp","combo","lists","thermal"]),
             HERE / "hybrid.py", HERE / "worker.py", HERE / "run.py"]
    return {p.relative_to(HERE.parent).as_posix(): digest(p.read_bytes()) for p in paths}


def main(target):
    if not (sys.flags.isolated and sys.flags.no_site and __debug__):
        raise RuntimeError("Use python -I -S -B -X utf8")
    target = target.resolve()
    for v in ("raw", "inputs"):
        (target/v).mkdir(exist_ok=True, parents=True)
    jobs = plan()
    metadata = encoded(dict(calls=jobs, sha256=inputs(), version=sys.version,
                            cpu=os.environ.get("PROCESSOR_IDENTIFIER","unrecorded"),
                            serial=True, threads=1, fresh_process=True))
    info = target / "design.json"
    if not info.exists():
        info.write_bytes(metadata)
    if info.read_bytes() != metadata:
        raise ValueError("Run design changed. Use a new output directory.")
    for j in jobs:
        path = target / "raw" / (j["run"] + ".json")
        if path.exists():
            data = json.loads(path.read_bytes())
            assert data["run"] == j["run"] and data["arm"] == j["arm"] and data["tag"] == j["tag"]
            continue
        subprocess.run([sys.executable,"-I","-S","-B","-X","utf8",str(HERE/"worker.py"),
                        j["arm"],j["tag"],j["run"],str(target)], check=True)


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv)>1 else HERE / "rerun")
