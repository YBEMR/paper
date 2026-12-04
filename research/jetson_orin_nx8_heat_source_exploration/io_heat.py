"""Read and write reproducible, study-local artifacts."""
import csv
import gzip
from hashlib import sha256
import io
import json
from pathlib import Path

HERE=Path(__file__).resolve().parent
OUT=HERE/"results"
PARENT=HERE.parent
CAL=PARENT/"jetson_orin_nx8_estimator_calibration"
PRE=PARENT/"jetson_orin_nx8_refinement"
BASE=PARENT/"jetson_orin_nx8_feasibility"
R=json.loads((HERE/"REGISTRATION.json").read_text(encoding="utf8"))

def read(name):
    p=Path(name)
    with (gzip.open if p.suffix==".gz" else open)(p,"rt",encoding="utf8",newline="") as f:
        return list(csv.DictReader(f))

def packed(value):
    return json.dumps(value,separators=(",",":"))

def save(name,rows):
    rows=list(rows)
    if not rows:
        return
    keys=list(dict.fromkeys(k for row in rows for k in row))
    data=io.StringIO(newline="")
    writer=csv.DictWriter(data,fieldnames=keys,lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    raw=data.getvalue().encode("utf8")
    (OUT/name).write_bytes(gzip.compress(raw,mtime=0) if name.endswith(".gz") else raw)

def write(name,value):
    (OUT/name).write_text(json.dumps(value,ensure_ascii=False,indent=2,allow_nan=False)+"\n",
                         encoding="utf8",newline="\n")

def digest(path):
    return sha256(Path(path).read_bytes()).hexdigest()
