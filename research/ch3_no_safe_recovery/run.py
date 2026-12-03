"""Run 45 adjacent, alternating A/B pairs on one Linux host."""
import argparse
from concurrent.futures import ProcessPoolExecutor
import json
import multiprocessing
import os
from pathlib import Path
import platform
import tarfile
from time import perf_counter

from recovery import CAP, eligible, install, recovery_deadline, recover, shortlist
from setup_runtime import DL, read, sha

HERE = Path(__file__).resolve().parent
RAW = Path(os.environ["WARM_ROOT"]).resolve()
RUNTIME = Path(os.environ["FAST_SCRATCH"]).resolve().parent
ORDER = (("A", "B"), ("B", "A"))


def write(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2, allow_nan=False)+"\n",
                   encoding="utf-8")
    tmp.replace(path)


def select_cases():
    inputs = DL/"inputs"
    levels = [(200, f"N{i:02}") for i in range(1, 13)]
    levels += [(300, code) for code in ("N02", "N08", "N12")]
    objs = {(o["deadline_ms"], o["id"]): o for o in read(inputs/"cases.json")["cases"]}
    neutral = next(o for o in read(inputs/"neutral.json")["cases"] if o["deadline_ms"] == 300)
    selected = [objs[key] for key in levels]
    for obj in [*selected, neutral]:
        assert obj["ambient"] == 35 and obj["tail_ms"] == 401
        assert obj["horizon_ticks"] == 10000*obj["windows"]+4010
        assert sha((inputs/"inputs"/obj["input"]).read_bytes()) == obj["input_sha256"]
    return selected, neutral


def dispatch(code, method, cap, dest):
    import route
    obj = CASES[code, int(os.environ["RECOVERY_DEADLINE_MS"])]
    mode = os.environ["RECOVERY_EXPERIMENT_ARM"]
    assert cap == CAP and mode in ("A", "B") and method == "Proposed"
    baseline = route.tr.paired.baseline
    native_search = route.tr.f.search

    def bounded_neutral(*args):
        log = route.tr.f.log
        safe_count = 0

        def observe(path, event, **fields):
            nonlocal safe_count
            log(path, event, **fields)
            if path == dest/"search.jsonl" and event == "certificate" and fields["point"]["status"] == "SAFE":
                safe_count += 1
                if safe_count == 3:
                    raise SystemExit(0)

        route.tr.f.log = observe
        native_search(*args)

    if obj["id"] == "NEUTRAL":
        route.tr.f.search = bounded_neutral
    with frozen.bound(route.tr, obj, frozen.REG):
        if mode == "B":
            install(route.tr, obj, dest)
        try:
            original.dispatch(code, method, cap, dest)
        finally:
            route.tr.paired.baseline = baseline
            route.tr.f.search = native_search


def run_cell(obj, arm, rep, core, order, dest):
    control = original.unit.control
    before = control.spent()
    r = control.monitored(dest, [obj["id"], "Proposed", str(CAP), str(dest)], CAP, float("inf"),
                          {"RECOVERY_DEADLINE_MS": str(obj["deadline_ms"]),
                           "RECOVERY_EXPERIMENT_ARM": arm})
    r.update(core=core, arm=arm, rep=rep, order=order, flow=obj["id"],
             case=obj["case"], deadline_ms=obj["deadline_ms"], tail_ms=obj["tail_ms"],
             horizon_ticks=obj["horizon_ticks"], input_sha256=obj["input_sha256"],
             cpu_s=control.spent()-before)
    write(dest/"receipt.json", r)
    assert r["reason"] in ("natural", "wall"), (r, (dest/"stderr.log").read_text()[-6500:])
    return r


def lane(group, core):
    control = original.unit.control
    os.sched_setaffinity(0, {core})
    control.subreaper()
    for index, obj in group:
        for rep in (1, 2, 3):
            arms = ORDER[(index+rep-1)%2]
            for pos, arm in enumerate(arms, 1):
                folder = RAW/"formal"/f'D{obj["deadline_ms"]}'/obj["id"]/f"r{rep}-{arm}"
                result = run_cell(obj, arm, rep, core, 2*(rep-1)+pos, folder)
                print(obj["deadline_ms"], obj["id"], rep, arm, result["reason"],
                      round(result["wall"], 3), flush=True)
    return control.spent()


