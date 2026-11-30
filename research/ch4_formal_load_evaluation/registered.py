"""Frozen Chapter 3 input identities shared by the solver and offline reporting."""
from hashlib import sha256
import json
from pathlib import Path
import sys

from materialize import REFERENCE

HERE = Path(__file__).resolve().parent
REG = REFERENCE/"inputs"
LOADS = (80,100,120)
sys.path.insert(0,str(REFERENCE))
from load_adapter import parse_requests
from generate_inputs import EXPECTED, check_rows

MANIFEST = json.loads((HERE/"config/references.json").read_bytes())
FORMAL = json.loads((REG/"cases.json").read_bytes())["cases"]
NEUTRAL = json.loads((REG/"neutral.json").read_bytes())["cases"]
REGISTRATION = {(c["id"],c["load_pct"]):c for c in FORMAL+NEUTRAL}
assert len(REGISTRATION)==39


def verify_reference():
    for name,expected in MANIFEST["files"].items():
        assert sha256((REFERENCE/name).read_bytes()).hexdigest()==expected,name
    for case in FORMAL+NEUTRAL:
        raw = (REG/"inputs"/case["input"]).read_bytes()
        assert sha256(raw).hexdigest()==case["input_sha256"]
        rows = parse_requests(raw)
        pct = case["load_pct"]
        check_rows(rows,case["word"],pct)
        assert len(rows)==case["requests"]
        assert list(rows)==sorted(rows,key=lambda r:(r["release_ms"],r["stream"]))
        traffic = [(str(x["stream"]),x["kind"],str(x["release_tick"]),str(x["deadline_tick"])) for x in rows]
        assert sha256(json.dumps(traffic,separators=(",",":")).encode()).hexdigest()==case["traffic_sha256"]
        if case["id"]!="NEUTRAL":
            assert len(rows)==EXPECTED[case["index"]][LOADS.index(pct)]
    return True
