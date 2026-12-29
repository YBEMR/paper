"""Two controls on the official full-frequency driver. Each call solves from scratch."""
import os,sys,inspect,gzip,json,hashlib
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from bindings import BASE,source,once,protocol

# Use the registered harness through its timed solve(), without its two-arm output loop.
raw = source(BASE/"run.py","f7a833dcab5529dc2bbe3d336ed7794af2c84419da635600c07733304987cd7e")
prefix = raw[raw.index("source=(protocol.RADIUS"):raw.index("assert tuple(ARMS)")]
exec(compile(prefix.split("exec(compile(prefix,")[0],str(BASE/"run.py"),"exec"),globals())
# Only Both needs to allow a selected initial schedule in addition to the tuned one.
prefix=once(prefix,'initial=arm=="QLDP"','initial=arm in ("QLDP","Both")')
exec(compile(prefix,str(protocol.RADIUS/"run.py"),"exec"),globals())
assert tuple(ARMS)==("QLDP","First","Both","Full") and not RADII and len(cases)==2600

# Compile two isolated variants of the P engine once, outside the solver timer.
# All arms generate the SAME pool (up to 4). First still checks the whole pool.
def control(arm):
    s=inspect.getsource(ns["engine"])
    if arm=="First":
        a=s.index("        if len(plans)>2")
        b=s.index("        nomination_time=",a)
        s=s[:a]+"        values,states,ids=[],0,list(range(min(2,len(plans))))\n"+s[b:]
    else:
        assert arm=="Both"
        s=once(s,"            t0=time.perf_counter()",
               "            assert submit(p,'construct',i+1)==h\n            t0=time.perf_counter()")
    scope=ns.copy()
    exec(compile(s,"<"+arm+">","exec"),scope)
    return scope["engine"]()
engines={"First":control("First"),"Both":control("Both"),"Full":ns["potential"]}
engines["QLDP"]=engines["Full"]  # bypassed by the registered F4 branch

print("ready",k,core,len(tags),flush=True)
buf={};plans={};done=0
for t,arm,c in work:
    ns["potential"]=engines[arm]
    y,plan=solve(c,arm)
    assert st.x.retime is vr.retime and not reduced.stats
    if t is None:
        assert y["winner"]
        if arm=="QLDP":block.warm(c)
        continue
    buf[arm]=y
    if plan is not None:plans[y["winner"]]=plan
    if len(buf)<len(ARMS):continue
    q,f,b,p=(buf[a] for a in ARMS)
    pool=[h for h,z in q["pairs"]]
    assert f["pairs"]==q["pairs"][:2] and b["pairs"]==p["pairs"]
    for x in (f,b,p):
        assert all(q.get(key)==x.get(key) for key in ("menu","jobs","inlet","checks"))
        if pool:
            r=x["rank"]
            assert r["pool"]==pool and len(r['ids'])==min(2,len(pool))
            assert [q["pairs"][i] for i in r["ids"]]==x["pairs"]
        assert all(q["cert"][h]==v for h,v in x["cert"].items())
    if pool:
        assert all(p['rank'][key]==b['rank'][key] for key in ('ids','values','states'))
    assert all(not v[0] or max(v[2:4])<=80 for v in q["cert"].values())
    dst=out/(t+".gz")
    obj=dict(arms=buf,core=core,input=design.key(c),plans={h:p.tolist() for h,p in plans.items()})
    dst.with_suffix(".tmp").write_bytes(gzip.compress(json.dumps(obj,allow_nan=False,separators=(",",":")).encode(),mtime=0))
    dst.with_suffix(".tmp").replace(dst)
    buf={};plans={};done+=1
    if done<3 or done%40==0 or done==len(tags):print(core,done,len(tags),t,q['status'],p['status'],flush=True)
assert done==len(tags) and not buf
