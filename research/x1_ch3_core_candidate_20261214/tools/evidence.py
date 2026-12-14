"""Shared evidence readers. Existing files are read-only."""
from pathlib import Path
import collections, csv, gzip, hashlib, json, os, sys
from functools import lru_cache

ROOT = Path(__file__).resolve().parents[1]
REF = ROOT.parent/"x1_ch3_progress_20261205"
PREV = ROOT.parent/"x1_ch3_simplification_20261214"
HY = ROOT.parent/"x1_ch3_hybridcore_20261214"
OUT = ROOT/"results"
ALG = ROOT/"algorithm"
BASE = "246cef9c7ebadcd0aeee233d8bfdf32cb7c381f5"
SIM = "ca19f1f4b71e553d0ca973ab41169a1c4d057499"
HYBRID = "a3d1644a6cd04a40a3a9972e560e913151621290"
REPS = ["PLLI","heavy_8","four_mix_8","PHLI@48.32","PHHI@49.6","PHHI@49.55","tight","T1_4"]


def data(f):
    raw=f.read_bytes()
    return json.loads(gzip.decompress(raw) if f.suffix==".gz" else raw)


def rows(f):
    with f.open(encoding="utf-8-sig",newline="") as h:
        return list(csv.DictReader(h))


def write(f, records):
    records=list(records)
    assert records
    f.parent.mkdir(exist_ok=True,parents=True)
    with f.open("w",encoding="utf-8-sig",newline="") as h:
        w=csv.DictWriter(h,fieldnames=list(dict.fromkeys(k for r in records for k in r)),lineterminator="\n")
        w.writeheader()
        w.writerows(records)


def dump(f, obj):
    f.parent.mkdir(parents=True,exist_ok=True)
    f.write_text(json.dumps(obj,ensure_ascii=False,indent=2,allow_nan=False)+"\n","utf8",newline="\n")


def hashobj(obj):
    return hashlib.sha256(json.dumps(obj,sort_keys=True,allow_nan=False).encode()).hexdigest()


def sha(f):
    return hashlib.sha256(f.read_bytes()).hexdigest()


@lru_cache(maxsize=32)
def packet(f):
    return data(f)


def receipt(ref):
    s=ref.split(";")[0]
    index,key=s.split("#",1) if "#" in s else ("confirmation/evidence/index.json",s)
    f=REF/index
    return packet(f.parent/packet(f)[key])[key]


def keycase(c):
    extra=set(c)-set("id suite parent_id transition counts deadline_ms tail_ms scene_s plant profile entry_clock history_period ambient_C limit_C".split())
    if extra:
        raise ValueError(extra)
    return dict(counts=c["counts"],deadline_ms=int(c["deadline_ms"]),tail_ms=int(c["tail_ms"]),
                scene_s=int(c["scene_s"]),plant=c["plant"],profile=c.get("profile"),
                entry_clock=c["entry_clock"],history_period=c["history_period"],
                ambient_C=float(c.get("ambient_C",35)),limit_C=float(c.get("limit_C",80)))


def from_table(r):
    return dict(counts=json.loads(r["counts"]),deadline_ms=int(r["deadline_ms"]),tail_ms=int(r["tail_ms"]),
                scene_s=int(r["scene_s"]),plant=r["plant"],profile=r["profile"] or None,
                entry_clock=r["entry_clock"],history_period=int(r["history_period"]) if r["history_period"] else None,
                ambient_C=float(r["ambient_C"]),limit_C=float(r["limit_C"]))


def maybe(x):
    return float(x) if x not in (None,"") else None


def cores():
    records={}
    for f in sorted((PREV/"runs").glob("reg_Core_*.log")):
        for i,line in enumerate(f.read_text("utf-8-sig").splitlines(),1):
            assert line.startswith("ROW ")
            v=json.loads(line[4:])
            assert v["arm"]=="Core" and v["tag"] not in records
            records[v["tag"]]=dict(v,source=f"runs/{f.name}#L{i}")
    return records


def controlled():
    return {v["tag"]:v for v in data(REF/"freeze/evidence/controlled.json.gz").values()}


def controls_archive(r):
    return packet(REF/"compact/evidence"/r["ref_bundle"])[r["ref_source"]]
