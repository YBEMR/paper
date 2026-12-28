"""Prespecified two-arm, two-pass paired generalization check."""
from pathlib import Path
import os,json,lzma,hashlib,random
ROOT=Path(__file__).resolve().parent
PRIOR=Path(os.environ.get("P_DIR",ROOT.parent/"x1_ch4_potential_20261228")).resolve()
FIXED=Path(os.environ.get("C_DIR",ROOT.parent/"x1_ch4_fixed2_20261228")).resolve()
RADIUS=Path(os.environ.get("R_DIR",ROOT.parent/"x1_ch4_radius_20261228")).resolve()
ARMS=("QLDP","Full")
RADII={}  # Both arms must use the native full-frequency retimer.
GROUPS=("fresh","hot")
PIN="8e39085854dae58cc01d9632ae60366a9155d2c69d664cac17d1221b3c99bb0c"
def manifest():
    raw=lzma.open(ROOT/"manifest.json.xz","rb").read()
    assert hashlib.sha256(raw).hexdigest()==PIN
    m=json.loads(raw)
    assert len(m['cases'])==2600 and tuple(m['arms'])==ARMS
    assert not (m['overlap_inputs'] or m['overlap_projected'])
    return m
def order(t,rep):
    # A coin flip per input, exactly reversed in the second complete pass.
    flip=random.Random("generalization-2026122883:"+t).randrange(2)^rep
    return list(ARMS[::(-1 if flip else 1)])
def sample(meta):return True
