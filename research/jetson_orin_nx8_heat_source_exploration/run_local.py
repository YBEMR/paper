"""Run offline research stages with preinstalled local dependencies."""
from collections import Counter
import json
import os
from pathlib import Path
import runpy
import sys

here=Path(__file__).resolve().parent
out=here/"results"
blocked=Counter()
traces=[]

def audit(event,args):
    if event.startswith("socket.") or event in {
        "subprocess.Popen", "_winapi.CreateProcess", "os.system",
        "os.spawn", "os.exec", "os.startfile", "os.posix_spawn"
    }:
        blocked[event]+=1
        where=[]
        f=sys._getframe(1)
        while f and len(where)<14:
            where.append((Path(f.f_code.co_filename).name,f.f_code.co_name))
            f=f.f_back
        traces.append((event,where))
        raise PermissionError("Offline run blocked "+event)

def optional_local_probe(event,where):
    return (("platform.py","_syscmd_ver") in where and event=="subprocess.Popen" or
            ("platform.py","_node") in where and event=="socket.gethostname")

if __name__=="__main__":
    if not (sys.flags.isolated and sys.flags.no_site):
        raise SystemExit("Use python -I -S -B run_local.py STAGE")
    stage=sys.argv.pop(1)
    assert stage in ("physics_scan","candidates","electrical_audit","continuous","campaign","counterfactuals","figures","validate")
    out.mkdir(exist_ok=True)
    os.environ.update(OPENBLAS_NUM_THREADS="1",OMP_NUM_THREADS="1",MKL_NUM_THREADS="1",
                      MPLBACKEND="Agg",MPLCONFIGDIR=str(out/".mpl"))
    sys.addaudithook(audit)
    packages=Path(sys.base_prefix)/("Lib/site-packages" if os.name=="nt" else
          f"lib/python{sys.version_info.major}.{sys.version_info.minor}/site-packages")
    order=(here,here.parent/"jetson_orin_nx8_estimator_calibration",
           here.parent/"jetson_orin_nx8_refinement",here.parent/"jetson_orin_nx8_feasibility",packages)
    # Avoid shadowing the frozen refinement modules when the new stage is run.
    sys.path[:0]=[str(p) for p in order]
    suffix="_shard"+sys.argv[-1] if "--shard" in sys.argv else "_merge" if "--merge" in sys.argv else ""
    status="failed"
    try:
        runpy.run_path(str(here/(stage+".py")),run_name="__main__")
        status="success" if all(optional_local_probe(e,w) for e,w in traces) else "blocked"
    finally:
        (out/("offline_"+stage+suffix+".json")).write_text(json.dumps(
           dict(stage=stage,status=status,python=sys.version.split()[0],blocked=dict(blocked),traces=traces,
                scope="Python audit events"),indent=2)+"\n",encoding="utf8",newline="\n")
    if any(not optional_local_probe(e,w) for e,w in traces):
        raise PermissionError("Unexpected network/child operation")
