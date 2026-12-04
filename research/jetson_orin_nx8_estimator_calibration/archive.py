"""Artifact I/O with preserved frozen input paths."""
from pathlib import Path
import csv
import gzip
import io
import json
from hashlib import sha256

HERE=Path(__file__).resolve().parent
OUT=HERE/"results"
BASE=HERE.parent/"jetson_orin_nx8_feasibility"
PRE=HERE.parent/"jetson_orin_nx8_refinement"
INPUT=HERE/"inputs"
R=json.loads((HERE/"REGISTRATION.json").read_text(encoding="utf8"))
def rows(path):
    with (gzip.open if path.suffix==".gz" else open)(path,"rt",encoding="utf8",newline="") as stream:
        return list(csv.DictReader(stream))
def save(name,records):
    data=list(records)
    if not data:
        return
    cols=list(dict.fromkeys(key for r in data for key in r))
    f=io.StringIO(newline="")
    writer=csv.DictWriter(f,cols,lineterminator="\n")
    writer.writeheader()
    writer.writerows(data)
    raw=f.getvalue().encode("utf8")
    (OUT/name).write_bytes(gzip.compress(raw,mtime=0) if name.endswith(".gz") else raw)
def write(name,data):
    (OUT/name).write_text(json.dumps(data,ensure_ascii=False,indent=2,allow_nan=False)+"\n",
                          encoding="utf8",newline="\n")
def digest(path):
    return sha256(path.read_bytes()).hexdigest()
