"""Fixed serial test matrix. No search retries or outcome-dependent case selection."""
import sys,subprocess
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from evidence import *

def tasks():
    case=data(OUT/"scope.json")
    for t in case["acceptance"]+case["independent"]:
        yield "Core",t,1
    for rep in (2,3):
        for t in ("PLLI","heavy_8","four_mix_8"):
            yield "Core",t,rep
    for t in case["acceptance"][-3:]:
        yield "researchCore",t,1
    yield "Base",next(t for t in case["independent"] if t.startswith("mix100_")),1

def target(a,t,k):
    return OUT/"raw"/f"{a}_{t}_{k}.json"

if __name__=="__main__":
    (OUT/"raw").mkdir(exist_ok=True)
    for a,t,k in tasks():
        f=target(a,t,k)
        if f.exists():
            v=data(f)
            assert [v["arm"],v["tag"],v["rep"]]==[a,t,k]
            continue
        subprocess.run([sys.executable,"-I","-S","-B","-X","utf8",str(ROOT/"tools/worker.py"),
                        a,t,str(k),str(f)],check=True)
