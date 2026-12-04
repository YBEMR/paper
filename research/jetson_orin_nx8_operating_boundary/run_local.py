"""Invoke frozen dependencies offline, with the same Python audit policy."""
from collections import Counter
from pathlib import Path
import json
import os
import runpy
import sys

here=Path(__file__).resolve().parent
out=here/"results"
blocked=Counter()
traces=[]

def audit(event,args):
    if event.startswith("socket.") or event in {
        "subprocess.Popen","_winapi.CreateProcess","os.system",
        "os.spawn","os.exec","os.startfile","os.posix_spawn"
    }:
        blocked[event]+=1
        frames=[]
        f=sys._getframe(1)
        while f and len(frames)<14:
            frames.append((Path(f.f_code.co_filename).name,f.f_code.co_name))
            f=f.f_back
        traces.append((event,frames))
        raise PermissionError("Offline study blocked "+event)

def recognized_probe(event,frames):
    return (event=="subprocess.Popen" and ("platform.py","_syscmd_ver") in frames or
            event=="socket.gethostname" and ("platform.py","_node") in frames)

if __name__=="__main__":
    if not (sys.flags.isolated and sys.flags.no_site):
        raise SystemExit("Use python -I -S -B run_local.py STAGE")
    stage=sys.argv.pop(1)
    assert stage in ("diagnose","region","long_run","sensitivity","confirmation","verify","figures")
    args=sys.argv[1:]
    suffix="_"+"-".join(x.strip("-") for x in args) if args else ""
    out.mkdir(exist_ok=True)
    os.environ.update(OPENBLAS_NUM_THREADS="1",OMP_NUM_THREADS="1",MKL_NUM_THREADS="1",
                      MPLBACKEND="Agg",MPLCONFIGDIR=str(out/".mpl"))
    sys.addaudithook(audit)
    packages=Path(sys.base_prefix)/("Lib/site-packages" if os.name=="nt" else
             f"lib/python{sys.version_info.major}.{sys.version_info.minor}/site-packages")
    sys.path[:0]=[str(p) for p in (here,here.parent/"jetson_orin_nx8_heat_source_exploration",
                   here.parent/"jetson_orin_nx8_estimator_calibration",here.parent/"jetson_orin_nx8_refinement",
                   here.parent/"jetson_orin_nx8_feasibility",packages)]
    status="failed"
    try:
        runpy.run_path(str(here/(stage+".py")),run_name="__main__")
        status="success" if all(recognized_probe(e,f) for e,f in traces) else "blocked"
    finally:
        (out/("offline_"+stage+suffix+".json")).write_text(json.dumps(
            dict(stage=stage,args=args,status=status,blocked=dict(blocked),traces=traces,scope="Python audit events"),
            indent=2)+"\n",encoding="utf8",newline="\n")
    if status=="blocked":
        raise PermissionError("Unexpected socket or child operation denied")