def policy_gate():
    def event(i, t, peak, J, status="HOT", slack=0):
        return dict(t=t, point=dict(plan=str(i), status=status, peak=peak, J=J, slack=slack))
    points = [event(1, 1, 82, 9), event(2, 4, 81, 9), event(3, 3, 81, 9),
              event(4, 2, 81, 10), event(5, 1, 81, 8), event(6, 55, 80.1, 1),
              event(7, 1, 80.1, 1, "OUT_OF_MODEL"), event(8, 1, 80.1, 1, slack=-.1),
              event(9, 1, 80.1, 1, "UNRESOLVED"), event(0, 3, 81, 9)]
    groups = {key: key.encode() for key in "1234567890"}
    groups["0"] = groups["5"]
    selected = shortlist(points, groups.__getitem__, 55)
    assert [e["point"]["plan"] for e, _ in selected] == ["5", "3", "2"]
    assert shortlist([event(2, 3, 81, 9), event(1, 3, 81, 9)], groups.__getitem__, 55)[0][0]["point"]["plan"] == "1"
    assert not shortlist([points[5], points[6], points[7], points[8]], groups.__getitem__, 60)
    assert recovery_deadline(101.5, 100) == 106.5 and recovery_deadline(155.01, 100) == 160
    return dict(ranking=True, dedup=True, limit=3, out_of_model_rejected=True,
                negative_slack_rejected=True, unresolved_rejected=True, split_exclusive=True,
                early_budget=True, late_budget=True)


def safe_gate(obj, core):
    import route
    paths = {arm: RAW/"preflight"/f"safe-{arm}" for arm in ("A", "B")}
    for index, (arm, path) in enumerate(paths.items()):
        run_cell(obj, arm, 1, core, index+1, path)
    signatures = {}
    for arm, path in paths.items():
        search = original.unit_log(path/"search.jsonl")
        refine = original.unit_log(path/"refine.jsonl")
        points = lambda rows: [e["point"] for e in rows if e["event"] == "certificate"]
        assert any(e["status"] == "SAFE" for e in points(search))
        assert any(e["event"] == "certificate" and e["stage"].endswith("/direct") for e in refine)
        assert not (path/"recovery.jsonl").exists()
        signatures[arm] = (points(search), points(refine))
    assert signatures["A"] == signatures["B"], tuple(map(len, signatures["A"]))
    return dict(equal_certificates=True, search=len(signatures["A"][0]), refine=len(signatures["A"][1]),
                sha256=sha(route.tr.f.raw(signatures["A"])))


