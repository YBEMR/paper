"""Read frozen inputs and evaluate complete schedules with the inherited X1 plant."""
import json
import sys
from pathlib import Path
HERE=Path(__file__).resolve().parent
PARENT=HERE.parent/"integrated_evaluation"
sys.path.insert(0,str(PARENT))
import platform_x1 as x
from evaluate import write
import numpy as np
CFG=json.loads((HERE/"design.json").read_text())
OUT=HERE/"results"
OUT.mkdir(exist_ok=True)
CASES={c["id"]:c for c in x.REG["cases"]}
def load_result(cid):
    return json.loads((PARENT/"results"/(cid+".json")).read_text())
def original(cid):
    r=load_result(cid)
    best=min((v for v in r["arms"].values() if v["safe"]),key=lambda v:v["J"])
    saved=json.loads((PARENT/"results"/(cid+"_plans.json")).read_text())
    p=np.array(saved[best["id"]],dtype=np.int64)
    assert x.schedule_hash(p)==best["id"]
    return best,p
class Flow:
    def __init__(self,case):
        self.case=case
        self.plant,self.entry,self.ini,h=x.plant_entry(case)
        assert h["safe"]
        self.j,self.H=x.jobs(case["counts"],case["scene_s"])
    def cert(self,p):
        x.cm.validate(self.j,p,self.H,self.entry)
        L=x.cm.ledger(self.j,p,self.H,self.entry)
        v,tr=x.cm.evaluate(self.case["plant"],L,self.ini)
        return dict(v,id=x.schedule_hash(p),reference_J=L[2],switches=L[3]),L,tr
    def sweep(self,p,L,tr):
        q=x.retime(self.j,p,self.H,self.entry,L,None if tr is None else tr*self.plant.beta)
        assert np.array_equal(p[:,0]>=8,q[:,0]>=8)
        return q
def gain(a,b):return 100*(a-b)/a
