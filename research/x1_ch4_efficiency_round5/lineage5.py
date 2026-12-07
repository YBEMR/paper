"""Trace the frozen winning seed on material fixed-search regressions."""

import argparse
import csv
import gzip
import json
from pathlib import Path

from analyze5 import table


FIELDS = ("tag", "panel", "frozen_J", "native_J", "final_gap_pct", "status", "frozen_winner",
          "frozen_seed", "native_legacy_mapping_rank", "stage", "target_trace", "nominated")


def explain(matrix, bundles):
    for row in matrix:
        if row["arm"] != "native_mix" or row["final_gap_pct"] and float(row["final_gap_pct"]) <= .25:
            continue
        if row["reference_J"] == "" or (row["safe"] == "1" and not row["final_gap_pct"]):
            continue
        tag = row["tag"]
        runs = bundles[tag]["runs"]
        native = next(r for r in runs if r["id"] == int(row["run"]))
        exact = next((r for r in runs if r["budget_s"] is None and r["arm"] != "native_mix"
                      and r["result"].get("winner") == row["frozen_winner"]), None)
        witness, seed, rank, work = None, None, None, None
        if exact:
            witness = next(e for e in exact["events"] if e["key"] == row["frozen_winner"])
            seed = witness["origin"] if witness["phase"] in ("late_tune", "joint") else witness["key"]
            work = native["search_stats"].get("decisions", ())
            certified = [e for e in native["events"] if e["phase"] == "complete_seed"]
            by_key = {w["key"]: w for w in work if w["action"] == "certify"}
            safe = [e for e in certified if e["safe"]]
            order = (sorted(safe, key=lambda e: (e["J"]-by_key[e["key"]]["potential_J"], e["key"])) if safe
                     else sorted(certified, key=lambda e: (e["peak"], e["J"], e["key"])))
            representative = {}
            for e in order:
                representative.setdefault(e["mapping"], e["key"])
            rank = next((i for i, key in enumerate(representative.values(), 1) if key == seed), None)
        where = ("requires_frozen_trace" if witness is None else
                 "seed_coverage" if seed not in by_key else
                 "retimed" if any(w.get("key") == seed and w["action"] in ("early_safe", "early_heat", "late_tune") for w in work)
                 else "nomination")
        yield dict(tag=tag, panel=row["panel"], frozen_J=row["reference_J"], native_J=row["final_J"],
                   final_gap_pct=row["final_gap_pct"], status=row["status"], frozen_winner=row["frozen_winner"],
                   frozen_seed=seed, native_legacy_mapping_rank=rank, stage=where,
                   target_trace=exact["configuration"] if exact else None,
                   nominated=" ".join(w["key"] for w in work or () if w["action"] in ("early_safe", "early_heat", "late_tune")))


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("data", type=Path)
    args = ap.parse_args()
    bundles = {}
    for path in sorted((args.data / "evidence").glob("part_*.json.gz")):
        bundles.update(json.loads(gzip.decompress(path.read_bytes())))
    rows = list(explain(table(args.data / "matrix.csv"), bundles))
    with (args.data / "lineage.csv").open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, FIELDS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    print(len(rows), "material regressions or lost safety")


if __name__ == "__main__":
    main()
