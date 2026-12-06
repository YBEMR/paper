"""Verify the saved full-flow winners independently of candidate ranking."""
import base64
import csv
import gzip
import json
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace

HERE=Path(__file__).resolve().parent
PROJECT=HERE.parent


def verify(name):
    sys.path.insert(0,str(PROJECT/"candidate_recovery"))
    from runtime import setup, x, np, at_limit, history_safe
    sys.path.insert(0,str(PROJECT/"prefinal_quality"))
    from audit_energy import Audit
    saved=[json.loads(gzip.decompress(f.read_bytes())) for f in (HERE/"receipts").glob(name+"_*.json.gz")]
    saved=[r for r in saved if r["case"]==name]
    c=saved[0]["config"]
    plant,entry,initial,history,j,H=setup(c)
    auditor=Audit(SimpleNamespace(plant=plant,entry=entry,ini=initial,j=j,H=H))
    rows=[]
    for r in saved:
        assert dict(r["config"],limit_C=80)==dict(c,limit_C=80) and np.allclose(r["initial"],initial,rtol=0,atol=1e-10)
        assert x.schedule_hash(j)==r["jobs_hash"]
        cs=r["certificates"]
        ids={e["id"] for e in r["events"]}
        assert ids==cs.keys() and len(ids)==r["budget"]["certs"]<=24
        assert len(r["picks"])==len(r["joint"])<=4
        assert all(cs[a]["mapping"]==cs[b]["mapping"] for a,b in zip(r["picks"],r["joint"]))
        best=min((k for k in ids if cs[k]["safe"]),key=lambda k:(cs[k]["J"],k),default=None)
        assert best==r["winner"]
        if best is None:continue
        assert history_safe(c,history,r["limit_C"],plant,entry)
        a=np.frombuffer(base64.b64decode(r["packed_u16le"]),dtype="<u2").reshape(-1,3).astype("int64")
        start=j[:,0]+a[:,1]
        plan=np.column_stack((a[:,0],start,start+a[:,2]))
        assert x.schedule_hash(plan)==best
        cert,_=at_limit(c["plant"],x.cm.ledger(j,plan,H,entry),initial,r["limit_C"])
        assert cert["safe"] and abs(cert["J"]-r["J"])<1e-7 and cert["upper"]<=r["limit_C"]+1e-7
        rows.append(dict(case=name,arm=r["arm"],limit_C=r["limit_C"],winner=best,
                         independent_error_J=auditor.check(plan,cs[best])))
    return rows


if __name__=="__main__":
    if len(sys.argv)>1:
        print(json.dumps(verify(sys.argv[1])))
    else:
        names=sorted({json.loads(gzip.decompress(f.read_bytes()))["case"] for f in (HERE/"receipts").glob("*.json.gz")})
        def group(name):
            return json.loads(subprocess.check_output([sys.executable,"-X","utf8",__file__,name]))
        with ThreadPoolExecutor(3) as pool:
            rows=[r for part in pool.map(group,names) for r in part]
        with (HERE/"audit.csv").open("w",newline="") as f:
            w=csv.DictWriter(f,fieldnames=list(rows[0]),lineterminator="\n")
            w.writeheader();w.writerows(rows)
