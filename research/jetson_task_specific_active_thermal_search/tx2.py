"""Reproduce TX2 measurements and evaluate unseen configurations without label leakage."""

import argparse
from collections import Counter, defaultdict
import csv
import gzip
import hashlib
import io
from itertools import combinations
import json
from pathlib import Path
from statistics import mean, median, pstdev, quantiles
from urllib.request import urlopen

HERE = Path(__file__).resolve().parent
REG = json.loads((HERE / "REGISTRATION.json").read_text(encoding="utf-8"))
RAILS = REG["route_a"]["rails"]
GROUP = ("model", "batch", "cpu_khz", "emc_hz")
METHODS = ("Cold-Ref", "Mean-Ref", "Thermal-LUT", "Oracle")


def write_json(name, data):
    (HERE / name).write_text(json.dumps(data, indent=2, allow_nan=False) + "\n",
                             encoding="utf-8", newline="\n")


def write_csv(name, data):
    with io.StringIO(newline="") as out:
        cols = list(dict.fromkeys(k for row in data for k in row))
        writer = csv.DictWriter(out, cols, lineterminator="\n")
        writer.writeheader()
        writer.writerows(data)
        raw = out.getvalue().encode()
    (HERE / name).write_bytes(gzip.compress(raw, mtime=0) if name.endswith(".gz") else raw)


def statistics(values):
    q1, _, q3 = quantiles(values, n=4, method="inclusive") if len(values) > 1 else (values[0],)*3
    return {"n": len(values), "median": median(values), "mean": mean(values),
            "sd": pstdev(values), "iqr": q3-q1, "min": min(values), "max": max(values)}


def extract(prior, cache):
    manifest = json.loads((prior / "edgeengine_sources.json").read_text(encoding="utf-8-sig"))
    rows, checked = [], []
    for i, item in enumerate(manifest["sources"]):
        path, ref = item["path"], item["ref"]
        assert ref == REG["route_a"]["edgeengine"]
        if cache:
            raw = (cache / f"raw_{i}.json").read_bytes().replace(b"\r\n", b"\n")[:item["bytes"]]
        else:
            with urlopen(f"https://raw.githubusercontent.com/DependableSystemsLab/EdgeEngine/{ref}/{path}",
                         timeout=60) as remote:
                raw = remote.read()
        blob = hashlib.sha1(f"blob {len(raw)}\0".encode()+raw).hexdigest()
        assert len(raw) == item["bytes"] and blob == item["git_blob"], path
        data = json.loads(raw)
        assert len(data) == item["records"]
        checked.append(item | {"raw_sha256": hashlib.sha256(raw).hexdigest()})
        _, model, ambient, _ = path.split("/")
        for record, entry in enumerate(data):
            cfg, temp = entry["dvfs_config"], entry["temperature"]
            run = statistics(entry["runtime_ms"])
            row = {"model": model, "ambient_C": int(ambient), "path": path, "record": record,
                   "batch": entry["batch_size"], "cpu_khz": cfg["cpu_freq"],
                   "gpu_hz": cfg["gpu_freq"], "emc_hz": cfg["memory_freq"],
                   "submission_timestamp": entry["submission_timestamp"],
                   "timing_method": entry["timing_method"], "block_size": entry["block_size"],
                   "block_runtime_field": entry["block_runtime"],
                   "gpu_before_C": temp["before"]["gpu"], "gpu_after_C": temp["after"]["gpu"],
                   "gpu_sensor_C": mean((temp["before"]["gpu"], temp["after"]["gpu"])),
                   **{f"runtime_ms_{k}": v for k, v in run.items()}}
            for rail in RAILS:
                p = entry["power_readings"][rail]
                stable = statistics(p[4:-1])
                row.update({f"{rail}_W_{k}": v for k, v in stable.items()})
                row[f"{rail}_all_samples"] = len(p)
                row[f"{rail}_estimated_mJ"] = stable["mean"] * run["median"]
            rows.append(row)
    with gzip.open(prior / "edgeengine_measurements.csv.gz", "rt", encoding="utf-8-sig") as f:
        archived = list(csv.DictReader(f))
    assert len(rows) == len(archived) == 3384
    for new, old in zip(rows, archived):
        assert all(str(new[k]) == old[k] for k in (*GROUP, "ambient_C", "gpu_hz", "path", "record"))
        fields = {"runtime_ms": "runtime_ms_median", "gpu_before_C": "gpu_before_C",
                  "gpu_after_C": "gpu_after_C", **{f"{rail}_W": f"{rail}_W_mean" for rail in RAILS}}
        assert all(abs(float(old[k])-new[v]) < 1e-9 for k, v in fields.items())
    return rows, checked


