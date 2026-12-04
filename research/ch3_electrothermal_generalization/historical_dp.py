"""Match the frozen ablation DP proposals by exact starting schedule."""

import argparse
import base64
from collections import defaultdict
import gzip
import hashlib
import json
from pathlib import Path

from replay_pool import HERE, read_csv, read_json, write_csv


ARMS = ("Full","No-Thermal-DVFS")


def stages(raw):
    entries = {}
    for line in gzip.decompress(raw).splitlines():
        event = json.loads(line)
        if event["event"]=="begin":
            assert event["seed"] not in entries
            entries[event["seed"]] = dict(start=event["t"],status=event["status"],
                                           rank=event["rank"],thermal=event["thermal"])
        elif event["event"]=="end" and event["t"] <= 60:
            entries[event["seed"]].update(end=event["t"],point=event["point"])
    return entries


def main(args):
    result_dir = HERE/"results"
    source_file = result_dir/"historical_dp_sources.csv"
    if args.source_json:
        raw_rows = read_json(args.source_json)
        records = [{k:r[k] for k in ("c","rep","arm","path","sha")} for r in raw_rows]
        write_csv(source_file,records)
        embedded = {r["path"]:base64.b64decode(r["content"],validate=True) for r in raw_rows}
    else:
        records = read_csv(args.source_manifest or source_file)
        if args.source_manifest:
            write_csv(source_file,records)
        embedded = {}
    by_cell = defaultdict(dict)
    for row in records:
        raw = embedded[row["path"]] if embedded else (args.ablation_checkout/row["path"]).read_bytes()
        assert hashlib.sha1(f"blob {len(raw)}\0".encode()+raw).hexdigest()==row["sha"]
        by_cell[row["c"],int(row["rep"])][row["arm"]] = stages(raw)
    assert len(by_cell)==12 and all(set(cell)==set(ARMS) for cell in by_cell.values())
    energy_dir = args.energy_checkout/"research/ch3_formal_energy_evaluation/results"
    refdata = {}
    for row in read_csv(energy_dir/"tables/certificates.csv"):
        refdata.setdefault((row["case"],row["plan"]),row)
    rows = []
    for (case,rep),cell in sorted(by_cell.items()):
        full,ref = (cell[arm] for arm in ARMS)
        for seed in sorted(full.keys() & ref.keys()):
            a,b = full[seed],ref[seed]
            assert a["thermal"] and not b["thermal"] and a["status"]==b["status"]
            seed_metrics = refdata[case,seed]
            row = dict(case=case,repeat=rep,starting_plan=seed,starting_status=a["status"],
                       starting_peak_C=seed_metrics["peak_C"],starting_full_J=seed_metrics["J"],
                       starting_E35_J=float(seed_metrics["J"])-float(seed_metrics["temperature_J"]),
                       starting_temperature_J=seed_metrics["temperature_J"],
                       full_rank=a["rank"],ref_rank=b["rank"],full_start_s=a["start"],ref_start_s=b["start"],
                       full_end_s=a.get("end",""),ref_end_s=b.get("end",""))
            for prefix,data in (("thermal",a),("reference",b)):
                point = data.get("point") or {}
                for suffix,field in (("plan","plan"),("status","status"),("E35_J","e35"),
                                     ("full_J","J"),("peak_C","peak")):
                    row[f"{prefix}_{suffix}"] = point.get(field,"")
                row[f"{prefix}_temperature_J"] = point.get("energy",{}).get("temperature_J","")
            delta_keys = ("E35_J","temperature_J","full_J","peak_C")
            if a.get("point") and b.get("point"):
                same = row["thermal_plan"]==row["reference_plan"]
                row["both_certified"] = 1
                row["same_plan"] = int(same)
                # A matching schedule identifies every OPP. For other pairs the
                # exact request frequencies need both uncompressed plan members.
                row["different_frequency_requests"] = 0 if same else ""
                for k in delta_keys:
                    row["thermal_minus_reference_"+k] = row["thermal_"+k]-row["reference_"+k]
            else:
                row["both_certified"] = 0
                row["same_plan"] = row["different_frequency_requests"] = ""
                row.update({"thermal_minus_reference_"+k:"" for k in delta_keys})
            rows.append(row)
    write_csv(result_dir/"historical_dp_pairs.csv",rows)
    print(f"Matched {len(rows)} starts and {sum(r['both_certified'] for r in rows)} completed pairs.")


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--source-json",type=Path)
    modes.add_argument("--ablation-checkout",type=Path)
    parser.add_argument("--source-manifest",type=Path)
    parser.add_argument("--energy-checkout",type=Path,required=True)
    main(parser.parse_args())
