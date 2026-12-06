"""Replay all distinct delivered schedules, including alternatives, with an independent integral."""
import base64
import csv
import json
import subprocess
import sys
from types import SimpleNamespace
from experiment import CFG,HERE,PROJECT,Study,archive,np,x
from selection import read
sys.path.insert(0,str(PROJECT/"prefinal_quality"))
from audit_energy import Audit


def check(cid):
    stages=["singles","combo"] if cid in CFG["discovery"] else ["validation"]
    old=archive(cid)
    ctx=Study(old["case"])
    oracle=Audit(SimpleNamespace(j=ctx.j,H=ctx.H,plant=ctx.plant,ini=ctx.ini,entry=ctx.entry))
    tested={};count=0
    for stage in stages:
        r=read(stage,cid)
        assert r["jobs_hash"]==x.schedule_hash(ctx.j)
        for arm in r["arms"].values():
            ids=set(arm["seeds"]+arm["proposals"])
            assert len(ids)==arm["certificates"] and len(ids)<=24 and len(arm["seeds"])<=20
            assert len(arm["picks"])==len(arm["proposals"])<=4
            maps=[r["certs"][s]["mapping"] for s in arm["picks"]]
            assert len(set(maps))==len(maps)
            for seed,k in zip(arm["picks"],arm["proposals"]):
                assert seed in arm["seeds"] and r["certs"][seed]["safe"]
                assert r["certs"][seed]["mapping"]==r["certs"][k]["mapping"]
            feasible=[k for k in ids if r["certs"][k]["safe"]]
            assert arm["winner"]==min(feasible,key=lambda k:(r["certs"][k]["J"],k),default=None)
            count+=1
        for k,blob in r["plans"].items():
            if k in tested:continue
            cols=np.frombuffer(base64.b64decode(blob),dtype="<u2").astype(np.int64).reshape(-1,3)
            f,durstart,dur=cols.T
            start=ctx.j[:,0]+durstart
            p=np.column_stack((f,start,start+dur))
            assert x.schedule_hash(p)==k
            tested[k]=oracle.check(p,r["certs"][k])
    path=HERE/"checks";path.mkdir(exist_ok=True)
    (path/(cid+".json")).write_text(json.dumps(dict(case=cid,arms=count,unique_winners=len(tested),
                                                max_error_J=max(tested.values(),default=0.))))


if __name__=="__main__":
    if sys.argv[1] in ("--all","--summary"):
        rows=[]
        for cid in CFG["discovery"]+CFG["validation"]:
            if sys.argv[1]=="--all":
                subprocess.run([sys.executable,__file__,cid],check=True)
            rows.append(json.loads((HERE/"checks"/(cid+".json")).read_text()))
        with (HERE/"audit.csv").open("w",newline="") as fp:
            w=csv.DictWriter(fp,fieldnames=list(rows[0]),lineterminator="\n");w.writeheader();w.writerows(rows)
    else:check(sys.argv[1])
