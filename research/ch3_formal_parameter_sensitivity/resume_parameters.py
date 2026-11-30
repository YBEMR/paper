"""Resume only units not issued before the 2026-11-30 WSL storage interruption."""
import argparse
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import hashlib
import json
import os
import subprocess
import time
import traceback

import run_parameters as run
from settings import SETTINGS

ROOT = run.formal.BASE
SOURCE = "a458875669cc6083a1d7b9687f40fed45b2c73d3"
NAMES = tuple(SETTINGS)


def read(path):
    return json.loads(path.read_bytes())


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf8")
    tmp.replace(path)


def registered():
    rows = []
    for index, item in enumerate(read(run.HERE / "config/inputs.json")):
        for repeat in (1, 2, 3):
            start = index + 5 * (repeat - 1)
            direction = -1 if repeat == 2 else 1
            for j in range(len(NAMES)):
                name = NAMES[(start + direction * j) % len(NAMES)]
                rows.append(dict(case=item["id"], arm=name, rep=repeat, order=(repeat-1)*len(NAMES)+j+1,
                                 core_group=index % 6))
    return rows


def directory(row):
    return ROOT / "formal" / row["case"] / f"r{row['rep']}-{row['arm']}"


def census(cores):
    closed, interrupted, pending = [], [], []
    rows = registered()
    expected = {directory(r) for r in rows}
    for entry in (ROOT / "formal").glob("*/r*"):
        assert entry in expected, entry
    for row in rows:
        dest = directory(row)
        receipt = dest / "receipt.json"
        if not dest.exists():
            pending.append(row)
            continue
        try:
            value = read(receipt)
        except (OSError, ValueError):
            interrupted.append(dict(**row, exclusion="storage_interruption",
                                    had_receipt_file=receipt.exists(), names=sorted(p.name for p in dest.iterdir())))
            continue
        assert all(value[k] == row[k] for k in ("case","arm","rep","order"))
        assert value["core"] == cores[row["core_group"]]
        assert value["bound"] == 60 and value["reason"] in ("natural","wall")
        closed.append(dict(**row, receipt_sha256=hashlib.sha256(receipt.read_bytes()).hexdigest(),
                           start=value["start"], wall=value["wall"], cpu_s=value["cpu_s"]))
    assert len(closed) + len(interrupted) + len(pending) == len(rows) == 504
    return dict(closed=closed, interrupted=interrupted, pending=pending)


def lane(items):
    for row in items:
        code, arm, repeat, order = (row[k] for k in ("case","arm","rep","order"))
        dest = directory(row)
        assert not dest.exists(), dest
        result = run.formal.monitored(code, arm, repeat, dest, row["core"], order)
        print(code, repeat, arm, result["reason"], round(result["wall"], 2), flush=True)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("inspect","resume"))
    parser.add_argument("--recovery-commit")
    args=parser.parse_args()
    assert (ROOT/"issued.lock").is_file() and not (ROOT/"formal_account.json").exists()
    cores = run.formal.cores()
    assert len(cores) == 6 and cores == read(ROOT/"preparation_account.json")["cores"]
    audit = census(cores)
    print({k:len(v) for k,v in audit.items()}, flush=True)
    if args.action == "inspect":
        return
    proof=read(ROOT/"admission_pass.json")
    assert set(proof["qualified"]) == set(SETTINGS)
    assert proof["sha256"] == {name:run.digest(run.HERE/name) for name in run.SOURCE_FILES}
    repo=run.HERE.parents[1]
    for name in (*run.SOURCE_FILES,"config/admission_pass.json","resume_parameters.py"):
        commit=args.recovery_commit if name=="resume_parameters.py" else SOURCE
        expected=subprocess.check_output(["git","-C",str(repo),"show",
            commit+":"+(run.HERE/name).relative_to(repo).as_posix()])
        assert expected == (run.HERE/name).read_bytes()
    guard=ROOT/"recovery-20261130"
    guard.mkdir(exist_ok=False)
    start=time.perf_counter()
    for row in audit["interrupted"]:
        write(directory(row)/"blocked.json",row)
    write(guard/"census.json",dict(**audit,source=SOURCE,recovery_commit=args.recovery_commit,
                                  boot_id=Path("/proc/sys/kernel/random/boot_id").read_text().strip()))
    original=os.sched_getaffinity(0)
    run.prepare(guard,cores)
    control=run.formal.unit.control
    prep=control.spent()
    os.sched_setaffinity(0,original)
    write(guard/"recovery_preparation.json",dict(cpu_s=prep,wall_s=time.perf_counter()-start,cores=cores))
    start=time.perf_counter()
    errors={}
    for start_case in (0,6):
        cases=run.formal.unit.CASES[start_case:start_case+6]
        blocks=[[dict(**r,core=cores[r["core_group"]]) for r in audit["pending"] if r["case"]==case] for case in cases]
        with ProcessPoolExecutor(6,mp_context=run.formal.FORK) as pool:
            jobs={case:pool.submit(lane,items) for case,items in zip(cases,blocks) if items}
            for case,future in jobs.items():
                try:
                    future.result()
                except Exception:
                    errors[case]=traceback.format_exc()
    if errors:
        write(guard/"errors.json",errors)
        raise RuntimeError(errors)
    post_cpu=control.spent()-prep
    first=audit["closed"]
    elapsed0=max(r["start"]+r["wall"] for r in first)-min(r["start"] for r in first)
    for row in first:
        receipt=directory(row)/"receipt.json"
        assert hashlib.sha256(receipt.read_bytes()).hexdigest()==row["receipt_sha256"]
    assert all((directory(row)/"receipt.json").is_file() for row in audit["pending"])
    write(ROOT/"formal_account.json",dict(source=SOURCE,recovery_commit=args.recovery_commit,cores=cores,
        registered=504,nominal=30240,errors=errors,
        pre_reboot_receipts=len(first),resumed_receipts=len(audit["pending"]),storage_interrupted=len(audit["interrupted"]),
        interrupted_reserved_s=60*len(audit["interrupted"]),cpu_s=sum(r["cpu_s"] for r in first)+post_cpu,
        cpu_s_incomplete_observations_excluded=True,elapsed_parallel_s=elapsed0+time.perf_counter()-start,
        pre_reboot_elapsed_s_minimum=elapsed0,recovery_elapsed_s=time.perf_counter()-start))


if __name__=="__main__":
    main()
