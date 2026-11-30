"""Archive closed observations and verify every logged physical delivery."""
import argparse
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import resource
import sys
import tarfile
import time

from bindings import variant
from settings import SETTINGS

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "ch3_formal_energy_evaluation"))
import formal_data as data
import collect_formal as frozen
from physical_archive import verify_archive

OUT = HERE / "results"
data.OUT = OUT
data.TABLES = OUT / "tables"
CASE_BY_ID = {r["id"]: r for r in data.CASES}


def deliveries(directory, case, arm, receipt, physical):
    return variant(frozen.deliveries, [
        ('assert arm == "Proposed" and stage.endswith("/direct")', 'assert stage.endswith("/direct")', 1),
        ('guard = 55 if arm == "Proposed" and any(', 'guard = split if any(', 1),
        ('min(55, eligible_end)', 'min(split, eligible_end)', 1),
        ('stage=stage, logged_t=event["t"]', 'stage=stage, width=event.get("width"), rank=event.get("rank"), logged_t=event["t"]', 1),
    ], {"split": SETTINGS[arm].split}, None)(directory, case, arm, receipt, physical)


def recovery_keys(root):
    path = root / "recovery-20261130/census.json"
    return {(r["case"], r["arm"], r["rep"]) for r in data.read_json(path)["pending"]} if path.is_file() else set()


archive_flow = variant(frozen.archive_flow, [
    ('receipts = sorted(source.glob("*/receipt.json"), key=lambda p: read_json(p)["order"])',
     'receipts = sorted((p for p in source.glob("*/receipt.json") if not (p.parent / "blocked.json").is_file()), key=lambda p: read_json(p)["order"])', 1),
    ('    prior_end = 0.', '    prior_end = 0.\n    period = None\n    recovered = recovery_keys(root)', 1),
    ('        assert d.name ==', '        current_period = (code, arm, rep) in recovered\n        if current_period != period:\n            period = current_period\n            prior_end = 0.\n        assert d.name ==', 1),
    ('        meta = dict(case=code, arm=arm, rep=rep)', '        meta = dict(case=code, arm=arm, rep=rep, cohort="resumed" if current_period else "original")', 1),
    ('"search/run.json", "map*/events.jsonl"', '"search/run.json", "map*/events.jsonl", "map*/handoff/*.json"', 1),
], {"deliveries": deliveries, "ARMS": tuple(SETTINGS), "OUT": OUT, "recovery_keys": recovery_keys}, None)


def collect(root, code):
    result = archive_flow(root, CASE_BY_ID[code])
    folder = OUT / "physical" / code
    verified = verify_archive(folder)
    data.dump(folder / "verification.json", verified)
    print(code, "archived and verified", flush=True)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("raw", type=Path)
    args = parser.parse_args()
    start = time.perf_counter()
    cpu = time.process_time()
    raw = args.raw
    closed = data.read_json(raw / "formal_account.json")
    assert not closed["errors"]
    outputs = [[] for _ in range(5)]
    with ProcessPoolExecutor(max_workers=3) as pool:
        jobs = [pool.submit(collect, raw, code) for code in CASE_BY_ID]
        for future in jobs:
            for target, rows in zip(outputs, future.result()):
                target.extend(rows)
    cells, certificates, steps, snapshots, failures = outputs
    seen = {(r["case"], r["arm"], r["rep"]) for r in cells}
    assert len(seen) == len(cells)
    blocked = []
    for code in CASE_BY_ID:
        for name in SETTINGS:
            for rep in range(1, 4):
                key = code, name, rep
                if key in seen:
                    continue
                entry = raw / "formal" / code / f"r{rep}-{name}" / "blocked.json"
                blocked.append(data.read_json(entry))
    for name, rows in zip(("cells", "certificates", "steps", "snapshots", "failures"), outputs):
        data.table(name, rows, ("case", "arm", "rep", "outcome"))
    data.table("blocked", blocked, ("case", "arm", "rep", "order"))
    assert len(cells) + len(blocked) == 504 and len(snapshots) == 5 * len(cells)
    assert all(r["stop"] in ("natural", "wall") for r in cells)
    for source in raw.glob("preflight-*"):
        for relative in ("preparation_account.json", "probe.json", "admission/*/receipt.json",
                         "admission/*/stderr.log", "admission/*/bindings.json", "admission/*/fixed_gate.json",
                         "admission/*/default_regression.json", "admission/*/search.jsonl", "admission/*/refine.jsonl",
                         "admission/*/parameters.jsonl"):
            for path in source.glob(relative):
                frozen.archive_file(path, OUT / "audit" / (path.relative_to(raw).as_posix()+".gz"))
    recovery = raw / "recovery-20261130"
    if recovery.is_dir():
        for path in recovery.glob("*.json"):
            frozen.archive_file(path, OUT / "audit" / (path.relative_to(raw).as_posix() + ".gz"))
        for row in blocked:
            interrupted = raw / "formal" / row["case"] / f"r{row['rep']}-{row['arm']}"
            target = OUT / "interrupted" / row["case"] / (interrupted.name + ".tar.gz")
            target.parent.mkdir(parents=True, exist_ok=True)
            with tarfile.open(target, "w:gz", compresslevel=5) as archive:
                for path in sorted(interrupted.rglob("*")):
                    if path.is_file() and path.suffix in (".json", ".jsonl", ".log", ".npz"):
                        archive.add(path, arcname=path.relative_to(interrupted).as_posix(), recursive=False)
    for path in (raw / "formal").glob("*/account.json"):
        frozen.archive_file(path, OUT / "audit" / (path.relative_to(raw).as_posix()+".gz"))
    data.dump(OUT / "budget.json", dict(registered=504, nominal_core_seconds=30240, started=len(cells),
        blocked=len(blocked), charged_s=sum(row["charged_s"] for row in cells),
        cell_cpu_s=sum(row["cpu_s"] for row in cells), formal=closed,
        preparation=data.read_json(raw / "preparation_account.json"),
        archive_wall_s=time.perf_counter()-start, archive_cpu_s=time.process_time()-cpu+
        sum(resource.getrusage(resource.RUSAGE_CHILDREN)[:2])))


if __name__ == "__main__":
    main()
