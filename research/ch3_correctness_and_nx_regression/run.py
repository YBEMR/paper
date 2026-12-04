"""Run the frozen NX campaign offline and write only this study's results."""
from collections import Counter
from pathlib import Path
import os
import runpy
import sys

HERE = Path(__file__).resolve().parent
NAMES = ("jetson_orin_nx8_operating_boundary", "jetson_orin_nx8_heat_source_exploration",
         "jetson_orin_nx8_estimator_calibration", "jetson_orin_nx8_refinement", "jetson_orin_nx8_feasibility")

def audit(event, args):
    if event.startswith("socket.") or event in {
        "subprocess.Popen", "_winapi.CreateProcess", "os.system", "os.spawn", "os.exec", "os.startfile", "os.posix_spawn"
    }:
        frame = sys._getframe(1)
        while frame:
            probe = Path(frame.f_code.co_filename).name, frame.f_code.co_name
            if ((event == "subprocess.Popen" and probe == ("platform.py", "_syscmd_ver")) or
                    (event == "socket.gethostname" and probe == ("platform.py", "_node"))):
                BLOCKED["recognized_platform_probe"] += 1
                break
            frame = frame.f_back
        else:
            BLOCKED[event] += 1
        raise PermissionError(f"Offline experiment blocked {event}")

if __name__ == "__main__":
    if not (sys.flags.isolated and sys.flags.no_site):
        raise SystemExit("Run python -I -S -B run.py STAGE")
    stage = sys.argv.pop(1)
    if stage not in {"nx_trial", "test_fields", "figures", "verify", "search_access"}:
        raise SystemExit(f"Unknown stage {stage}")
    site = Path(sys.base_prefix) / ("Lib/site-packages" if os.name == "nt" else
                                  f"lib/python{sys.version_info.major}.{sys.version_info.minor}/site-packages")
    os.environ.update(OPENBLAS_NUM_THREADS="1", OMP_NUM_THREADS="1", MKL_NUM_THREADS="1",
                      MPLBACKEND="Agg", MPLCONFIGDIR=str(HERE / ".mpl"))
    sys.path[:0] = [str(p) for p in (HERE, *(HERE.parent / n for n in NAMES), site)]
    BLOCKED = Counter()
    sys.addaudithook(audit)
    runpy.run_path(str(HERE / f"{stage}.py"), run_name="__main__")
    unexpected = set(BLOCKED) - {"recognized_platform_probe"}
    if unexpected:
        raise SystemExit(f"Unexpected blocked operations: {unexpected}")
    print(f"Offline execution checks: {dict(BLOCKED)}", flush=True)
