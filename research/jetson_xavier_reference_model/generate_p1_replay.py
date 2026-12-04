"""Optional extraction from the archived P1 attribution checkout. Runs no search."""
from argparse import ArgumentParser
from hashlib import sha256
import csv
import gzip
import io
import importlib.util
import json
from pathlib import Path
import sys

import numpy as np
import subprocess

from thermal import HERE, read_json, write_json


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def extract(root):
    LEGACY = root / "legacy"
    sys.path.insert(0, str(LEGACY))
    spec = importlib.util.spec_from_file_location("frozen_p1_model", LEGACY / "model.py")
    p1 = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(p1)
    with gzip.open(LEGACY / "plans.json.gz", "rt", encoding="utf-8") as stream:
        plans = json.load(stream)

    config = read_json("p1_frozen.json")
    sources = {}
    checkout = subprocess.check_output(["git","-C",str(root),"rev-parse","HEAD"],text=True).strip()
    if checkout != "ecc8f7b46bf6fef4877d346dd0e8e4b8c1f840ed":
        raise ValueError("Use the archived attribution checkout selected in registration.")
    for case in ("D2", "D3"):
        plan = next(record for record in plans if record["case"] == case)
        problem = p1.Problem(case)
        np.testing.assert_array_equal(problem.G, config["G_W_K"])
        np.testing.assert_array_equal(problem.cap / problem.c, config["C_J_K"])
        rows = [tuple(item) for item in plan["rows"]]
        ledger, switches = p1.independent_events(problem, rows, frozenset(map(tuple,plan["low"])))
        # p1.Problem and independent_events apply the released P1 electric rules.
        names = ["start_tick", "end_tick"] + [f"p35_{n}_W" for n in config["nodes"]] + [
            f"beta_{n}_W_K" for n in config["nodes"]]
        output = io.StringIO(newline="")
        w = csv.writer(output, lineterminator="\n")
        w.writerow(names)
        for row in ledger:
            w.writerow([int(row[0]), int(row[1]), *row[2:10]])
        raw = output.getvalue().encode("utf-8")
        (HERE / f"p1_ledger_{case}.csv.gz").write_bytes(gzip.compress(raw, mtime=0))
        sources[case] = {"legacy_archive_commit":checkout, "legacy_plan_record_keys": sorted(plan),
                         "legacy_plan_id": plan["id"],
                         "frozen_native_energy_J":plan["frozen_energy_j"],
                         "frozen_native_peak_bounds_C":[plan["frozen_peak_lower_c"],plan["frozen_peak_upper_c"]],
                         "instance_sha256": digest(LEGACY / "instances" / f"{case}.csv"),
                         "archived_plan_bundle_sha256": digest(LEGACY / "plans.json.gz"),
                         "event_sha256_uncompressed": sha256(raw).hexdigest(),
                         "event_count": len(ledger), "tick_s": .0001,
                         "ambient_C": float(problem.ta), "archived_capacity_J_K":problem.cap.tolist(),
                         "source_capacity_ratio":float(problem.c), "idle_W_35": problem.idle35.tolist(),
                         "idle_beta_W_K": problem.idle_beta.tolist(), "external_W": config["external_W"],
                         "switches": len(switches)}
    write_json("p1_ledger_sources.json", sources)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("attribution", type=Path)
    extract(parser.parse_args().attribution.resolve())
