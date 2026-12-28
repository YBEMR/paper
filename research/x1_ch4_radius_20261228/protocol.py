"""Only the final frequency domain varies. Labels are local to this study."""
from pathlib import Path
import os,random
ROOT=Path(__file__).resolve().parent
PRIOR=Path(os.environ.get("P_DIR",ROOT.parent/"x1_ch4_potential_20261228")).resolve()
FIXED=Path(os.environ.get("C_DIR",ROOT.parent/"x1_ch4_fixed2_20261228")).resolve()
MAIN=("QLDP","P1","P2","P3","P4","Full")
ARMS=MAIN+("Grid",)   # independent all-frequencies control with the variable-radius kernel
RADII=dict(P1=1,P2=2,P3=3,P4=4,Grid=8)
def order(tag,rep):
    a=list(ARMS)
    random.Random("radius-v1:"+tag).shuffle(a)
    return (a,a[::-1],a[3:]+a[:3])[rep]
def sample(meta):
    return (meta["pair"]-1)%10==0
