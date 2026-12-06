"""Exact fixed-plan decomposition across archived X1 operating points, with no fitted parameters."""
import csv
import gzip
import json
from scipy.linalg import expm
from run import HERE, Study, archive, np, x

def pieces(A,B,ledger):
    dt=np.diff(ledger[0])
    points=ledger[1]
    unique,inv=np.unique(np.c_[dt,points],axis=0,return_inverse=True)
    # States: baseline rise, K-driven rise, beta-driven rise, initial-state response,
    # constant, and the three corresponding energy differences.
    state=np.r_[A.ini,np.zeros(16),B.ini-A.ini,1.,np.zeros(3)]
    PA,PB=A.plant,B.plant
    assert np.array_equal(PA.C,PB.C)
    step=[]
    for row in unique:
        n=row[0]
        p,b=row[1:9],row[9:]
        M=np.zeros((36,36))
        M[:8,:8]=(-PA.K+np.diag(PA.beta*b))/PA.C[:,None]
        M[:8,32]=p/PA.C
        for j in (8,16,24):
            M[j:j+8,j:j+8]=(-PB.K+np.diag(PB.beta*b))/PB.C[:,None]
            M[32+j//8,j:j+8]=PB.beta*b
        M[8:16,:8]=(PA.K-PB.K)/PB.C[:,None]
        M[16:24,:8]=np.diag((PB.beta-PA.beta)*b/PB.C)
        M[34,:8]=(PB.beta-PA.beta)*b
        step.append(expm(M*(n/10000)))
    for i in inv:state=step[i]@state
    return state[33:]

def main():
    baseline="S1_0"
    orig=archive(baseline)
    key=orig["methods"]["Proposed"]["winner"]
    migrated=json.loads(gzip.decompress((HERE/f"runs/{baseline}/Full.json.gz").read_bytes()))
    plans={"X1":orig["plans"][key]}
    if migrated["winner"]:plans["P1-transfer"]=migrated["plan"]
    rows=[]
    for before,after in [("S1_0","S1_1"),("S1_1","S1_2"),("T1_0","T1_3")]:
        A,B=[Study(archive(cid)["case"]) for cid in (before,after)]
        assert np.array_equal(A.j,B.j) and np.array_equal(A.entry,B.entry)
        for label,p in plans.items():
            p=np.asarray(p)
            x.cm.validate(A.j,p,A.H,A.entry)
            ledger=x.cm.ledger(A.j,p,A.H,A.entry)
            def evaluate(study):
                x.cm.matrices=x.px.matrices=study.plant.mat
                return x.cm.evaluate(study.case["plant"],ledger,study.ini)[0]
            va,vb=evaluate(A),evaluate(B)
            dk,db,di=pieces(A,B,ledger)
            error=abs(dk+db+di-(vb["J"]-va["J"]))
            assert error < 1e-7
            rows.append(dict(source_case=baseline,plan=label,plan_hash=x.schedule_hash(p),before=before,after=after,
                before_J=va["J"],after_J=vb["J"],delta_J=vb["J"]-va["J"],conductance_J=dk,
                temperature_power_J=db,inherited_entry_J=di,before_peak_C=va["peak"],after_peak_C=vb["peak"],
                before_safe=va["safe"],after_safe=vb["safe"],closure_error_J=error))
    with (HERE/"attribution.csv").open("w",newline="",encoding="utf8") as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
if __name__=="__main__":main()