def lookup(rows):
    grouped = defaultdict(lambda: defaultdict(list))
    for row in rows:
        grouped[tuple(row[k] for k in GROUP)][row["gpu_hz"], row["ambient_C"]].append(row)
    table = {}
    for key, cell in sorted(grouped.items()):
        pair = {}
        for freq in sorted({f for f, _ in cell}):
            if (freq, 25) not in cell or (freq, 70) not in cell:
                continue
            pair[freq] = {}
            for a in (25, 70):
                pool = cell[freq, a]
                x = {k: median(r[k] for r in pool) for k in (
                    "gpu_before_C", "gpu_sensor_C", "runtime_ms_median", "runtime_ms_iqr",
                    "runtime_ms_sd", *[f"{v}_W_mean" for v in RAILS], *[f"{v}_W_sd" for v in RAILS],
                    *[f"{v}_estimated_mJ" for v in RAILS])}
                x["paths"] = sorted({r["path"] for r in pool})
                x["records"] = len(pool)
                pair[freq][a] = x
            if pair[freq][25]["gpu_sensor_C"] >= pair[freq][70]["gpu_sensor_C"]:
                del pair[freq]
        if len(pair) > 1:
            table[key] = pair
    assert len(table) == 162 and sum(map(len, table.values())) == 1692
    return table


def rank(table):
    out = []
    for key, cell in table.items():
        for rail in ("p_all", "p_gpu"):
            def energy(freq, a):
                x = cell[freq][a]
                return x[f"{rail}_W_mean"] * x["runtime_ms_median"]
            cold = sorted(cell, key=lambda f: (energy(f, 25), f))
            hot = sorted(cell, key=lambda f: (energy(f, 70), f))
            inversions = sum((energy(i, 25)-energy(j, 25))*(energy(i, 70)-energy(j, 70)) < 0
                             for i, j in combinations(cell, 2))
            a, b = cold[0], hot[0]
            regret_c = energy(b, 25)/energy(a, 25)-1
            regret_h = energy(a, 70)/energy(b, 70)-1
            out.append(dict(zip(GROUP, key)) | {"rail": rail, "cold_order_Hz": " ".join(map(str, cold)),
                       "hot_order_Hz": " ".join(map(str, hot)), "cold_optimal_Hz": a,
                       "hot_optimal_Hz": b, "changed": int(a != b), "cold_regret_fraction": regret_c,
                       "hot_regret_fraction": regret_h, "both_ge_1pct": int(min(regret_c, regret_h) >= .01),
                       "inversions": inversions, "freq_pairs": len(cold)*(len(cold)-1)//2,
                       "cold_optimal_shift_ms": cell[a][70]["runtime_ms_median"]-cell[a][25]["runtime_ms_median"],
                       "hot_optimal_shift_ms": cell[b][70]["runtime_ms_median"]-cell[b][25]["runtime_ms_median"]})
    return out


