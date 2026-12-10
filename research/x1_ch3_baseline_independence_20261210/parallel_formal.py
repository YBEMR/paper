"""Run identical fixed-v3 workers on dedicated lanes, with both arms serial per case."""
import argparse
import ctypes
import gzip
import hashlib
import json
import os
import subprocess
import sys
from time import perf_counter

from run_audit import HERE, META, save, study


CORES = (2, 4, 6, 8, 10)
RUNNER = HERE / "run_audit.py"
OUT = HERE / "results_v3_parallel/formal"
METHODS = ("cauws", "niknafs")


def pin(core):
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.GetCurrentProcess.restype = ctypes.c_void_p
    kernel.SetProcessAffinityMask.argtypes = (ctypes.c_void_p, ctypes.c_size_t)
    kernel.SetProcessAffinityMask.restype = ctypes.c_int
    if not kernel.SetProcessAffinityMask(kernel.GetCurrentProcess(), 1 << core):
        raise ctypes.WinError(ctypes.get_last_error())


def evaluate(tag, case, expected, method, core):
    file = OUT / method / f"{tag}.json.gz"
    budget = META["native_search_budget_s"]
    hashes = {p: hashlib.sha256((HERE / p).read_bytes()).hexdigest()
              for p in ("independent.py", "run_audit.py", "protocol.json", "runtime_files.json")}
    payload = dict(tag=tag, case=case, expected=expected, method=method, budget_s=budget, hashes=hashes)
    if file.exists():
        result = json.loads(gzip.decompress(file.read_bytes()))
        if any(result.get(k) != value for k, value in payload.items()) or result["lane_logical_cpu"] != core:
            raise ValueError(f"Incompatible existing receipt: {file}")
        return
    start = perf_counter()
    try:
        child = subprocess.run([sys.executable, "-X", "utf8", str(RUNNER), "--worker"],
                               input=json.dumps(payload), text=True, encoding="utf-8",
                               capture_output=True, timeout=budget+45)
        result = json.loads(child.stdout) if child.returncode == 0 else dict(
            payload, status="program_error", diagnostic=child.stderr[-4000:])
    except subprocess.TimeoutExpired:
        result = dict(payload, status="process_timeout")
    result.update(process_wall_s=perf_counter()-start, lane_logical_cpu=core,
                  execution="fixed_affinity_5_lanes")
    save(file, result)
    print(tag, method, result["status"], result.get("J"), round(result["process_wall_s"], 2), flush=True)


def lane(index):
    core = CORES[index]
    pin(core)
    cases = study("formal")
    for tag, case, expected in cases[index::len(CORES)]:
        for method in METHODS:
            evaluate(tag, case, expected, method, core)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lane", type=int, choices=range(len(CORES)))
    args = parser.parse_args()
    if args.lane is not None:
        lane(args.lane)
    else:
        if os.name != "nt" or (os.cpu_count() or 0) <= max(CORES):
            raise RuntimeError("The registered parallel run requires the Windows study host and twelve logical CPUs")
        runners = [subprocess.Popen([sys.executable, "-X", "utf8", __file__, "--lane", str(i)])
                   for i in range(len(CORES))]
        statuses = [process.wait() for process in runners]
        if any(statuses):
            raise SystemExit(f"Worker lane errors: {statuses}")
