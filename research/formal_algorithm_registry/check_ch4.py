"""Static identity check for the official Chapter 4 unified entry."""
import argparse
import json
from pathlib import Path
import subprocess


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--checkout", type=Path, required=True)
    args = p.parse_args()
    registry = Path(__file__).resolve().parents[2] / "FORMAL_ALGORITHMS.json"
    row = json.loads(registry.read_bytes())["chapter4"]
    assert row["status"] == "official" and row["dispatch_arm"] == "C"
    def git(*argv):
        return subprocess.check_output(["git","-C",str(args.checkout),*argv],text=True).strip()
    for path, expected in row["source_blobs"].items():
        assert git("rev-parse","HEAD:"+path) == git("hash-object","--no-filters","--",path) == expected, path
    print(json.dumps(dict(passed=True, id=row["id"], refs=row["refs"],
                          execution_base=git("rev-parse","HEAD"), source_blobs=row["source_blobs"])))
