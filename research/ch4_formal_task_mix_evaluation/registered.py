"""Check the immutable A/B compositions against the native request order and frozen slots."""
from collections import Counter, defaultdict
import csv
from hashlib import sha256
import io
import json
from pathlib import Path
import sys

from materialize import REFERENCE

HERE = Path(__file__).resolve().parent
REG = REFERENCE/"inputs"
NATIVE = HERE.parent/"ch4_independent_final/registration"
LEVELS = (30,50,70)
sys.path.insert(0,str(REFERENCE))
from mix_adapter import expected_counts, parse_requests

MANIFEST = json.loads((HERE/"config/references.json").read_bytes())
FORMAL = json.loads((REG/"cases.json").read_bytes())["cases"]
NEUTRAL = json.loads((REG/"neutral.json").read_bytes())["cases"]
REGISTRATION = {(c["id"],c["mix_pct"]):c for c in FORMAL+NEUTRAL}
assert len(REGISTRATION)==40
BASE = {c["id"]:c for c in json.loads((NATIVE/"cases.json").read_bytes())["cases"]}
IDENTITY_FIELDS=("request","stream","scene","release_ms","deadline_ms","release_tick","deadline_tick")


def read_csv(path):
    with path.open(encoding="utf8",newline="") as file:
        return list(csv.DictReader(file))


def verify_reference():
    for name,expected in MANIFEST["files"].items():
        assert sha256((REFERENCE/name).read_bytes()).hexdigest()==expected,name
    registered={(r["case"],int(r["pct"])):r for r in read_csv(REG/"registrations.csv")}
    native_neutral=REGISTRATION["NEUTRAL",0]
    totals=Counter()
    for obj in FORMAL+NEUTRAL:
        cid,pct=obj["id"],obj["mix_pct"]
        body=(REG/"inputs"/obj["input"]).read_bytes()
        assert sha256(body).hexdigest()==obj["input_sha256"]
        rows=parse_requests(body)
        assert len(rows)==obj["requests"]
        base=BASE[cid] if cid!="NEUTRAL" else native_neutral
        root=NATIVE if cid!="NEUTRAL" else REG
        original=(root/"inputs"/base["input"]).read_bytes()
        assert sha256(original).hexdigest()==base["input_sha256"]
        originals=parse_requests(original)
        assert len(originals)==len(rows) and base["word"]==obj["word"]
        assert base["horizon_ticks"]==obj["horizon_ticks"]==10000*len(obj["word"])+3010
        assert all(tuple(a[k] for k in IDENTITY_FIELDS)==tuple(b[k] for k in IDENTITY_FIELDS)
                   for a,b in zip(originals,rows,strict=True))
        assert [r["request"] for r in rows]==list(range(len(rows)))
        assert rows==sorted(rows,key=lambda r:(r["release_ms"],r["stream"]))
        counts=Counter((r["scene"],r["kind"]) for r in rows)
        assert all(r["deadline_ms"]-r["release_ms"]==300 for r in rows)
        for j,(a,b) in enumerate(expected_counts(obj["word"],pct)):
            assert (counts[j,"A"],counts[j,"B"])==(a,b)
        traffic=[(r["stream"],r["kind"],str(r["release_tick"]),str(r["deadline_tick"])) for r in rows]
        assert sha256(json.dumps(traffic,separators=(",",":")).encode()).hexdigest()==obj["traffic_sha256"]
        if cid=="NEUTRAL":
            continue
        r=registered[cid,pct]
        assert (r["original_sha256"],r["candidate_sha256"])==(base["input_sha256"],obj["input_sha256"])
        slot=(REG/"slots"/f"{cid}_A{pct}.csv").read_bytes()
        assert sha256(slot).hexdigest()==r["slots_sha256"]
        positions=Counter()
        for old,new,point in zip(originals,rows,csv.DictReader(io.StringIO(slot.decode())),strict=True):
            j=new["scene"]
            assert int(point["slot"])==positions[j] and int(point["scene"])==j
            assert point["original_kind"]==old["kind"] and point["proposed_kind"]==new["kind"]
            assert point["original_stream"]==new["stream"] and int(point["request"])==new["request"]
            assert all(point[k]==str(new[k]) for k in ("release_ms","deadline_ms","release_tick","deadline_tick"))
            positions[j]+=1
        totals[pct]+=len(rows)
    assert len(registered)==36 and len(set(totals.values()))==1
    return True
