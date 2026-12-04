"""Run the NX investigation with Python networking and child processes disabled."""
import collections
import importlib.metadata
import json
import os
from pathlib import Path
import runpy
import sys

HERE = Path(__file__).resolve().parent
denied = collections.Counter()

def audit(event, args):
    if event.startswith("socket.") or event in {
        "subprocess.Popen", "_winapi.CreateProcess", "os.system", "os.spawn",
        "os.exec", "os.startfile", "os.posix_spawn",
    }:
        denied[event] += 1
        raise PermissionError(f"Offline study blocked {event}")

if __name__ == "__main__":
    if not sys.flags.isolated or not sys.flags.no_site:
        raise SystemExit("Run with python -I -S -B")
    os.environ.update(OPENBLAS_NUM_THREADS="1", OMP_NUM_THREADS="1", MKL_NUM_THREADS="1",
                      MPLCONFIGDIR=str(HERE / "results" / ".mpl"), MPLBACKEND="Agg")
    site = Path(sys.base_prefix) / ("Lib/site-packages" if os.name == "nt"
                                   else f"lib/python{sys.version_info.major}.{sys.version_info.minor}/site-packages")
    sys.addaudithook(audit)
    sys.path.extend((str(HERE), str(site)))
    command = sys.argv.pop(1)
    assert command in ("preflight", "study", "sensitivity", "clock_fixture", "long_normalized", "summarize", "figures")
    if command == "preflight":
        import numpy
        import scipy.linalg
        receipt = dict(python=sys.version.split()[0], isolated=True, no_site=True,
                       numpy=numpy.__version__, scipy=importlib.metadata.version("scipy"),
                       blocked=dict(denied), native_network_visibility="Python events only")
        out = HERE / "results"
        out.mkdir(exist_ok=True)
        (out / "offline_preflight.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf8",newline="\n")
        print(json.dumps(receipt), flush=True)
    else:
        runpy.run_path(str(HERE / (command + ".py")), run_name="__main__")
        print("Blocked offline operations:", dict(denied), flush=True)
    if denied:
        raise SystemExit("Offline audit rejected an unexpected operation")
