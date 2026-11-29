"""Restore one selected repeat's exact physical trace and archived certificate bytes."""
import argparse
import importlib.util
import tarfile
import zlib
from pathlib import Path

from formal_data import HERE, OUT, digest, read, read_json


def restore(case, arm, rep, destination):
    row, = (r for r in read("cells") if r["case"] == case and r["arm"] == arm and int(r["rep"]) == rep)
    if not int(row["safe"]):
        raise ValueError(f"{case}/{arm}/r{rep}: {row['outcome']}")
    script = HERE.parent / "ch4_unified_efficiency/restore.py"
    spec = importlib.util.spec_from_file_location("frozen_restore", script)
    frozen = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(frozen)
    folder = OUT / "physical" / case
    frozen.restore(folder, row["plan"], destination)
    archive, member = read_json(folder / "index.json")["certificates"][row["certificate_sha256"]]
    with tarfile.open(folder / archive) as tar:
        raw = zlib.decompress(tar.extractfile(member).read())
    assert digest(raw) == row["certificate_sha256"]
    (destination / "certificate.json").write_bytes(raw)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case")
    parser.add_argument("arm")
    parser.add_argument("rep", type=int)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    restore(args.case, args.arm, args.rep, args.destination)
