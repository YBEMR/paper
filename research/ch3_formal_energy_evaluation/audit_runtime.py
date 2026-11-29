"""Inspect the exact frozen Python/native modules resolved by the formal WSL stack."""
import hashlib
import json
import os
from pathlib import Path
import platform
import resource
import sys
import time
from run_formal import BASE, HERE, cores, load_runtime

def main():
    start = time.perf_counter()
    effective = sorted(os.sched_getaffinity(0))
    physical = cores()
    temporary = BASE / "runtime-audit"
    temporary.mkdir(exist_ok=True, parents=True)
    os.environ.update(U1_OUT=str(temporary/"scratch"), M1G_RAW=str(temporary/"template"),
                      NUMBA_CACHE_DIR=str(temporary/"jit"))
    unit = load_runtime(temporary)
    import transfer
    transfer.init()
    from simplified import expand
    import adapter
    import literature
    import numba
    import numpy as np
    import scipy
    bench = unit.load_bench()
    import route
    active = sys.modules["experiment"]
    assert bench.m is transfer.m and route.FROZEN_MAIN is transfer.main
    pin = json.loads((HERE/"config/source_audit.json").read_bytes())
    expected = {x["path"]:x["blob"] for x in pin["objects"]}
    files = []
    def record(path, blob, role):
        path = Path(path)
        data = path.read_bytes()
        git_blob = hashlib.sha1(f"blob {len(data)}\0".encode() + data).hexdigest()
        checkout = data.replace(b"\r\n",b"\n")
        normalized_blob = hashlib.sha1(f"blob {len(checkout)}\0".encode()+checkout).hexdigest()
        assert blob in (git_blob, normalized_blob), (role, path, blob, git_blob)
        files.append(dict(role=role,path=str(path),sha256=hashlib.sha256(data).hexdigest(),
                          raw_git_blob=git_blob,expected_blob=blob))
    for f in pin["objects"]:
        name = Path(f["path"]).name
        if f["source"] in ("bench", "genetic"):
            path = HERE.parents[1]/f["replica"]
        elif name == "cold_cell.py":
            path = transfer.cold.__file__
        elif name == "experiment.py":
            path = active.__file__
        elif name == "literature.py":
            path = literature.__file__
        elif name == "adapter.py":
            path = adapter.__file__
        else:
            path = unit.independent.__file__
        record(path, expected[f["path"]], f["path"])
    engine = adapter.e.p1
    source = Path(engine.__file__).parent
    frozen = dict(engine.PIN)
    frozen.update({"profiles.py":"5263390e44d6c280b46ca1fa1595bf142e4a9910"})
    for suffix, blob in frozen.items():
        record(source/"p1"/suffix, blob, "physics/"+suffix)
    record(source/"preflight.py", "e9c94d2a1f95024c489303e349c7176c0425f997","certifier")
    aux = transfer.m.RUN[1]
    record(aux.__file__, "e9c94d2a1f95024c489303e349c7176c0425f997","handoff certifier")
    for name in ("heat", "model", "profiles"):
        record(sys.modules[name].__file__, frozen[name+".py"], "imported "+name)
    driver = json.loads((HERE.parent/"ch4_quota_transfer/results/budget.json").read_bytes())["setup"]["sources"]
    for relative, sha in driver.items():
        path = Path(os.environ["TRANSFER_ROOT"])/"driver"/relative
        actual = hashlib.sha256(path.read_bytes()).hexdigest()
        assert actual == sha
    neutral = transfer.m.RUN[0].template()
    p = neutral.p
    hardware = Path("/proc/cpuinfo").read_text().split("\n\n")[0]
    settings = ["OMP_NUM_THREADS","OPENBLAS_NUM_THREADS","MKL_NUM_THREADS","NUMBA_NUM_THREADS"]
    assert all(os.environ[k]=="1" for k in settings)
    resource_use = resource.getrusage(resource.RUSAGE_SELF)
    report = dict(python=sys.version, executable=sys.executable, platform=platform.platform(),
                  cpuinfo=hardware, allowed=effective, selected_cores=physical, env={k:os.environ[k] for k in settings},
                  software=dict(numpy=np.__version__,scipy=scipy.__version__,numba=numba.__version__,
                                numpy_build=np.__config__.CONFIG), source_objects=files, driver_sha256=driver,
                  runtime=dict(nt_certifier=str(engine.__file__),handoff_certifier=str(aux.__file__),
                               center_expand=expand.__code__.co_filename, cpu_capacity=[2,1,1],
                               ambient_C=float(p.ta), thermal_capacity=p.cap.tolist(), conductance=p.G.tolist(),
                               initial_C=p.initial.tolist(), profile_sha256=hashlib.sha256(
                                   engine.raw(sorted((str(k),list(map(str,v))) for k,v in p.exact.items()))).hexdigest()),
                  wall_s=time.perf_counter()-start,cpu_s=resource_use.ru_utime+resource_use.ru_stime)
    (HERE/"config/runtime_audit.json").write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n", encoding="utf8")
    print("Verified", len(files), "resolved source bindings and",len(driver),"driver files.")

if __name__=="__main__":
    main()
