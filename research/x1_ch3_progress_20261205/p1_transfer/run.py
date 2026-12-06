"""Run a single case in a fresh X1 electrical process; retain actual schedules and audit rows."""
import argparse
import csv
import gzip
import json
import statistics
from pathlib import Path
from transfer import CFG, HERE, Study, formal, np, px, x

def archive(case):
    bounded = HERE.parent/"deadline_quota/results/two/bounded"/(case+".json.gz")
    if not bounded.exists():
        bounded = formal.OUT/(case+".json.gz")
    return json.loads(gzip.decompress(bounded.read_bytes()))

def trace(study,plan):
    L=x.cm.ledger(study.j,plan,study.H,study.entry)
    v,tr=x.cm.evaluate(study.case["plant"],L,study.ini)
    times=np.unique(np.r_[np.arange(0,study.H+1,1000),study.H])
    assert len(tr)==len(L[0])
    return [[int(t),*[float(np.interp(t,L[0],tr[:,i])+35) for i in (1,2,5,6,7)]] for t in times]

def write(path,data):
    path.parent.mkdir(parents=True,exist_ok=True)
    raw=json.dumps(data,default=x.cm.serial,allow_nan=False,separators=(",",":")).encode()
    tmp=path.with_suffix(".tmp")
    tmp.write_bytes(gzip.compress(raw,mtime=0))
    tmp.replace(path)

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("case",choices=CFG["primary"]+CFG["validation"])
    parser.add_argument("--arms",nargs="+",choices=list(CFG["arms"]),default=list(CFG["arms"]))
    args=parser.parse_args()
    old=archive(args.case)
    study=Study(old["case"])
    assert x.schedule_hash(study.j)==old["jobs_hash"] and study.H==old["H_ticks"]
    assert np.array_equal(study.entry,old["entry"]) and np.allclose(study.ini,old["initial_rise_K"])
    out=HERE/"runs"/args.case
    key=old["methods"]["Proposed"]["winner"]
    plan=np.array(old["plans"][key])
    assert study.certificate(plan)==key and abs(study.cert_cache[key][0]["J"]-old["certificates"][key]["J"])<1e-7
    common=dict(case=study.case,entry=study.entry,initial=study.ini,jobs_hash=old["jobs_hash"],H=study.H,
                physics=study.plant.info,current=key,certificate=study.cert_cache[key][0],trace=trace(study,plan))
    write(out/"X1.json.gz",common)
    for name in args.arms:
        r=study.arm(name)
        k=r["winner"]
        r["plan"]=study.cert_cache[k][1] if k else None
        if k and name=="Full":r["trace"]=trace(study,r["plan"])
        write(out/(name+".json.gz"),r)
        print(args.case,name,round(r["wall_s"],2),r["certificates"][k]["J"] if k else None,flush=True)
        if name=="Full":
            bridge=study.arm(name,"X1")
            key=bridge["winner"]
            bridge["plan"]=study.cert_cache[key][1] if key else None
            assert bridge["seeds"]==r["seeds"]
            write(out/"SharedDP.json.gz",bridge)

if __name__=="__main__":
    main()
