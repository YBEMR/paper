"""Check the release hashes, original-source pins, and experiment denominators."""

import argparse
from collections import Counter
import csv
import gzip
from hashlib import sha1, sha256
import json
from pathlib import Path

from algorithm import CONFIG, HERE, NAMES, SIBLINGS, sources
from confirm import ARMS, BUDGETS, PANEL
from entry_checks import verify_reused


ROOT = HERE.parents[1]


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def verify_pins(configured):
    pins = json.loads((HERE / "source_pins.json").read_bytes())
    by_name = {folder: getattr(configured, key) for folder, key in zip(SIBLINGS, NAMES)}
    for name, expected in pins["git_blobs"].items():
        _, folder, relative = name.split("/", 2)
        raw = (by_name[folder] / relative).read_bytes()
        if sha1(f"blob {len(raw)}\0".encode() + raw).hexdigest() != expected:
            raise ValueError(f"Source blob mismatch: {name}")
    return pins


def verify_experiments(configured):
    verify_reused(configured)
    data = HERE / "data"
    with (data / "runs.csv").open(encoding="utf-8", newline="") as f:
        runs = list(csv.DictReader(f))
    assert len(runs) == len(PANEL)*len(ARMS)*len(BUDGETS)*2
    assert all(k == 2 for k in Counter((r["tag"], r["budget_s"], r["arm"]) for r in runs).values())
    for r in runs:
        assert (r["safe"] == "1") == bool(r["winner"])
        if r["first_safe_s"]:
            assert float(r["first_safe_s"]) <= float(r["budget_s"])
        assert (r["returned_safe"] == "1") == (r["safe"] == "1" and float(r["wall_overrun_s"]) == 0.)
    evidence = json.loads((data / "evidence_sha256.json").read_bytes())
    assert len(evidence) == len(PANEL)
    assert all(digest(data / "evidence" / name) == value for name, value in evidence.items())
    verification = json.loads((data / "verification.json").read_bytes())
    assert verification["conditions"] == len(PANEL)
    assert verification["distinct_plans"] == sum(c["plans_checked"] for c in verification["cases"]) > 0
    assert all(c["largest_abs_energy_diff_J"] <= 1e-7 for c in verification["cases"])
    entry = json.loads((data / "entry_checks.json").read_bytes())
    assert entry["reused_complete_cases"] == 109 and entry["reused_exact_safe"] == 104 and len(entry["entry_checks"]) == 6
    targets = {(r["tag"], r["winner"]): r["J"] for r in entry["entry_checks"] if r["winner"]}
    certified = set()
    for directory in (data, configured.round5 / "data"):
        archive = json.loads((directory / "evidence_sha256.json").read_bytes())
        for name, expected in archive.items():
            path = directory / "evidence" / name
            assert digest(path) == expected
            for tag, bundle in json.loads(gzip.decompress(path.read_bytes())).items():
                for run in bundle["runs"]:
                    for cert in run["events"]:
                        key = tag, cert["key"]
                        if key in targets and cert["safe"] and cert["key"] in bundle["plans"] and abs(cert["J"]-targets[key]) <= 1e-7:
                            certified.add(key)
    assert certified == set(targets)
    profile = json.loads((HERE / "frozen_profile.json").read_bytes())
    baseline = json.loads((configured.root / "final_algorithm" / "frozen_profile.json").read_bytes())
    assert profile["construction"]["capacity_ticks"] == baseline["capacities_ticks"]
    assert profile["construction"]["screen_limit"] == baseline["max_checks"]
    assert profile["configuration"] == CONFIG
    return len(runs), verification["distinct_plans"]


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--sources", nargs=6)
    p.add_argument("--write-manifest", nargs="+", metavar="RELEASE_PATH")
    args = p.parse_args()
    configured = sources(args.sources)
    pins = verify_pins(configured)
    trials, plans = verify_experiments(configured)
    target = HERE / "manifest.json"
    if args.write_manifest:
        assert all((ROOT / name).resolve().is_relative_to(ROOT) and (ROOT / name).resolve() != target
                   for name in args.write_manifest)
        files = {name: digest(ROOT / name) for name in sorted(set(args.write_manifest))}
        result = dict(algorithm=CONFIG, chapter3=pins["chapter3"], base_commit=pins["base"], hash_algorithm="sha256", files=files)
        target.write_text(json.dumps(result, indent=2)+"\n", encoding="utf-8", newline="\n")
    manifest = json.loads(target.read_bytes())
    assert manifest["algorithm"] == CONFIG and manifest["chapter3"] == pins["chapter3"] and manifest["base_commit"] == pins["base"]
    for name, expected in manifest["files"].items():
        if digest(ROOT / name) != expected:
            raise ValueError(f"Release file checksum mismatch: {name}")
    print(f"Verified {len(pins['git_blobs'])} source blobs, {len(manifest['files'])} release files, {trials} trials, {plans} certified plans")


if __name__ == "__main__":
    main()
