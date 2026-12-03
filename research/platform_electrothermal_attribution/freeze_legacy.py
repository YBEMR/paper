"""Extract the pinned P1 numerical inputs and archived plans, without running search."""
import argparse
import csv
import gzip
import hashlib
from io import StringIO
import json
from pathlib import Path
import subprocess

HERE = Path(__file__).resolve().parent
P1_PATH = "research/cross_scene_taskflow_diagnostic/"
CFG = json.loads((HERE / "protocol.json").read_text(encoding="utf-8"))
BASE = CFG["frozen"]["p1"]


def extract(git_dir, out):
    ledger = {}
    def read(name, destination=None):
        address = BASE + ":" + P1_PATH + name
        data = subprocess.check_output(["git", "--git-dir=" + str(git_dir), "show", address])
        blob = hashlib.sha1(f"blob {len(data)}\0".encode() + data).hexdigest()
        ledger[name] = dict(git_blob=blob, sha256=hashlib.sha256(data).hexdigest())
        if destination is not None:
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(data)
        return data

    for name in ("model.py", "profiles.py", "config/p1_frozen.json", "config/gpu_profiles.csv",
                 "config/cpu_npu_profiles.csv", "config/profile_sources.json"):
        read(name, out / name)
    for case in CFG["event"]["archive_cases"]:
        read(f"instances/{case}.csv", out / f"instances/{case}.csv")
    metadata = csv.DictReader(StringIO(read("certificates/reset_comparison.csv").decode("utf-8")))
    payload = []
    for row in metadata:
        if row["case"] not in CFG["event"]["archive_cases"]:
            continue
        key = row["plan"]
        plan = json.loads(gzip.decompress(read(f"logs/plans/{key}.json.gz")))
        cert = json.loads(gzip.decompress(read(f"certificates/{key}_continuous.json.gz")))
        assert plan["case"] == cert["case"] == row["case"] and key == cert["schedule"]
        payload.append(dict(**plan, id=key, frozen_energy_j=cert["metrics"]["E_J"],
                            frozen_peak_lower_c=max(cert["metrics"]["peak_lo"]),
                            frozen_peak_upper_c=max(cert["metrics"]["peak_hi"]),
                            frozen_reset_peak_c=float(row["peak_reset_C"]), frozen_status=row["continuous"]))
    serialized = json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    (out / "plans.json.gz").write_bytes(gzip.compress(serialized, mtime=0))
    (out / "source_hashes.json").write_text(json.dumps(ledger, indent=2, sort_keys=True)+"\n",
                                            encoding="utf-8", newline="\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("p1_worktree", type=Path)
    parser.add_argument("--out", type=Path, default=HERE / "legacy")
    args = parser.parse_args()
    pointer = args.p1_worktree.resolve() / ".git"
    git_dir = pointer if pointer.is_dir() else Path(pointer.read_text(encoding="utf-8").strip()[8:])
    extract(git_dir, args.out)
