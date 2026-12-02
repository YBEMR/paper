"""Run the existing direct thermal frequency pass on fixed historical schedules."""
import argparse
from contextlib import contextmanager, nullcontext
import os
from pathlib import Path
import platform
import resource
import signal
import sys
from time import perf_counter, sleep
from types import SimpleNamespace

import numpy as np

from archive import (FORMAL, RESTORE, SOURCES, mapping, read, restore_formal, restore_witness,
                     sha, sha_file, write)


def load_stack(runtime, sources, work):
    scratch = runtime / "scratch"
    driver = runtime / "transfer/driver"
    os.environ.update(
        U1_NT=str(scratch / "nt"), U1_FOUR=str(scratch / "four"), U1_THREE=str(scratch / "three"),
        U1_OUT=str(work / "runtime"), GEN=str(scratch / "nt"),
    )
    sys.path.insert(0, str(runtime / "site"))
    for directory in ("ch3_integrated_quality_v3", "ch3_direct_thermal_final"):
        sys.path.insert(0, str(driver / directory))
    import hot
    hot.m.RUN = hot.m.u2.stack()
    import cold_cell
    assert cold_cell.m is hot.m and cold_cell.f is hot.f
    assert (driver / "ch3_direct_thermal_final/cold_cell.py").read_bytes() == (
        sources / "ch3_direct_thermal_final/cold_cell.py").read_bytes()
    assert (driver / "ch3_integrated_quality_v3/hot.py").read_bytes() == (
        sources / "ch3_integrated_quality_v3/hot.py").read_bytes()
    for study in SOURCES:
        sys.path.insert(0, str(sources / f"ch3_formal_{study}_evaluation"))
    return hot, cold_cell


@contextmanager
def bind(hot, item, sources):
    obj = item["object"]
    route = SimpleNamespace(m=hot.m)
    registry = sources / item["registry"] if "registry" in item else hot.m.u2.REG
    if item["study"] == "deadline":
        from deadline_adapter import bound
        adapter = bound(route, obj, registry)
    elif item["study"] == "task_mix":
        from mix_adapter import bound
        adapter = bound(route, obj, registry)
    else:
        adapter = nullcontext()
    saved = hot.m.u2.REG, hot.m.RUN[0].REG, hot.m.build
    try:
        if item["study"] == "ambient":
            from ambient_physics import install
            hot.m.u2.REG = hot.m.RUN[0].REG = registry
            install(route, obj["ambient"])
        with adapter:
            yield
    finally:
        hot.m.u2.REG, hot.m.RUN[0].REG, hot.m.build = saved


def evidence(folder):
    plan = read(folder / "plan.json")
    certificate = read(folder / "certificate.json")
    assert sha((folder / "plan.json").read_bytes().strip()) == certificate["plan_sha256"]
    return plan, certificate, dict(plan_sha256=certificate["plan_sha256"],
        plan_file_sha256=sha_file(folder / "plan.json"), certificate_sha256=sha_file(folder / "certificate.json"),
        trace_file_sha256=sha_file(folder / "trace.npz"), mapping_sha256=sha(mapping(plan)))


def verify_model(eng, seed):
    _, _, certificate, trace = seed
    assert eng.p.horizon == trace[-1, 1]
    np.testing.assert_allclose(eng.p.initial, trace[0, 14:18], rtol=0, atol=1e-10)
    assert certificate["metrics"]["min_deadline_slack_ms"] >= 0


def check_replay(reproduced, old, trace, old_trace):
    assert reproduced["plan_sha256"] == old["plan_sha256"]
    assert list(map(tuple, reproduced["switches"])) == list(map(tuple, old["switches"]))
    assert reproduced["E35_exact"] == old["E35_exact"]
    assert reproduced["metrics"].keys() == old["metrics"].keys()
    for key, value in old["metrics"].items():
        if key == "status":
            assert value == reproduced["metrics"][key]
        else:
            np.testing.assert_allclose(reproduced["metrics"][key], value, rtol=0, atol=2e-10)
    np.testing.assert_array_equal(trace[:, :14], old_trace[:, :14])
    np.testing.assert_allclose(trace[:, 14:], old_trace[:, 14:], rtol=0, atol=2e-10)


def outcome(before, after, events):
    if after is None:
        return "timing_failure" if events and events[-1]["kind"] == "illegal_post" else "no_dp_path"
    a, b = before["metrics"], after["metrics"]
    if b["min_deadline_slack_ms"] < 0:
        return "timing_failure"
    if b["status"] == "SAFE":
        return "recovered" if a["status"] == "HOT" else "safe"
    if b["status"] == "OUT_OF_MODEL":
        return "out_of_model"
    if b["status"] != "HOT":
        return "unresolved_certificate"
    if max(b["peak_hi"]) < max(a["peak_lo"]):
        return "cooler_hot"
    if max(b["peak_lo"]) > max(a["peak_hi"]):
        return "warmer_hot"
    return "no_resolved_peak_change"


