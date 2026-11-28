"""Run the frozen four-stream solver in three fresh four-core waves."""
import hashlib
import inspect
import json
import multiprocessing as mp
import os
from pathlib import Path
import sys
import traceback
from concurrent.futures import ProcessPoolExecutor
from types import FunctionType, SimpleNamespace

HERE = Path(__file__).resolve().parent
BASE = HERE.parent / "ch4_early_direct_confirm"
sys.path.insert(0, str(BASE))
import early_run as early
from early_run import ROOT, T, warm, control

WAVES = (("A02","B07","C11","C12"), ("A01","A03","A04","A05"), ("A06","B08","C09","C10"))
CASES = sum(WAVES, ())
LANE_LIMIT = 316

def run_lane(idx, cpu):
    # Only change the case list and the independent supervisor's CPU allowance.
    source = inspect.getsource(early.lane)
    assert source.count("324") == 2
    ns = dict(early.__dict__, CASES=CASES, LANE_LIMIT=LANE_LIMIT)
    exec(compile(source.replace("324", "LANE_LIMIT"), "<registered CPU allowance>", "exec"), ns)
    ns["lane"]((idx, cpu))

def main():
    ROOT.mkdir(exist_ok=False)
    allocated = sorted(os.sched_getaffinity(0))
    cores = allocated[::2][:4]
    assert len({Path(f"/sys/devices/system/cpu/cpu{c}/topology/thread_siblings_list").read_text() for c in cores}) == 4
    start = T()
    try:
        tr = warm.prepare(cores)
        import route
        assert route.FROZEN_MAIN is tr.main
        inputs = {tr.m.label(o):o for o in tr.m.u2.CASES}
        assert len(inputs) == len(set(CASES)) == 12 and set(inputs) == set(CASES)
        for c, obj in inputs.items():
            previous = json.loads((HERE.parent/"ch4_twelve_quota_confirm/results/inputs"/(c+".json")).read_bytes())
            assert obj == previous and obj["ambient"] == 35
            assert hashlib.sha256((tr.m.u2.REG/"inputs"/obj["input"]).read_bytes()).hexdigest() == obj["input_sha256"]
        control.save(ROOT/"registration.json", dict(waves=WAVES,cores=cores,cases=inputs,
            sources={n:hashlib.sha256((BASE/n).read_bytes()).hexdigest() for n in ("early_run.py","route.py")}))
        native = control.monitored
        control.monitored = FunctionType(native.__code__,dict(native.__globals__,subprocess=SimpleNamespace(Popen=warm.WarmChild)),native.__name__,native.__defaults__)
        tr.main = early.dispatch
        # Only the diagnostic comparison of the logged relative float permits clock roundoff.
        gate = inspect.getsource(early.check_gate)
        old = 'resume["search_deadline"]==17'
        assert gate.count(old) == 1
        ns = dict(early.__dict__)
        exec(compile(gate.replace(old,'abs(resume["search_deadline"]-17)<1e-8'), "<neutral admission>", "exec"), ns)
        ns["check_gate"]()
    except BaseException:
        control.save(ROOT/"preparation_account.json",dict(passed=False,cpu_s=control.spent(),limit=240,wall_s=T()-start,error=traceback.format_exc()))
        raise
    base = control.spent()
    control.save(ROOT/"preparation_account.json", dict(passed=True,cpu_s=base,limit=240,wall_s=T()-start))
    assert base<=240
    print("neutral checks and twelve input hashes passed", flush=True)
    os.sched_setaffinity(0,set(allocated))
    start=T()
    errors={}
    try:
        for wave in WAVES:
            if control.spent()-base+4*LANE_LIMIT+2>3800:
                errors["budget"]="insufficient reserve for next wave"
                break
            with ProcessPoolExecutor(4,mp_context=mp.get_context("fork")) as pool:
                jobs={c:pool.submit(run_lane,CASES.index(c),cpu) for c,cpu in zip(wave,cores)}
                for c,future in jobs.items():
                    try:future.result()
                    except Exception:errors[c]=traceback.format_exc()
            print("closed",wave,round(control.spent()-base,3),flush=True)
    finally:
        used=control.spent()-base
        control.save(ROOT/"formal_account.json",dict(cpu_s=used,limit=3800,nominal=3600,cores=cores,waves=WAVES,errors=errors,elapsed_parallel_s=T()-start))
    assert used<=3800
if __name__=="__main__":main()
