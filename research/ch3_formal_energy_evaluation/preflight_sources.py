"""Check registered inputs and source identities without importing or running a solver."""
import csv
import hashlib
import json
import subprocess
from collections import Counter
from fractions import Fraction
from math import ceil, floor
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
REG = "research/ch4_independent_final/registration"
VENDOR = "research/ch4_unified_efficiency/vendor/"
REFS = dict(
    direct="a38630d8b9e2a025e13992203e64b760b8e33870",
    bench="bddb5fc21f51b32fcc7ac18c86699318951c5c86",
    efficiency="423c9417f3085be7e7f9f78280f3bc52690efaa2",
    validation="911f4afc63fa12e74db58b4d8faf4cac75bece8f",
    registration="77b81b5eaf290209741ba262277144fbeb572527",
    literature="85969e8ed78cbab4d693122819ebe866e0721bb7",
    genetic="c585f3461378c3188b4a032991cd875fa5fa4aa4",
)

def git(*args):
    return subprocess.check_output(["git", "-C", str(ROOT), *args])

def blob(ref, path):
    return git("rev-parse", f"{REFS[ref]}:{path}").decode().strip()

def sha(data):
    return hashlib.sha256(data).hexdigest()

def dump(path, obj):
    path.write_bytes((json.dumps(obj, indent=2, ensure_ascii=False) + "\n").encode())

def main():
    expected_counts = [600,640,680,720,800,880,880,960,1040,1160,1280,1400]
    cases = json.loads((ROOT / REG / "cases.json").read_bytes())["cases"]
    assert [o["id"] for o in cases] == [f"N{i:02d}" for i in range(1,13)]
    assert len({o["input_sha256"] for o in cases}) == len(cases)
    assert len({blob(k, REG + "/cases.json") for k in ("registration","validation","efficiency")}) == 1
    register = []
    for i, c in enumerate(cases):
        path = f"{REG}/inputs/{c['input']}"
        b = (ROOT/path).read_bytes()
        assert len({blob(k,path) for k in ("registration","validation","efficiency")}) == 1
        assert sha(b) == c["input_sha256"]
        rows = list(csv.DictReader(b.decode("utf-8-sig").splitlines()))
        counts = Counter((int(r["scene"]),r["kind"]) for r in rows)
        w = c["word"]
        assert len(w) == c["windows"] == (8,10,12,16)[i//3]
        assert c["group"] == ("light","balanced","heavy")[i%3]
        assert c["ambient"] == 35 and c["horizon_ticks"] == len(w)*10000+3010
        assert all(counts[j,"A"]==40 and counts[j,"B"]==(20 if x=="L" else 60) for j,x in enumerate(w))
        assert len(rows) == expected_counts[i] == c["requests"]
        for r in rows:
            release, deadline = Fraction(r["release_ms"]), Fraction(r["deadline_ms"])
            assert deadline-release == 300
            assert int(r["release_tick"]) == ceil(release*10)
            assert int(r["deadline_tick"]) == floor(deadline*10)
        register.append(dict(case=c["id"],group=c["group"],word=w,windows=len(w),requests=len(rows),
                             horizon_ticks=c["horizon_ticks"],path=path,sha256=sha(b),
                             blob=blob("registration",path)))
    (HERE/"inputs").mkdir(exist_ok=True)
    with (HERE/"inputs/manifest.csv").open("w",newline="",encoding="utf8") as f:
        writer=csv.DictWriter(f,fieldnames=list(register[0]),lineterminator="\n")
        writer.writeheader()
        writer.writerows(register)
    sources = [
        ("direct","research/ch3_direct_thermal_final/cold_cell.py",""),
        ("bench","research/ch3_unified_baseline_evaluation/bench.py",VENDOR),
        ("genetic","research/chapter3_final_evaluation/evolution.py",VENDOR),
        ("genetic","research/critical_interval_coordination_g2/fifo.py",VENDOR),
        ("literature","research/m1g_literature_comparison/experiment.py",""),
        ("literature","research/m1g_literature_comparison/literature.py",""),
        ("literature","research/m1i_generalization/adapter.py",""),
        ("validation","research/ch4_independent_final/run.py",""),
    ]
    objects=[]
    for source,path,prefix in sources:
        identity=blob(source,path)
        assert blob("efficiency",prefix+path)==identity,(source,path)
        objects.append(dict(source=source,path=path,replica=prefix+path,blob=identity))
    for ref in REFS.values():
        assert git("cat-file","-t",ref).strip()==b"commit"
    (HERE/"config").mkdir(exist_ok=True)
    dump(HERE/"config/source_audit.json", dict(refs=REFS,objects=objects,
         input_count=len(register),request_rows=sum(expected_counts),
         registry_blob=blob("registration",REG+"/cases.json")))
    print("Verified 7 commits, 8 source identities and 12 registered request streams.")

if __name__ == "__main__":
    main()
