"""Verify physical and fixed-replay archives beyond the simulation assertions."""

from collections import Counter, defaultdict
import csv
import gzip
from itertools import product
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE/"results"
SERVICE = HERE.parent/"jetson_orin32_service_envelope"
MATCH = ("id","entry","recipe_id")
FIELDS = ("energy_j","power_w","minimum_inclusive_slack_s")


def csv_rows(p):
    if p.suffix == ".gz":
        return list(csv.DictReader(gzip.open(p, "rt", encoding="utf8", newline="")))
    with p.open(encoding="utf8", newline="") as f:
        return list(csv.DictReader(f))


def read_json(p):
    return json.loads(p.read_text(encoding="utf8"))


def data(name):
    p = OUT/(name+".csv.gz")
    return csv_rows(p if p.exists() else OUT/(name+".csv"))


def run():
    variants = read_json(HERE/"REGISTRATION.json")["event_models"]
    modes = data("modes")
    by_variant = defaultdict(list)
    for row in modes:
        by_variant[row["mode"],row["rpa"],row["model"]].append(float(row["tau_s"]))
    for mode, rpa in product(("maxn","mode40"),("0.75","1")):
        current = by_variant[mode,rpa,"frozen"]
        moved = by_variant[mode,rpa,"capacity_redistributed"]
        assert len(current) == len(moved) == 6
        assert all(a > 10*b for a,b in zip(current[:3],moved[:3]))
        assert abs(current[-1]-moved[-1]) < .1
    physical = read_json(OUT/"physical_validation.json")
    assert physical["models"] == 32 and physical["response_samples"] == 8704
    samples = data("responses")
    keyed = defaultdict(list)
    for r in samples:
        keyed[tuple(r[x] for x in ("mode","rpa","model","signal","sample","time_s","periodic_phase"))].append(r)
    delta_difference = 0.
    for key, rows in keyed.items():
        assert sorted(r["entry"] for r in rows) == ["idle","legal_warm"]
        for node in ("CPU","GPU","DLA","internal","TTP","sink"):
            d = [float(r[f"{node}_delta_k"]) for r in rows]
            delta_difference = max(delta_difference, abs(d[0]-d[1]))
        if key[3:5] == ("gpu_to_dla","steady"):
            assert abs(float(rows[0]["TTP_delta_k"])) < 1e-10
    assert delta_difference < 1e-10

    legacy = csv_rows(SERVICE/"results/steady.csv")
    old = {tuple(r[k] for k in ("mode","rpa","a","b")):r for r in legacy}
    compared = 0
    for r in data("steady_diagnosis"):
        if r["model"] != "frozen":
            continue
        k = tuple(r[k] for k in ("mode","rpa","a","b"))
        reference = old[k]
        assert int(reference["admissible"]) == int(r["admissible"])
        assert int(reference["safe_quotas"]) == int(r["safe97"])
        assert int(reference["safe99_quotas"]) == int(r["safe99"])
        assert abs(float(reference["energy_avg_w"])-float(r["minimum_energy_avg_w"])) < 1e-8
        assert abs(float(reference["energy_hot_c"])-float(r["minimum_energy_hot_c"])) < 1e-8
        compared += 1

    event = data("event_replay")
    base = {tuple(r[k] for k in MATCH):r for r in event if r["model"]=="frozen"}
    match = 0
    maximum = defaultdict(float)
    for r in event:
        if not r["recipe_id"] or not r["energy_j"]:
            continue
        original = base[tuple(r[k] for k in MATCH)]
        assert all(r[k] == original[k] for k in ("recipe","requests","switches","deadline_misses"))
        assert r["deadline_misses"] == r["inherited_deadline_misses"] == "0"
        for k in FIELDS:
            diff = abs(float(r[k])-float(original[k]))
            maximum[k] = max(maximum[k],diff)
        match += 1
    assert max(maximum.values()) < 1e-7
    verify = read_json(OUT/"replay_validation.json")
    assert verify["inherited_conditions"] == 72
    assert verify["comparison_rows"] == len(event)
    assert verify["independent_disagreements"] == 0
    summary = data("replay_summary")
    counts = {}
    for m in variants:
        group = [r for r in summary if r["model"] == m]
        counts[m] = dict(conditions=len(group),
            minimum_energy=dict(Counter(r["minimum_energy_status"] or "unavailable" for r in group)),
            any_certified_safe=sum(r["minimum_safe_energy_independent"]=="safe" for r in group))
    omitted = sum(r["status"]=="no_legal_registered_history" for r in event)
    final = dict(frozen_steady_rows_matched=compared, matched_event_recipes=match,
        maximum_matched_differences=dict(maximum), largest_cold_warm_increment_difference_k=delta_difference,
        missing_warm_conditions=omitted, by_model=counts)
    (OUT/"crosscheck.json").write_text(json.dumps(final,indent=2,sort_keys=True)+"\n",encoding="utf8",newline="\n")
    print(json.dumps(final,indent=2))


if __name__=="__main__":
    run()