def hot_gate(obj):
    import route
    tr = route.tr
    dest = RAW/"preflight"/"hot"
    folder = dest/"search/physical/evidence"/obj["case"]
    folder.mkdir(parents=True)
    with tarfile.open(RUNTIME/"gate-N10.tar.xz") as pack:
        before = sorted(n for n in pack.getnames() if n.endswith("/before/certificate.json"))[0]
        prefix = before.removesuffix("certificate.json")
        body = pack.extractfile(before).read()
        old = json.loads(body)
        point = tr.m.endpoint(old)
        assert eligible(point)
        evidence = folder/point["plan"]
        evidence.mkdir()
        for name in ("plan.json", "certificate.json", "trace.npz"):
            (evidence/name).write_bytes(pack.extractfile(prefix+name).read())
        expected = json.loads(pack.extractfile(prefix.replace("/before/", "/after/")+"certificate.json").read())
    f = tr.f
    f.ORIGIN = tr.m.CLOCK = perf_counter()
    (dest/"search.jsonl").write_bytes(f.raw(dict(event="certificate", t=0, point=point))+b"\n")
    (dest/"delivery.jsonl").write_bytes(f.raw(dict(stream="search", plan=point["plan"], logged_t=0, t=0))+b"\n")
    start = perf_counter()
    end = recovery_deadline(start, f.ORIGIN)
    with frozen.bound(tr, obj, frozen.REG):
        rc = f.worker(recover, (tr, obj, dest, folder, start, end), end)
    log = original.unit_log(dest/"recovery.jsonl")
    assert rc["rc"] == 0 and log[-1]["event"] == "finish"
    assert log[-1]["best"] == expected["plan_sha256"] and log[-1]["t"] < end-f.ORIGIN
    return dict(plan_before=point["plan"], plan_after=log[-1]["best"],
                before_peak_C=point["peak"], after_peak_C=max(expected["metrics"]["peak_hi"]),
                completed_s=log[-1]["t"], cap_s=5)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("preflight", "formal"))
    args = parser.parse_args()
    global original, frozen, CASES
    import sys
    sys.path.insert(0, str(DL))
    import run_deadline as frozen
    original = frozen.original
    selected, neutral = select_cases()
    CASES = {(o["id"], o["deadline_ms"]): o for o in [*selected, neutral]}
    RAW.mkdir(parents=True, exist_ok=True)
    proof = RAW/"preflight.json"
    proof_files = [HERE/name for name in ("run.py", "recovery.py", "setup_runtime.py")]
    sources = {p.name: sha(p.read_bytes()) for p in proof_files}
    if args.mode == "formal":
        assert read(proof)["sources"] == sources and read(proof)["passed"]
        (RAW/"issued.lock").touch(exist_ok=False)
        # Separate warm files only. Both phases use the same frozen stack.
        warm = RAW/"formal-init"
        warm.mkdir()
    else:
        warm = RAW/"gate-init"
        warm.mkdir()
    initial = perf_counter()
    allowed = os.sched_getaffinity(0)
    cores = original.cores()
    assert cores
    original.unit = original.load_runtime(warm)
    verifier = original.unit.warm
    setup = read(RUNTIME/"setup.json")

    def verify_driver():
        budget = verifier.PREV/"results/budget.json"
        expected = dict(read(budget)["setup"]["sources"])
        # Keep the published source hashes and verify the locally built binary.
        expected["m6a_global_frequency_mapping/dp.so"] = setup["dp_sha256"]
        for name, digest in expected.items():
            assert sha((verifier.FROZEN/"driver"/name).read_bytes()) == digest, name
        return len(expected)

    verifier.verify_driver = verify_driver
    original.prepare(warm, cores)
    import route
    route.tr.main = dispatch
    os.sched_setaffinity(0, allowed)
    prep = original.unit.control.spent()
    if args.mode == "preflight":
        policy = policy_gate()
        os.sched_setaffinity(0, {cores[0]})
        original.unit.control.subreaper()
        safe = safe_gate(neutral, cores[0])
        hot = hot_gate(CASES["N10", 200])
        write(proof, dict(passed=True, policy=policy, safe=safe, hot=hot, sources=sources,
                          wall_s=perf_counter()-initial, cpu_s=original.unit.control.spent(),
                          runtime=read(RUNTIME/"setup.json")))
        print("Preflight passed", flush=True)
        return
    start = perf_counter()
    assert len(selected)*6 == 90
    groups = [list(enumerate(selected))[j::len(cores)] for j in range(len(cores))]
    with ProcessPoolExecutor(len(cores), mp_context=multiprocessing.get_context("fork")) as pool:
        futures = [pool.submit(lane, group, core) for group, core in zip(groups, cores, strict=True)]
        cpu = [job.result() for job in futures]
    wall = perf_counter()-start
    import numpy
    import numba
    import scipy
    cpu_model = next((s.split(":", 1)[1].strip() for s in Path("/proc/cpuinfo").read_text().splitlines()
                      if s.startswith("model name")), platform.machine())
    write(RAW/"resources.json", dict(formal_runs=90, nominal_s=5400, elapsed_s=wall,
          per_lane_cpu_s=cpu, formal_cpu_s=original.unit.control.spent()-prep,
          preparation_s=start-initial, preparation_cpu_s=prep,
          cores=cores, cpu_model=cpu_model, host=platform.node(), platform=platform.platform(),
          python=platform.python_version(), numpy=numpy.__version__, scipy=scipy.__version__,
          numba=numba.__version__, commit=os.environ.get("GITHUB_SHA"),
          github_run_id=os.environ.get("GITHUB_RUN_ID"), sources=sources))


if __name__ == "__main__":
    main()
