"""Run QLDP, five P choices and a second implementation of full search independently."""
from pathlib import Path
import os,sys,hashlib,random,gzip,time,json
sys.path.insert(0,str(Path(__file__).resolve().parent))
from protocol import ARMS,RADII,order,sample,PRIOR,FIXED
os.environ.update(C_DIR=str(FIXED),RUN="main")
src=(PRIOR/"run.py").read_bytes()
assert hashlib.sha256(src).hexdigest()=="08cb81f06811df22e6011362b00be82e935485bdd1645ea40e8c9db761e74539"
assert hashlib.sha256((PRIOR/"score.py").read_bytes()).hexdigest()=="a94123ba0255b5ef684d355ec4778df148a58c3914c0c0e03927680365d11cae"
# Reuse P's mapping construction and scoring verbatim. Do not run its batch loop.
ns=dict(__file__=str(PRIOR/"run.py"),__name__="pinned_P")
exec(compile(src.decode().rsplit("m=design.checked()",1)[0],ns["__file__"],"exec"),ns)
st,vr,block,reduced,lean,design,k,lane,lanes,core,limit=(
    ns[x] for x in "st vr block reduced lean design k lane lanes core limit".split())
assert not ns["diag"] and reduced.grid["Control"]==(8,1,False)
m=design.checked()
cases=m["cases"]
out=Path(os.environ["OUT"])
rep=int(os.environ.get("REPEAT","0"))
assert rep in (0,1,2)
tags=sorted(t for t in cases if len(cases[t]["counts"][0])==k)
random.Random(2026122862+k).shuffle(tags)
tags=tags[lane::lanes]
if rep:
    tags=[t for t in tags if sample(m["meta"][t])]
    if rep==1: tags.reverse()
tags=tags[:limit or None]
assert not any((out/(t+".gz")).exists() for t in tags)
old=json.loads((design.LEAN/"manifest.json").read_bytes())
warm=next(c for c in old["cases"].values() if len(c["counts"][0])==k and len(c["counts"])==2 and c["ambient_C"]==35 and c["deadline_ms"]==35 and sum(c["counts"][0])==128)
work=[(None,a,warm) for a in ARMS]+[(t,a,cases[t]) for t in tags for a in order(t,rep)]
if k==4:
    batch=st.e.records([c for t,a,c in work])

def solve(c,arm):
    ns["arm"]="F4" if arm=="QLDP" else "P"
    st.menu.cache_clear()
    vr.enable(lean)
    reduced.stats.clear()
    assert st.local.exact_menu is vr.quota_menu and vr.cfg==lean
    # Full uses Lean's native kernel. Grid is the independent all-frequency run
    # of the same code as P1..P4, with 8 GPU and 4 NPU states.
    if arm in RADII:
        reduced.params=(RADII[arm],1,False)
        st.x.retime=reduced.retime
    assert st.x.retime is (reduced.retime if arm in RADII else vr.retime)
    it=batch if k==4 else st.e.records([c])
    tc=time.process_time()
    tw=time.perf_counter()
    try:
        r=next(it)
    except RuntimeError as exc:
        if k!=2 or "infeasible" not in str(exc).lower(): raise
        proof=st.e.witness(c,st.x.px.dur)
        assert proof
        return dict(status="proof",cpu=time.process_time()-tc,wall=time.perf_counter()-tw,
                    checks=0,pairs=[],cert={},winner=None,ct=0.,dp=0.,proof=proof),None
    cpu=time.process_time()-tc
    wall=time.perf_counter()-tw
    z=r["methods"]["Proposed"]
    cert=r["certificates"]
    w=z["winner"]
    assert r["case"]==c and r["history"]["safe"] and not z["timeout"],(c,r["history"])
    seeds=z["seeds_for_joint"]
    tuned=z.get("joint_results",[])
    assert len(seeds)==len(tuned)<=(2 if arm!="QLDP" else 4) and z["screen_attempts"]<=384
    initial=arm=="QLDP"
    assert set(cert)==set(tuned+(list(seeds) if initial else []))
    assert w==min((h for h,v in cert.items() if v["safe"]),key=lambda h:(cert[h]["J"],h),default=None)
    assert not w or st.x.schedule_hash(r["plans"][w])==w
    row=dict(status="ok" if w else "temperature" if cert else "timing" if z["screen_attempts"] else "empty",
             cpu=cpu,wall=wall,checks=z["screen_attempts"],pairs=list(zip(seeds,tuned)),winner=w,
             cert={h:[bool(v["safe"]),float(v["J"]),float(v["peak"]),float(v["upper"]),v["mapping"]] for h,v in cert.items()},
             ct=z["stage_s"]["certificate"],dp=z["stage_s"]["refine"],jobs=r["jobs_hash"],menu=z["local_hash"],
             inlet=float(r["history"]["entry_peak"]))
    if "ranking" in z:
        row["rank"]=z["ranking"]
        assert len(seeds)==len(row["rank"]["ids"])
    row["cand"]=z["stage_s"]["candidate"]
    return row,r["plans"][w] if w else None

buf={};plans={};i=0
print("ready",k,core,len(tags),flush=True)
for t,arm,c in work:
    row,plan=solve(c,arm)
    row["slots"]=reduced.stats.copy()
    if t is None:
        assert row["winner"]
        if arm=="QLDP":block.warm(c)
        continue
    buf[arm]=row
    if plan is not None:plans[row["winner"]]=plan
    if len(buf)!=len(ARMS):continue
    q=buf["QLDP"]
    pool=[a for a,b in q["pairs"]]
    for name,y in buf.items():
        assert all(y.get(x)==q.get(x) for x in ("menu","jobs","inlet","checks"))
        for h,z in y["cert"].items():
            if h in q["cert"]:assert q["cert"][h]==z
            assert not z[0] or max(z[2:4])<=80
        if name=="QLDP" or not pool:continue
        info=y["rank"]
        assert info["pool"]==pool and [pool[i] for i in info["ids"]]==[p for p,h in y["pairs"]]
        assert len(info["ids"])==min(2,len(pool))
        assert all(info[x]==buf["P2"]["rank"][x] for x in ("ids","states","values"))
        if name=="Full":assert all(p in q["pairs"] for p in y["pairs"])
    dst=out/(t+".gz")
    obj=dict(arms=buf,core=core,input=design.key(c))
    if not rep:obj["plans"]={h:p.tolist() for h,p in plans.items()}
    dst.with_suffix(".tmp").write_bytes(gzip.compress(json.dumps(obj,allow_nan=False,separators=(",",":")).encode(),mtime=0))
    dst.with_suffix(".tmp").replace(dst)
    buf={};plans={};i+=1
    if i<3 or i%25==0 or i==len(tags):
        print(core,i,len(tags),t,row["status"],round(row["cpu"],4),flush=True)
assert i==len(tags) and not buf
