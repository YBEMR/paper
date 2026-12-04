"""Build a paired literature catalogue and audit the frozen-platform experiment."""

from collections import Counter
import csv
from itertools import product
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
SOURCE = HERE / "sources"
RESULT = HERE / "results"


def rows(path):
    with path.open(encoding="utf8", newline="") as stream:
        return list(csv.DictReader(stream))


def ratio(numerator, denominator):
    return float(numerator) / float(denominator) if numerator and denominator and float(denominator) else ""


def profile(source, task, board, *, gpu_ms="", dla_ms="", gpu_energy="", dla_energy="",
            energy_unit="", boundary="", provenance="", precision="unreported", input_shape="unreported",
            batch="unreported", mode="unreported", frequency="unreported", fallback="unreported",
            resource_condition="unreported", model_scope="network"):
    return dict(source=source, task=task, board=board, model_scope=model_scope, mode=mode,
                frequency_mhz=frequency, precision=precision, input_shape=input_shape, batch=batch,
                gpu_ms=gpu_ms, dla_ms=dla_ms, dla_over_gpu_ms=ratio(dla_ms, gpu_ms),
                gpu_energy=gpu_energy, dla_energy=dla_energy,
                gpu_over_dla_energy=ratio(gpu_energy, dla_energy), energy_unit=energy_unit,
                energy_boundary=boundary, fallback=fallback, resource_condition=resource_condition,
                provenance=provenance)


