"""Rebuild legal calendars, continuous certificates and independently integrated energies."""
import base64
import csv
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from runtime import HERE,PROJECT,x,np,read,source,setup,at_limit
from scipy.linalg import expm


def audit(cid):
    old=read(source(cid))
    c=old["case"]
    plant,entry,ini,h,j,H=setup(c)
    paths=sorted((HERE/"results").glob(f"*_{cid}.json.gz"))+sorted((HERE/"results").glob(f"thermal_{cid}_*.json.gz"))
    transitions={}
    integrated={}
    rows=[]
    for path in paths:
        r=read(path)
        assert r["case"]==c and r["jobs_hash"]==x.schedule_hash(j)
        limit=r.get("limit_C",80)
        for arm,a in r["arms"].items():
            certs=a["certificates"]
            k=a["winner"]
            best=min((key for key,v in certs.items() if v["safe"]),key=lambda key:(certs[key]["J"],key),default=None)
            assert k==best and len(certs)<=24 and len(a["seeds"])<=20
            if "refinements" in a:
                steps=[(u["origin"],u["result"]) for u in a["refinements"]]
            else:
                steps=list(zip(a["picks"],a["refined"]))
            assert len(steps)<=4 and all(certs[u]["mapping"]==certs[v]["mapping"] for u,v in steps)
            if k is None:
                continue
            p=a["plan"]
            if isinstance(p,str):
                raw=np.frombuffer(base64.b64decode(p),dtype="<u2").astype(np.int64).reshape(-1,3)
                start=j[:,0]+raw[:,1]
                p=np.column_stack((raw[:,0],start,start+raw[:,2]))
            else:
                p=np.asarray(p)
            assert x.schedule_hash(p)==k
            x.cm.validate(j,p,H,entry)
            L=x.cm.ledger(j,p,H,entry)
            v,_=at_limit(c["plant"],L,ini,limit)
            assert v["safe"] and v["upper"]<=limit+1e-7 and abs(v["J"]-certs[k]["J"])<1e-7
            if k not in integrated:
                z=np.r_[ini,1.,0.]
                peak=35+max(ini[x.px.obs])
                for dt,row in zip(np.diff(L[0]),L[1]):
                    key=(int(dt),tuple(row))
                    if key not in transitions:
                        b=plant.beta*row[8:]
                        A=np.zeros((10,10))
                        A[:8,:8]=(-plant.K+np.diag(b))/plant.C[:,None]
                        A[:8,8]=row[:8]/plant.C
                        A[9,:8]=b
                        A[9,8]=sum(row[:8])+.3
                        transitions[key]=expm(A*dt/10000)
                    z=transitions[key]@z
                    peak=max(peak,35+max(z[x.px.obs]))
                integrated[k]=z[9],peak
            independent,peak=integrated[k]
            error=abs(independent-v["J"])
            assert error<1e-6 and peak<=v["upper"]+1e-7
            rows.append(dict(case=cid,limit_C=limit,arm=arm,winner=k,J=v["J"],upper_C=v["upper"],independent_error_J=error))
    folder=HERE/"checks";folder.mkdir(exist_ok=True)
    import json
    (folder/("audit_"+cid+".json")).write_text(json.dumps(rows))


if __name__=="__main__":
    if len(sys.argv)>1:
        audit(sys.argv[1])
    else:
        cases=sorted({read(p)["case"]["id"] for p in (HERE/"results").glob("*.json.gz")})
        with ThreadPoolExecutor(3) as pool:
            list(pool.map(lambda c:subprocess.run([sys.executable,__file__,c],check=True),cases))