def run_item(hot, cold, item, sources, seed_dir, dest, start, gate=False):
    f, m = hot.f, hot.m
    m.CLOCK = f.ORIGIN = start
    stages = {}
    obj = item["object"]
    with bind(hot, item, sources):
        t = perf_counter()
        plan, previous, before_hashes = evidence(seed_dir)
        historical = item["historical"]
        for field in ("plan_file_sha256", "certificate_sha256"):
            assert before_hashes[field] == historical[field]
        if previous["metrics"]["status"] == "HOT":
            eng, flow, seed = hot.handoff(obj, dest / "handoff", seed_dir, m.endpoint(previous))
        else:
            safe_root = dest / "safe_reference"
            safe_root.mkdir()
            (safe_root / previous["plan_sha256"]).symlink_to(seed_dir, target_is_directory=True)
            eng, flow, seed = f.handoff(obj, dest / "handoff", safe_root, m.endpoint(previous))
        verify_model(eng, seed)
        before_hashes["trace_sha256"] = sha(seed[3].tobytes())
        assert before_hashes["trace_sha256"] == historical["trace_sha256"]
        stages["handoff_s"] = perf_counter()-t

        if gate:
            t = perf_counter()
            d, tr = eng.cert(*seed[:2])
            check_replay(d, previous, tr, seed[3])
            stages["seed_recertify_s"] = perf_counter()-t
        native_cert = eng.cert
        records = []
        delivered = {}

        def certify(*args, **kwargs):
            t = perf_counter()
            d, tr = native_cert(*args, **kwargs)
            stages["certify_rebuild_write_s"] = perf_counter()-t
            stages["continuous_kernel_s"] = d["cert_s"]
            delivered.update(certificate=d, trace=tr, written_s=perf_counter()-start)
            return d, tr

        eng.cert = certify
        t = perf_counter()
        incumbent = cold.direct(eng, flow, seed, dest, lambda event, **fields:
                                records.append(dict(event=event, t=perf_counter()-start, **fields)))
        stages["direct_total_s"] = perf_counter()-t

    native_log = f.readlog(dest / "events.jsonl")
    stages["device_dp_s"] = sum(r["elapsed_s"] for r in native_log if r["kind"] == "dp")
    stages["post_replay_cert_write_s"] = sum(r["elapsed_s"] for r in native_log if r["kind"] == "physical")
    d = delivered.get("certificate")
    changes, after_hashes, after_path = [], None, None
    if d is not None:
        after_path = Path("direct/evidence") / obj["case"] / d["plan_sha256"]
        new_plan, disk_cert, after_hashes = evidence(dest / after_path)
        assert f.raw(d) == f.raw(disk_cert)
        assert mapping(new_plan) == mapping(plan), "request device mapping changed"
        assert hot.valid(delivered["trace"], eng.p.horizon)
        after_hashes["trace_sha256"] = sha(delivered["trace"].tobytes())
        for slot, (old, new) in enumerate(zip(plan["rows"], new_plan["rows"], strict=True)):
            if old[1] != new[1]:
                changes.append(dict(request=slot//3, stage=("pre", "main", "post")[slot%3],
                                    device=old[0], old=old[1], new=new[1]))
    else:
        assert native_log and native_log[-1]["kind"] in ("dp", "illegal_post")
        if native_log[-1]["kind"] == "dp":
            assert any(not device["finite"] for device in native_log[-1]["stats"])
    category = outcome(previous, d, native_log)
    if item.get("expected"):
        expected = item["expected"]
        assert category == "recovered" and d["plan_sha256"] == expected["plan_sha256"]
        assert abs(d["metrics"]["E_J"] - expected["metrics"]["E_J"]) < 2e-10
        np.testing.assert_allclose(d["metrics"]["peak_hi"], expected["metrics"]["peak_hi"], rtol=0, atol=2e-10)
    return dict(id=item["id"], category=category, before=previous, after=d,
                before_hashes=before_hashes, after_hashes=after_hashes,
                after_path=str(after_path) if after_path else None, map_unchanged=True if d else None,
                input_sha256=obj["input_sha256"], horizon_ticks=obj["horizon_ticks"], ambient=obj["ambient"],
                changed_requests=changes, cert_written_s=delivered.get("written_s"), stages=stages,
                incumbent=incumbent, events=records, native_log=native_log)