def catalogue():
    results = []
    meta = {r["network"]: r for r in rows(RESULT / "archet_profiles.csv")}
    for r in rows(RESULT / "archet_paired.csv"):
        info = meta[r["network"]]
        results.append(profile("Archet Table IV", r["network"], f'Orin {r["board"]} {r["memory_gb"]}GB',
            gpu_ms=r["gpu_ms"], dla_ms=r["dla_ms"], gpu_energy=r["gpu_energy_mj"],
            dla_energy=r["dla_energy_mj"], energy_unit="mJ", mode=r["power_mode"],
            precision=info["precision"], input_shape=info["input_shape"], fallback=info["fallback"],
            boundary=info["power_boundary"], resource_condition=info["shared_resources"],
            provenance="latency measured on emulated target; energy inferred from estimated efficiency"))

    vgg = {r["placement"]: r for r in rows(SOURCE / "axonn_network_fig1.csv")}
    gpu, dla = vgg["GPU"], vgg["DLA"]
    results.append(profile("AxoNN Figure 1", "VGG-19", "AGX Xavier", gpu_ms=gpu["ms_per_image"],
        dla_ms=dla["ms_per_image"], gpu_energy=gpu["mj_per_image"], dla_energy=dla["mj_per_image"],
        energy_unit="mJ", boundary="depicted CPU pre/post pipeline; rails and baseline unreported",
        provenance="printed network experiment", fallback="none for the supported study networks",
        resource_condition="separate whole-network paths"))
    for r in rows(SOURCE / "axonn_operators_fig4.csv"):
        results.append(profile("AxoNN Figure 4", f'{r["operator"]} {r["tensor_label"]}', "AGX Xavier",
            gpu_ms=r["gpu_time_ms"], dla_ms=r["dla_time_ms"], gpu_energy=r["gpu_energy_mj"],
            dla_energy=r["dla_energy_mj"], energy_unit="mJ", model_scope="operator",
            input_shape=f'{r["tensor_label"]} tensor size', boundary="operator profiling; rails unreported",
            provenance="approximate chart reading", resource_condition="individual profiled operators"))
    for prefix, board in (("orin", "AGX Orin"), ("xavier", "AGX Xavier")):
        for r in rows(SOURCE / "hax_conn_table_5.csv"):
            results.append(profile("HaX-CoNN Table 5", r["network"], board,
                gpu_ms=r[f"{prefix}_gpu_ms"], dla_ms=r[f"{prefix}_dla_ms"],
                provenance="printed standalone runtimes", resource_condition="standalone; not concurrent"))
    for r in rows(SOURCE / "bang_xavier_energy.csv"):
        results.append(profile("Bang for the Buck Figure 4", "Network suite", r["board"],
            precision=r["precision"], gpu_energy=r["gpu_energy_normalized"],
            dla_energy=r["dla_target_energy_normalized"], energy_unit="normalized to Odroid-M1 NPU",
            boundary="inference path aggregate; raw rail and idle baseline unreported",
            fallback="DLA target has GPU fallback", resource_condition="GPU/DLA target may share GPU",
            provenance="published normalized values", model_scope="network suite"))
    assert len(results) == 85
    with (RESULT / "profile_library.csv").open("w", encoding="utf8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(results[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(results)
    return dict(Counter(p["source"] for p in results))


def audit():
    counts = catalogue()
    archet = rows(SOURCE / "archet_table_iv.csv")
    source_key = ("network", "target", "board", "memory_gb", "power_mode")
    assert len(archet) == len({tuple(r[k] for k in source_key) for r in archet}) == 100
    assert sum(bool(r["latency_ms"] and r["efficiency_gmac_s_w"]) for r in archet) == 90
    assert all(r["target"] == "DLA" and r["board"] == "Nano" for r in archet if not r["latency_ms"])

    static_key = ("mode", "rpa", "a", "b")
    reference = rows(HERE.parent / "jetson_orin32_service_envelope/results/steady.csv")
    baseline = {tuple(r[k] for k in static_key): r for r in reference}
    steady = rows(RESULT / "static_envelope.csv")
    assert len(steady) == 144
    steady_categories = {temp: dict(Counter(r[k] for r in steady))
                         for temp, k in (("97", "category"), ("99", "category99"))}
    baseline_checks = 0
    for r in steady:
        safe, safe99, allowed, capacity, total = map(int, (r["safe_quotas"], r["safe99_quotas"],
            r["admissible"], r["capacity_quotas"], r["total_quotas"]))
        assert 0 <= safe <= safe99 <= allowed <= capacity <= total
        if r["pair"] == "frozen" and r["power_family"] == "uniform" and r["case"].startswith("raw"):
            saved = baseline[tuple(r[k] for k in static_key)]
            properties = ("total_quotas", "capacity_quotas", "admissible", "safe_quotas", "safe99_quotas",
                          "category", "energy_avg_w", "energy_hot_c", "energy_ttp_c")
            assert all(saved[k] == r[k] for k in properties)
            baseline_checks += 1
    assert baseline_checks == 12

    variants = {(r["mode"], r["rpa"], r["pair"], r["power_family"]) for r in steady}
    histories = json.loads((RESULT / "histories.json").read_text(encoding="utf8"))
    assert len(variants) == len(histories) == 24
    assert all(h["independent_period"] == h["independent_startup"] == "safe" for h in histories)

    expected = {(*setting, flow, entry) for setting, flow, entry in product(
        variants, ("norm85", "norm95", "norm_switch", "raw_b40"), ("idle", "warm"))}
    records = rows(RESULT / "event_certificates.csv")
    event_key = ("mode", "rpa", "pair", "power_family", "flow", "entry")
    seen = {tuple(e[k] for k in event_key) for e in records}
    assert seen == expected
    for e in records:
        assert e["independent"] == e["status"]
        assert e["deadline_misses"] == e["inherited_deadline_misses"] == "0"
        assert len(e["recipe"].split("|")) == 16
        assert float(e["minimum_inclusive_slack_s"]) >= 0
        assert float(e["power_w"]) <= 40
    error = max(float(e["energy_error_j"]) for e in records)
    heat_balance_error = max(float(e["energy_conservation_error_j"]) for e in records)
    assert error < 1e-7 and heat_balance_error < 1e-7
    summary = dict(library_records_by_source=counts, archet_positions=100, archet_observed=90,
        matching_frozen_steady_controls=baseline_checks, steady_conditions=len(steady),
        steady_categories=steady_categories, certified_histories=len(histories),
        event_conditions=len(seen), distinct_recipes=len(records),
        event_status=dict(Counter(e["status"] for e in records)),
        candidate_pairs=sorted({r["pair"] for r in steady}),
        maximum_electrical_energy_error_j=error, maximum_thermal_energy_balance_error_j=heat_balance_error)
    with (RESULT / "validation.json").open("w", encoding="utf8", newline="\n") as stream:
        stream.write(json.dumps(summary, indent=2, sort_keys=True) + "\n")
    print(json.dumps(summary, indent=2, sort_keys=True))


if __name__ == "__main__":
    audit()
