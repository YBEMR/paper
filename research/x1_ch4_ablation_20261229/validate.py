"""Verify the archived pairs, all four comparisons and the original two-arm witnesses."""
import os,sys,hashlib,math,json
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from bindings import BASE,ARMS,panel,source,order
source(BASE/"bundle.py","65cfdc2f19376db917f9fde777d56fd246ea606410eca1bb555d2d005809d2cd")
import bundle as io

EPS=1e-9  # J, same tolerance as the reference study

def key(c):
    x={k:v for k,v in c.items() if k!='id'}
    return hashlib.sha256(json.dumps(x,sort_keys=True,separators=(',',':')).encode()).hexdigest()

def energy(y):
    if y["winner"]:
        return y["cert"][y["winner"]][1]

def reference():
    # Compare non-clock fields with the frozen two-arm observations, never import their times.
    manifest=source(BASE/"SHA256SUMS","da9db75b3d26ccab5bf64c930d53162a92fac391e36c29481392fe5f8f183da1")
    names=[]
    for line in manifest.splitlines():
        sha,rel=line.split(maxsplit=1)
        if rel.startswith("observations/batch"):
            assert hashlib.sha256((BASE/rel).read_bytes()).hexdigest()==sha,rel
            names.append(rel)
    assert sorted(names)==[f"observations/batch{i:02d}.jsonl.xz" for i in range(26)]
    return io.read(BASE/"observations")

def validate(t,d,ref):
    c=panel["cases"][t]
    A=d["arms"]
    assert d["input"]==ref["input"]==key(c) and d["core"]==ref["core"]
    assert (d["core"]<6)==(len(c["counts"][0])==2)
    assert list(A)==order(t,0) and list(d["repeat"])==order(t,1)
    assert d["repeat_signature"]==io.fingerprint(d)
    assert {y["winner"] for y in A.values()}-{None}==set(d["plans"])
    for a in ("QLDP","Full"):
        assert io.slim(A[a])==io.slim(ref["arms"][a]),(t,a)
    assert all(d["plans"][h]==v for h,v in ref["plans"].items())
    q,f,b,p=[A[k] for k in ARMS]
    pool=[s for s,h in q["pairs"]]
    n=len(pool)
    assert n==len({q["cert"][s][4] for s in pool})<=4 and 0<=q["checks"]<=384
    assert b["pairs"]==p["pairs"] and f["pairs"]==q["pairs"][:2]
    for name,y in A.items():
        assert all(q.get(k)==y.get(k) for k in ("jobs","menu","inlet","checks"))
        for times in (io.times(y),d["repeat"][name]):
            assert times["cpu"]>0 and times["wall"]>0
            assert all(math.isfinite(v) and v>=0 for v in times.values())
        cert=y["cert"]
        assert y["winner"]==min((h for h,v in cert.items() if v[0]),key=lambda h:(cert[h][1],h),default=None)
        wanted={h for s,h in y["pairs"]}
        if name in ("QLDP","Both"):
            wanted.update(s for s,h in y["pairs"])
        assert set(cert)==wanted
        if y["status"]=="proof":
            assert not cert and y["proof"]["weighted_tick_capacity"]<y["proof"]["weighted_tick_demand"]
        else:
            assert y["status"]==("ok" if y["winner"] else "temperature" if cert else "timing" if y["checks"] else "empty")
        for s,h in y["pairs"]:
            assert q["cert"][s][4]==cert[h][4]
        for h,v in cert.items():
            assert v==q["cert"][h] and 0<v[1]<math.inf and (not v[0] or max(v[2:4])<=80.)
        if y["winner"]:
            assert q["winner"] and energy(y)>=energy(q)-EPS
        if n and name!="QLDP":
            r=y["rank"]
            assert r["pool"]==pool
            v=r["values"]
            if name!="First" and n>2:
                assert len(v)==n and all(0<x<math.inf for x in v) and r["states"]>0
                ids=sorted(sorted(range(n),key=lambda i:(round(v[i],10),i))[:2])
            else:
                assert not v and r["states"]==0
                ids=list(range(min(n,2)))
            assert ids==r["ids"] and y["pairs"]==[q["pairs"][i] for i in ids]
    if n:
        assert all(p["rank"][k]==b["rank"][k] for k in ("values","ids","states"))
    if p["winner"]:
        assert b["winner"] and energy(b)<=energy(p)+EPS

def rows():
    seen=set()
    for (t,d),(u,old) in zip(io.read(),reference(),strict=True):
        assert t==u and t not in seen
        validate(t,d,old)
        seen.add(t)
        yield t,d
    assert seen==set(panel["cases"])
    print("PASS",len(seen),"paired inputs, both runs, two reference methods, four validated arms",flush=True)
