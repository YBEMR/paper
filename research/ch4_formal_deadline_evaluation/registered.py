"""Verify frozen releases and deadlines without generating input."""
from hashlib import sha256
import json
from pathlib import Path
import sys
from materialize import REFERENCE

HERE=Path(__file__).resolve().parent
REG=REFERENCE/"inputs"
NATIVE=HERE.parent/"ch4_independent_final/registration"
LEVELS=(200,300,400)
sys.path.insert(0,str(REFERENCE))
from deadline_adapter import parse

MANIFEST=json.loads((HERE/"config/references.json").read_bytes())
FORMAL=json.loads((REG/"cases.json").read_bytes())["cases"]
NEUTRAL=json.loads((REG/"neutral.json").read_bytes())["cases"]
HISTORICAL,=json.loads((REG/"historical_neutral.json").read_bytes())["cases"]
REGISTRATION={(c["id"],c["deadline_ms"]):c for c in FORMAL+NEUTRAL}
REGISTRATION["NEUTRAL",0]=HISTORICAL
BASE={c["id"]:c for c in json.loads((NATIVE/"cases.json").read_bytes())["cases"]}
FIELDS=("request","stream","scene","kind","release_ms","release_tick")
assert len(REGISTRATION)==40


def verify_reference():
    for name,expected in MANIFEST["files"].items():
        assert sha256((REFERENCE/name).read_bytes()).hexdigest()==expected,name
    for obj in FORMAL+NEUTRAL+[HISTORICAL]:
        d=obj["deadline_ms"]
        base=BASE[obj["id"]] if obj["id"]!="NEUTRAL" else HISTORICAL
        base_reg=NATIVE if obj["id"]!="NEUTRAL" else REG
        original=(base_reg/"inputs"/base["input"]).read_bytes()
        body=(REG/"inputs"/obj["input"]).read_bytes()
        assert sha256(original).hexdigest()==base["input_sha256"]==obj["base_sha256"]
        assert sha256(body).hexdigest()==obj["input_sha256"]
        before,after=parse(original,300),parse(body,d)
        assert len(before)==len(after)==obj["requests"]
        assert all(tuple(x[k] for k in FIELDS)==tuple(y[k] for k in FIELDS)
                   for x,y in zip(before,after,strict=True))
        assert obj["word"]==base["word"] and obj["horizon_ticks"]==10000*obj["windows"]+10*obj["tail_ms"]
        assert obj["tail_ms"]==(301 if obj is HISTORICAL else 401)
        traffic=[(r["stream"],r["kind"],str(r["release_tick"]),str(r["deadline_tick"])) for r in after]
        assert sha256(json.dumps(traffic,separators=(",",":")).encode()).hexdigest()==obj["traffic_sha256"]
    return True
