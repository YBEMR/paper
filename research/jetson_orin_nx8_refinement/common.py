"""Frozen-input loading and deterministic archive output."""
from pathlib import Path
import csv
import gzip
import json
import io

HERE=Path(__file__).resolve().parent
OUT=HERE/"results"
BASE=HERE.parent/"jetson_orin_nx8_feasibility"
R=json.loads((HERE/"REGISTRATION.json").read_text(encoding="utf8"))
PAIRS=tuple(map(tuple,R["pairs"]))
B_NAMES=tuple(p[1] for p in PAIRS)
LIMITS=R["limits_C"]

def read_csv(path):
    path=Path(path)
    fn=gzip.open if path.suffix==".gz" else open
    with fn(path,"rt",encoding="utf8",newline="") as f:
        return list(csv.DictReader(f))

def dump_csv(name,rows):
    rows=list(rows)
    if not rows:
        return
    keys=list(dict.fromkeys(k for r in rows for k in r))
    f=io.StringIO(newline="")
    w=csv.DictWriter(f,keys,lineterminator="\n")
    w.writeheader()
    w.writerows(rows)
    path=OUT/name
    data=f.getvalue().encode("utf8")
    path.write_bytes(gzip.compress(data,mtime=0) if path.suffix==".gz" else data)

def dump_json(name,data):
    (OUT/name).write_text(json.dumps(data,ensure_ascii=False,indent=2,allow_nan=False)+"\n",
                          encoding="utf8",newline="\n")
