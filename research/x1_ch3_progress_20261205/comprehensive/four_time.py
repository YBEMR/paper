"""Fresh-process four-class timings. Keep compilation and profile initialization on the clock."""
import sys
import time
start = time.perf_counter()
import json
import os
import subprocess
from pathlib import Path

HERE = Path(__file__).resolve().parent
PROJECT = Path(os.environ.get("X1_PROJECT", HERE.parent))
METHODS = ["Zhou-based","Li-based","CAuWS-based","Niknafs-based","CAuWS+joint","Niknafs+joint","Proposed"]


def worker(arm):
    sys.path.insert(0,str(PROJECT/"four_task_tight"))
    import four
    from experiment import save
    from functools import wraps
    from unittest.mock import patch
    from contextlib import ExitStack
    from collections import defaultdict
    formal,x=four.formal,four.x
    costs=defaultdict(float)
    progress=[]
    def timed(key,fn):
        @wraps(fn)
        def wrap(*args,**kwargs):
            t=time.perf_counter()
            try:
                return fn(*args,**kwargs)
            finally:
                costs[key]+=time.perf_counter()-t
        return wrap
    original=formal.solve_case
    def measure(c,methods):
        evaluate=x.cm.evaluate
        def trace(*args,**kw):
            v,tr=evaluate(*args,**kw)
            if v["safe"] and (not progress or v["J"]<progress[-1][1]):
                progress.append((time.perf_counter()-start,v["J"]))
            return v,tr
        with ExitStack() as stack:
            for obj,name,stage in [(formal,"setup","setup"),(formal,"relax","lower_bound"),
                                   (formal,"menu","menu"),(formal,"rank_pairs","ranking"),(x,"retime","refine")]:
                stack.enter_context(patch.object(obj,name,timed(stage,getattr(obj,name))))
            stack.enter_context(patch.object(x.cm,"evaluate",timed("certificate",trace)))
            return original(c,methods)
    c=next(c for c in four.CFG["cases"] if c["id"]=="mix_shift")
    c=dict(c,**{k:four.CFG[k] for k in ("plant","entry_clock","tail_ms","scene_s")})
    with patch.object(formal,"solve_case",measure):
        r=next(four.solve_records("central",[c],deadline_bounds=True,methods=(arm,)))
    dt=time.perf_counter()-start
    costs["startup_profile_other"]=dt-sum(costs.values())
    m=r["methods"][arm]
    cert=r["certificates"].get(m["winner"],{})
    assert abs(cert["J"]-progress[-1][1])<1e-7 and dt<600
    save(HERE/"receipts"/f"four_{arm}.json.gz",dict(case=c,arm=arm,jobs_hash=r["jobs_hash"],jobs=len(r["jobs"]),
         elapsed=dt,stages=costs,improvements=progress,method=m,winner=m["winner"],certificate=cert,
         certificates=r["certificates"],history=r["history"],entry=r["entry"],initial=r["initial_rise_K"]))
    print(arm,dt,cert["J"],flush=True)


if __name__=="__main__":
    if len(sys.argv)>1:
        worker(sys.argv[1])
    else:
        for arm in METHODS:
            if not (HERE/"receipts"/f"four_{arm}.json.gz").exists():
                subprocess.run([sys.executable,__file__,arm],check=True)
