"""Public entry checks. Recover the only absent Core schedule. No timing claims here."""
from pathlib import Path
import sys,subprocess
sys.path.insert(0,str(Path(__file__).resolve().parent))
from evidence import *
sys.path.insert(0,str(ROOT))
import algorithm
cases=algorithm.registered_cases()
out=OUT/"api"
out.mkdir(exist_ok=True)
f=out/"H1_25.json"
if not f.exists():
    r=next(algorithm.records([cases["H1_25"]]))
    v=algorithm.delivery(r)
    v.pop("jobs")
    f.write_bytes(json.dumps(v,sort_keys=True,allow_nan=False,default=lambda v:v.tolist()).encode())
a=data(f)
old=cores()["H1_25"]
assert a["winner"]==old["winner"] and a["status"]==old["status"] and abs(a["certificate"]["J"]-old["J"])<1e-6
assert a["jobs_hash"]==old["input_hash"] and a["case"]==cases["H1_25"]
assert a["search"]["seeds_for_joint"]==old["picks"]
assert [s["id"] for s in a["search"]["events"] if s["stage"]=="construct"]==old["seeds"]
assert hashobj(a["search"]["joint_results"])==old["joint"]
t=next(t for t in cases if t.startswith("mix60_"))
f=out/"mix60.json"
if not f.exists():
    subprocess.run([sys.executable,"-I","-S","-B","-X","utf8",str(ALG/"algorithm.py"),
                   "--case",t,"--out",str(f)],check=True)
v=data(f)
assert v["status"]=="proven_infeasible" and v["diagnosis"]==data(OUT/f"raw/Core_{t}_1.json")["delivery"]["diagnosis"]
print("records H1_25, CLI -> solve mix60 OK")
