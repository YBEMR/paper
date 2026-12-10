"""Verify the 88 original MixedPrefix receipts directly against their frozen CSV rows."""
import argparse
import gzip
import hashlib
import json
from pathlib import Path
import subprocess

from run_audit import HERE, META, PROJECT, rows
from summarize import emit


def check(repo):
    root = "research/x1_ch3_progress_20261205/"
    commit = META["subject"]

    def git_file(name):
        return subprocess.check_output(["git", "-C", str(repo), "show", f"{commit}:{root}{name}"])

    indices = {}
    bundles = {}
    proof = []
    for row in rows(PROJECT / "freeze/conditions.csv"):
        if row["panel"] != "formal":
            continue
        pointer = row["source_receipt"]
        if "#" in pointer:
            index, source = pointer.split("#", 1)
            source = source.split(";", 1)[0]
        else:
            index, source = "confirmation/evidence/index.json", pointer
        if index not in indices:
            indices[index] = json.loads(git_file(index))
        name = str(Path(index).parent / indices[index][source]).replace("\\", "/")
        if name not in bundles:
            raw = git_file(name)
            bundles[name] = json.loads(gzip.decompress(raw)), hashlib.sha256(raw).hexdigest()
        contents, sha = bundles[name]
        receipt = contents[source]
        for key in ("jobs_hash", "status", "winner"):
            assert (row[key] or None) == receipt.get(key), (row["tag"], key, receipt.get(key), row[key])
        for key in ("J", "peak_C", "upper_C"):
            if row[key]:
                assert abs(float(row[key])-float(receipt[key])) < 1e-7, (row["tag"], key)
        proof.append(dict(tag=row["tag"], bundle=root+name, bundle_sha256=sha, source=source,
                          status=row["status"], winner=row["winner"], jobs_hash=row["jobs_hash"]))
    assert len(proof) == 88
    emit("frozen_mixedprefix_receipts.csv", proof)
    print(f"Frozen original reference: {len(proof)} exact case receipts, {len(bundles)} evidence bundles.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repository", type=Path, required=True)
    check(parser.parse_args().repository)
