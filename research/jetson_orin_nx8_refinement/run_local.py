"""Offline runner for the independent NX refinement study."""
from collections import Counter
import json
import os
from pathlib import Path
import runpy
import sys

HERE=Path(__file__).resolve().parent
BASE=HERE.parent/"jetson_orin_nx8_feasibility"
OUT=HERE/"results"
rejected=Counter()
local=Counter()
stacks=[]

def guard(event,args):
    if event=="socket.gethostname":
        # This OS call only returns the local hostname; log the event without its value.
        local[event]+=1
        return
    if event.startswith("socket.") or event in {
        "subprocess.Popen","_winapi.CreateProcess","os.system","os.spawn","os.exec","os.startfile","os.posix_spawn",
    }:
        # CPython's Windows detection may probe its local shell version, and Numba
        # may check CPU features. Subprocess creation is denied in either case.
        rejected[event]+=1
        frames=[]
        frame=sys._getframe(1)
        while frame is not None and len(frames)<14:
            frames.append([Path(frame.f_code.co_filename).name,frame.f_code.co_name])
            frame=frame.f_back
        stacks.append(dict(event=event,frames=frames))
        raise PermissionError("Offline runner denied "+event)

if __name__=="__main__":
    if not (sys.flags.isolated and sys.flags.no_site):
        raise SystemExit("Use python -I -S -B")
    operation=sys.argv.pop(1)
    files={"physics","screen","continuous","campaign","estimator","figures","summarize","validate"}
    assert operation in files
    OUT.mkdir(exist_ok=True)
    os.environ.update(OPENBLAS_NUM_THREADS="1",OMP_NUM_THREADS="1",MKL_NUM_THREADS="1",NUMBA_NUM_THREADS="1",
                      MPLCONFIGDIR=str(OUT/".mpl"),MPLBACKEND="Agg")
    site=Path(sys.base_prefix)/("Lib/site-packages" if os.name=="nt" else
        f"lib/python{sys.version_info.major}.{sys.version_info.minor}/site-packages")
    sys.addaudithook(guard)
    sys.path.extend((str(HERE),str(BASE),str(site)))
    try:
        runpy.run_path(str(HERE/(operation+".py")),run_name="__main__")
    finally:
        audit=dict(command=operation,python=sys.version.split()[0],isolated=True,no_site=True,denied=dict(rejected),
                   local_query=dict(local),rejection_stacks=stacks,
                   scope="Python-level audit; native and host network traffic are not observable here")
        (OUT/f"environment_{operation}.json").write_text(json.dumps(audit,indent=2)+"\n",encoding="utf8",newline="\n")
        print("Offline audit",dict(denied=rejected,local=local),flush=True)
    unexpected=[x for x in stacks if not (x["event"]=="subprocess.Popen" and any(
        t in (["platform.py","_syscmd_ver"],["utils.py","check_support_sve"]) for t in x["frames"]))]
    if unexpected:
        raise SystemExit("Unexpected blocked operation; affected batch must stop")