def holdout(table):
    predictions, feasible, cover = [], [], []
    for key, actual in table.items():
        same_task = [k for k in table if k[:2] == key[:2]]
        cpu_grid = sorted({k[2] for k in same_task})
        emc_grid = sorted({k[3] for k in same_task})
        def distance(k):
            return (abs(cpu_grid.index(k[2])-cpu_grid.index(key[2])) +
                    abs(emc_grid.index(k[3])-emc_grid.index(key[3])), k[2], k[3])
        neighbor = min((k for k in same_task if k != key and actual.keys() <= table[k].keys()),
                       key=distance)
        donor = table[neighbor]
        frequencies = sorted(actual)
        cold_time = median(donor[f][25]["runtime_ms_median"] for f in frequencies)
        low = max(donor[f][25]["gpu_sensor_C"] for f in frequencies)
        high = min(donor[f][70]["gpu_sensor_C"] for f in frequencies)
        for ambient in (25, 70):
            query = actual[frequencies[0]][ambient]["gpu_before_C"]
            supported = low <= query <= high
            input_paths = {p for f in frequencies for p in actual[f][ambient]["paths"]}
            donor_paths = {p for f in frequencies for a in (25,70) for p in donor[f][a]["paths"]}
            common = dict(zip(GROUP,key)) | {"ambient_C": ambient, "query_gpu_before_C": query,
                     "donor_cpu_khz": neighbor[2], "donor_emc_hz": neighbor[3], "donor_grid_distance": distance(neighbor)[0],
                     "common_support_min_C": low, "common_support_max_C": high,
                     "thermal_supported": int(supported), "shared_acquisition_files": len(input_paths & donor_paths)}
            cover.append(common)
            for tag, deadline in (("no_cap", float("inf")), ("0.90", .9*cold_time), ("1.05", 1.05*cold_time)):
                for f in frequencies:
                    feasible.append(common | {"deadline_level": tag, "deadline_ms": deadline if tag != "no_cap" else None,
                        "gpu_hz": f, "measured_runtime_ms": actual[f][ambient]["runtime_ms_median"],
                        "measured_feasible": int(actual[f][ambient]["runtime_ms_median"] <= deadline)})
                for rail in ("p_all", "p_gpu"):
                    energy = f"{rail}_estimated_mJ"
                    runtime = "runtime_ms_median"
                    def projected(f, method):
                        l, h = donor[f][25], donor[f][70]
                        if method == "Oracle":
                            return actual[f][ambient][runtime], actual[f][ambient][energy]
                        w = {"Cold-Ref": 0., "Mean-Ref": .5}.get(method)
                        if w is None:
                            w = (query-l["gpu_sensor_C"])/(h["gpu_sensor_C"]-l["gpu_sensor_C"])
                            assert 0 <= w <= 1
                        return l[runtime]+w*(h[runtime]-l[runtime]), l[energy]+w*(h[energy]-l[energy])
                    oracle = min((actual[f][ambient][energy] for f in frequencies
                                  if actual[f][ambient][runtime] <= deadline), default=None)
                    for method in METHODS:
                        scored = [] if method == "Thermal-LUT" and not supported else [
                            (e, f, t) for f in frequencies for t, e in [projected(f, method)] if t <= deadline]
                        selection = min(scored, default=None)
                        row = common | {"method": method, "rail": rail, "deadline_level": tag,
                                         "deadline_ms": deadline if tag != "no_cap" else None, "oracle_mJ": oracle}
                        if selection is None:
                            predictions.append(row | {"status": "outside_support" if method == "Thermal-LUT"
                                                       and not supported else "no_predicted_feasible_opp"})
                            continue
                        e, f, t = selection
                        outcome = actual[f][ambient]
                        legal = outcome[runtime] <= deadline
                        predictions.append(row | {"status": "feasible" if legal else "deadline_miss",
                            "gpu_hz": f, "predicted_ms": t, "predicted_mJ": e,
                            "measured_ms": outcome[runtime], "reference_mJ": outcome[energy],
                            "regret_fraction": outcome[energy]/oracle-1 if legal else None})
    return predictions, feasible, cover


