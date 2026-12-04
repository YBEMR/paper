"""Paths, registered conditions, and deterministic result writers."""
from pathlib import Path
import csv
import gzip
import io
import json
from hashlib import sha256

HERE=Path(__file__).resolve().parent
ROOT=HERE.parent
PRE=ROOT/"jetson_orin_nx8_heat_source_exploration"
OUT=HERE/"results"
R=json.loads((HERE/"REGISTRATION.json").read_text(encoding="utf8"))

def read(name):
    path=Path(name)
    with (gzip.open if path.suffix==".gz" else open)(path,"rt",encoding="utf8",newline="") as f:
        return list(csv.DictReader(f))

def pack(x):
    return json.dumps(x,separators=(",",":"))

def save(name,rows):
    rows=list(rows)
    if not rows:
        return
    f=io.StringIO(newline="")
    w=csv.DictWriter(f,fieldnames=list(dict.fromkeys(k for r in rows for k in r)),lineterminator="\n")
    w.writeheader()
    w.writerows(rows)
    raw=f.getvalue().encode("utf8")
    (OUT/name).write_bytes(gzip.compress(raw,mtime=0) if name.endswith(".gz") else raw)

def write(name,data):
    (OUT/name).write_text(json.dumps(data,indent=2,ensure_ascii=False,allow_nan=False)+"\n",
                           encoding="utf8",newline="\n")

def digest(path):
    return sha256(Path(path).read_bytes()).hexdigest()
