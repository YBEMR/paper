"""Reuse the registered generalization panel without changing its frozen files."""
import os, sys, hashlib, random
from pathlib import Path

BASE = Path(os.environ["PFULL_ROOT"]).resolve() / "research/x1_ch4_full_generalization_20261228"
sys.path.insert(0, str(BASE))

def source(path, digest):
    raw = path.read_bytes()
    assert hashlib.sha256(raw).hexdigest() == digest, path
    return raw.decode()

def once(src, old, new):
    assert src.count(old) == 1, old
    return src.replace(old,new)

source(BASE/"protocol.py","08bef32bc6e0907ce5354f68be3672f34c7160d95467e600bff0dcff5f2b537e")
import protocol
assert Path(protocol.__file__).resolve() == BASE/"protocol.py"
assert not any(os.getenv(k) for k in ("P_DIR","R_DIR","C_DIR"))
panel = protocol.manifest()
assert protocol.ARMS == ("QLDP","Full") and protocol.RADII == {}
ARMS = ("QLDP","First","Both","Full")

def order(t, rep):
    assert rep in (0,1)
    seq = list(ARMS)
    random.Random("ablation-20261229:" + t).shuffle(seq)
    return seq[::-1] if rep else seq

# The pinned loader has already checked its two-arm manifest and SHA256 above.
# Only the list of methods and their execution order change for this study.
protocol.manifest = lambda: panel
protocol.ARMS = ARMS
protocol.order = order
