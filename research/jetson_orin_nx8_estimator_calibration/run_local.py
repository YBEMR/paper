"""Run fixed-pool calibration and validation from local frozen inputs."""
from collections import Counter
import json
import os
from pathlib import Path
import runpy
import sys

HERE=Path(__file__).resolve().parent
OUT=HERE/"results"
blocks=Counter()
def audit(event,args):
    if event.startswith("socket.") or event in {
            "subprocess.Popen","_winapi.CreateProcess","os.system","os.spawn",
            "os.exec","os.startfile","os.posix_spawn"}:
        blocks[event]+=1
        raise PermissionError("Offline calibration blocked "+event)

if __name__=="__main__":
    if not sys.flags.isolated or not sys.flags.no_site:
        raise SystemExit("Use python -I -S -B")
    command=sys.argv.pop(1)
    assert command in ("calibrate","diagnose","validate")
    OUT.mkdir(exist_ok=True)
    os.environ.update(OPENBLAS_NUM_THREADS="1",OMP_NUM_THREADS="1",MKL_NUM_THREADS="1")
    sys.addaudithook(audit)
    packages=Path(sys.base_prefix)/("Lib/site-packages" if os.name=="nt" else
        f"lib/python{sys.version_info.major}.{sys.version_info.minor}/site-packages")
    sys.path[:0]=[str(HERE),str(HERE.parent/"jetson_orin_nx8_feasibility"),str(packages)]
    try:
        runpy.run_path(str(HERE/(command+".py")),run_name="__main__")
    finally:
        receipt=dict(command=command,python=sys.version.split()[0],isolated=True,
                     blocked=dict(blocks),scope="Python audit; no native or host traffic visibility")
        (OUT/("offline_"+command+".json")).write_text(json.dumps(receipt,indent=2)+"\n",
                    encoding="utf8",newline="\n")
    if blocks:
        raise SystemExit("Unexpected blocked operation; results require review")
