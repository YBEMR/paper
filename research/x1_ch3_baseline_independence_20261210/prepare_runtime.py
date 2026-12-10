"""Restore immutable runtime files from the pinned Git tree (no checkout or modification)."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess

HERE = Path(__file__).resolve().parent
MANIFEST = json.loads((HERE / "runtime_files.json").read_bytes())


def prepare(repository):
    root = HERE / "runtime"
    subject = MANIFEST["commit"]
    count = 0
    for name, expected in MANIFEST["files"].items():
        path = root / name
        if path.exists():
            data = path.read_bytes()
        elif repository is None:
            raise FileNotFoundError(path)
        else:
            data = subprocess.check_output(["git", "-C", str(repository), "show", f"{subject}:{name}"])
        if hashlib.sha256(data).hexdigest() != expected:
            raise ValueError(f"Frozen SHA-256 mismatch: {name}")
        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        count += 1
    print(f"{count} immutable files verified at {subject}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repository", type=Path, help="Existing local repository containing the pinned Git objects")
    prepare(parser.parse_args().repository)
