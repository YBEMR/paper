"""Same solve(), wrapper, warmup and full-frequency backend as the preceding radius experiment."""
import os,sys,hashlib,gzip,json
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import protocol
source=(protocol.RADIUS/"run.py").read_bytes()
assert hashlib.sha256(source).hexdigest()=="ca34afbeec3aaf27057c8569c400c7f0440ddf4a07d7cb1cd0c5b8f0d286fd2e"
# Keep the exact setup and timed solve(). Select the study inputs outside solve().
# Reverse the lane's case order and arm order in pass 2. No overlap with the old panel.
prefix=source.decode().split("buf={};plans={};i=0")[0]
assert prefix.count("\nm=design.checked()\n")==1
assert int(os.environ.get('REPEAT','0')) in (0,1)
prefix=prefix.replace("\nm=design.checked()\n","\nm=protocol.manifest()\n").replace("2026122862+k","2026122883+k")
exec(compile(prefix,str(protocol.RADIUS/"run.py"),"exec"),globals())
assert tuple(ARMS)==("QLDP","Full") and not RADII and len(cases)==2600
print("ready",k,core,len(tags),flush=True)
buf={};plans={};done=0
for t,arm,c in work:
    y,plan=solve(c,arm)
    assert st.x.retime is vr.retime and not reduced.stats
    if t is None:
        assert y["winner"]
        if arm=="QLDP":block.warm(c)
        continue
    buf[arm]=y
    if plan is not None:plans[y["winner"]]=plan
    if len(buf)<2:continue
    q,p=buf['QLDP'],buf['Full']
    assert all(q.get(f)==p.get(f) for f in ('menu','jobs','inlet','checks'))
    pool=[a for a,b in q["pairs"]]
    if pool:
        r=p["rank"]
        assert r["pool"]==pool and len(r['ids'])==min(2,len(pool))
        assert [q["pairs"][i] for i in r["ids"]]==p["pairs"]
        assert all(q["cert"][h]==v for h,v in p["cert"].items())
    else: assert not p["pairs"]
    assert all(not y[0] or max(y[2:4])<=80 for y in q["cert"].values())
    dst=out/(t+".gz")
    obj=dict(arms=buf,core=core,input=design.key(c),plans={h:p.tolist() for h,p in plans.items()})
    dst.with_suffix(".tmp").write_bytes(gzip.compress(json.dumps(obj,allow_nan=False,separators=(",",":")).encode(),mtime=0))
    dst.with_suffix(".tmp").replace(dst)
    buf={};plans={};done+=1
    if done<3 or done%40==0 or done==len(tags):print(core,done,len(tags),t,q['status'],p['status'],flush=True)
assert done==len(tags) and not buf