def execute(hot, cold, item, sources, work, out, cap=None):
    start = perf_counter()
    dest = out / ("preflight" if cap is None else "formal") / item["id"]
    seed = work / "seeds" / item["id"]
    dest.mkdir(parents=True)
    receipt = dest / "receipt.json"
    if cap is None:
        result = run_item(hot, cold, item, sources, seed, dest, start, gate=True)
        write(receipt, result)
        return dict(id=item["id"], wall_s=perf_counter()-start, category=result["category"])

    pid = os.fork()
    if pid == 0:
        try:
            signal.setitimer(signal.ITIMER_REAL, max(0.0001, start+cap-perf_counter()))
            result = run_item(hot, cold, item, sources, seed, dest, start)
            write(receipt, result)
            # Only a fully written atomic receipt followed by a timely marker counts.
            write(dest / "delivery.json", dict(elapsed_s=perf_counter()-start))
        except BaseException:
            import traceback
            (dest / "error.log").write_text(traceback.format_exc(), encoding="utf8")
            os._exit(1)
        os._exit(0)

    while True:
        child, status, usage = os.wait4(pid, os.WNOHANG)
        if child:
            break
        remaining = start+cap-perf_counter()
        if remaining <= 0:
            try:
                os.kill(pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            _, status, usage = os.wait4(pid, 0)
            break
        sleep(min(0.01, remaining))
    elapsed = perf_counter()-start
    end = dest / "delivery.json"
    valid_end = end.exists() and read(end)["elapsed_s"] <= cap
    if os.WIFEXITED(status) and os.WEXITSTATUS(status) not in (0,):
        raise RuntimeError((item["id"], (dest / "error.log").read_text()))
    return dict(id=item["id"], cap_s=cap, wall_s=elapsed, charged_s=min(cap, elapsed),
                supervisor_overhead_s=max(0, elapsed-cap), cpu_s=usage.ru_utime+usage.ru_stime,
                category=read(receipt)["category"] if valid_end else "timeout",
                delivery_s=read(end)["elapsed_s"] if valid_end else None)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("sources", type=Path)
    cli.add_argument("runtime", type=Path)
    cli.add_argument("work", type=Path)
    cli.add_argument("output", type=Path)
    cli.add_argument("mode", choices=["prepare", "preflight", "formal"])
    args = cli.parse_args()
    sources, runtime, work, out = (getattr(args, n).resolve() for n in ("sources", "runtime", "work", "output"))
    if args.mode == "prepare":
        restore_formal(sources, work, out)
        return

    startup = perf_counter()
    os.sched_setaffinity(0, {min(os.sched_getaffinity(0))})
    hot, cold = load_stack(runtime, sources, work)
    selected = read(out / "selection.json")
    if args.mode == "preflight":
        witness = restore_witness(sources / "ch3_direct_thermal_completion", hot.m.u2.REG, work, out)
        gates = [next(x for x in selected if x["id"] == "safe-gate"), witness]
        times = [execute(hot, cold, item, sources, work, out) for item in gates]
        assert times[0]["category"] == "safe" and times[1]["category"] == "recovered"
        write(out / "preflight.json", dict(gates=times, seconds=perf_counter()-startup))
        return

    assert [r["category"] for r in read(out / "preflight.json")["gates"]] == ["safe", "recovered"]
    jobs = [item for item in selected if item["id"] != "safe-gate"]
    assert len(jobs) <= 18 and not (out / "formal").exists()
    init_s = perf_counter()-startup
    start = perf_counter()
    ledger = []
    for item in jobs:
        remaining = 360-(perf_counter()-start)
        if remaining <= 0:
            break
        ledger.append(execute(hot, cold, item, sources, work, out, min(20, remaining)))
        print(item["id"], ledger[-1]["category"], round(ledger[-1]["wall_s"], 3), flush=True)
    assert len(jobs) == len(ledger)
    import numba
    import scipy
    write(out / "resources.json", dict(formal_algorithm=FORMAL, restore_commit=RESTORE,
        source_archives={k: v[0] for k,v in SOURCES.items()}, wall_limit_per_candidate_s=20,
        total_limit_s=360, formal_wall_s=perf_counter()-start, stack_init_s=init_s, runs=ledger,
        numpy=np.__version__, scipy=scipy.__version__, numba=numba.__version__, python=platform.python_version(),
        host=platform.machine(), core=list(os.sched_getaffinity(0)),
        dp_binary_sha256=sha_file(runtime/"transfer/driver/m6a_global_frequency_mapping/dp.so")))


if __name__ == "__main__":
    main()