def transfer(table):
    slopes = defaultdict(list)
    for cell in table.values():
        for tier, f in (("low", min(cell)), ("high", max(cell))):
            l, h = cell[f][25], cell[f][70]
            slope = (h["p_gpu_W_mean"] / l["p_gpu_W_mean"] - 1)/(h["gpu_sensor_C"]-l["gpu_sensor_C"])
            slopes[tier].append(slope)
    return {k: statistics(v) | {"negative": sum(s < 0 for s in v)} for k, v in slopes.items()}


def main(prior, cache):
    raw, sources = extract(prior, cache)
    table = lookup(raw)
    rankings = rank(table)
    prediction, feasible, cover = holdout(table)
    write_json("tx2_sources.json", sources)
    write_csv("tx2_block_statistics.csv.gz", raw)
    write_csv("tx2_lut.csv.gz", [
        dict(zip(GROUP, k)) | {"gpu_hz": f, "ambient_C": a} | (point | {"paths": "|".join(point["paths"])})
        for k, cell in table.items() for f, ends in cell.items() for a, point in ends.items()])
    write_csv("tx2_rankings.csv", rankings)
    write_csv("tx2_latency_feasibility.csv.gz", feasible)
    write_csv("tx2_holdout.csv.gz", prediction)
    stats = {}
    for rail in ("p_all", "p_gpu"):
        subset = [r for r in rankings if r["rail"] == rail]
        stats[rail] = {"groups": len(subset), "optimum_changed": sum(r["changed"] for r in subset),
                       "both_ge_1pct": sum(r["both_ge_1pct"] for r in subset),
                       "inversions": sum(r["inversions"] for r in subset)}
    result = []
    for rail in ("p_all", "p_gpu"):
        for cap in ("no_cap", "0.90", "1.05"):
            by = {m: [r for r in prediction if r["method"] == m and r["rail"] == rail
                     and r["deadline_level"] == cap] for m in METHODS}
            all_feasible = {tuple(r[k] for k in (*GROUP, "ambient_C")) for r in by["Thermal-LUT"]
                            if r["status"] == "feasible"}
            for m, items in by.items():
                all_feasible &= {tuple(r[k] for k in (*GROUP, "ambient_C")) for r in items
                                 if r["status"] == "feasible"}
            for m, items in by.items():
                matched = [r["regret_fraction"] for r in items
                           if tuple(r[k] for k in (*GROUP, "ambient_C")) in all_feasible]
                result.append({"rail": rail, "deadline_level": cap, "method": m,
                               "status": dict(Counter(r["status"] for r in items)),
                               "all_methods_feasible_subset": len(matched),
                               "matched_mean_regret": mean(matched) if matched else None})
    write_json("tx2_summary.json", {"files": len(sources), "blocks": len(raw), "pairs": 1692,
               "runtime_count_range": [min(r["runtime_ms_n"] for r in raw), max(r["runtime_ms_n"] for r in raw)],
               "power_count_range": [min(r["p_all_all_samples"] for r in raw), max(r["p_all_all_samples"] for r in raw)],
               "temperature_ranges_C": {a: [min(v), max(v)] for a in (25,70)
                 for v in [[r["gpu_sensor_C"] for r in raw if r["ambient_C"] == a]]},
               "rankings": stats, "board_material": [r for r in rankings if r["rail"] == "p_all" and r["both_ge_1pct"]],
               "holdout_supported_by_ambient": {a: sum(r["thermal_supported"] for r in cover if r["ambient_C"] == a)
                                                for a in (25,70)},
               "holdout_conditions": len(cover), "holdout_results": result,
               "gpu_rail_transfer_proxy_fraction_per_K": transfer(table),
               "clock_attestation": "raw dvfs_config settings; no time-resolved frequency readback",
               "temperature_and_timestamp": "GPU sensor before/after independent of ambient path label; block submission timestamp only",
               "energy_method": "stable array p[4:-1] mean times runtime median; no aligned timestamps for per-inference integration"})


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("prior", type=Path, help="frozen jetson_profile_driven_energy_feasibility folder")
    cli.add_argument("--cache", type=Path, help="ordered raw_N.json cache following frozen source manifest")
    args = cli.parse_args()
    main(args.prior, args.cache)

