"""Execute QLDP, registered F-QLDP and fixed-two C independently, one core per worker."""
from pathlib import Path
import os, sys, time, gzip, json, hashlib, random, inspect

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import design

entry = design.FAST/"runner.py"
src = entry.read_bytes()
assert design.digest(src) == "ea2a42bf35d6436e21e119579f351328ebf01f8c1b42bbcab67af0985ce03aa5"
assert design.digest((design.FAST/"reduced.py").read_bytes()) == "a1a5f07ed466a5c26709c8e6b0fdc4225f77f6525c8bea9ded6cd905f02f7020"
src = src.decode()
# Import the pinned bindings and streaming functions, excluding its input loader
# and batch loop. Use a dedicated namespace so their globals stay unchanged.
ctx = dict(__file__=str(entry), __name__="paired_bindings")
setup = src[:src.index("src=Path(")] + src[src.index("def stream_function()"):src.index("arms=['F4'")]
exec(compile(setup,str(entry),"exec"),ctx)
st, vr, block, reduced, lean, np = [ctx[t] for t in ("st","vr","block","reduced","lean","np")]
k, lane, lanes, core, limit = map(int,sys.argv[1:])
assert st.original is vr.original and block.local is st.local
assert Path(vr.__file__).resolve()==ctx["D"]/"variants.py"
assert Path(st.__file__).resolve()==ctx["E"]/"localstudy/src/standalone.py"
assert Path(reduced.__file__).resolve()==design.FAST/"reduced.py"
assert reduced.grid["Freq2"]==(2,1,False)
assert os.sched_getaffinity(0)=={core} and k in (2,4)
assert all(os.environ[v]=="1" for v in ("OPENBLAS_NUM_THREADS","OMP_NUM_THREADS","NUMBA_NUM_THREADS","MKL_NUM_THREADS"))

# Only the direct-solver loop changes in C. Identical timing reconstruction,
# ±2 frequency kernel and continuous validation, no storage for initial fallback.
def fixed_two():
    original = inspect.getsource(vr.original)
    start = original.index("        if direct:")
    end = original.index("        elapsed=time.perf_counter()-start",start)
    body = """
        assert direct
        after=[];picks=[]
        for p in stream(active_policy,ms,modes,j,H,entry,plant,ini,case,limit,start+600.):
            h=x.schedule_hash(p);picks.append(h)
            t0=time.perf_counter()
            z=x.retime(j,p,H,entry,None,ini[None,:]*plant.beta)
            assert np.array_equal(z[:,0]>=8,p[:,0]>=8)
            refine_time+=time.perf_counter()-t0
            after.append(submit(z,'joint',h))
            if len(picks)==2 or done():break
        stats.update(seeds_for_joint=picks,joint_results=after,screen_attempts=active_policy.checks)
        candidate_time=time.perf_counter()-tick-refine_time-cert_time
        construct_time=0.
"""
    ns = dict(vr.original.__globals__,stream=ctx["stream"])
    exec(compile(original[:start]+body+original[end:],"<fixed-two>","exec"),ns)
    return ns["solve_case"]

fixed = fixed_two()
def tap(*args,**kw):
    solver = vr.run if arm=="F4" else ctx["extended"] if arm=="Freq2" else fixed
    return solver(*args,**kw)
st.original=tap
st.formal.solve_case=st.solve
st.routing.select=st.select

m=design.checked()
cases=m["cases"]
out=Path(os.environ["OUT"])
out.mkdir(parents=True,exist_ok=True)
rep=int(os.environ.get("REPEAT","0"))
subset=os.environ.get("SUBSET")
if subset:
    chosen=set(Path(subset).read_text().splitlines())
    assert chosen<=cases.keys()
else:
    chosen=set(cases)
tags=sorted(t for t in chosen if len(cases[t]["counts"][0])==k)
random.Random(2026122807+k).shuffle(tags)
tags=tags[lane::lanes][:limit or None]
if rep%2: tags.reverse()
assert not any((out/(t+".gz")).exists() for t in tags)
def order(t):
    a=list(design.ARMS)
    random.Random("paired-C:"+t).shuffle(a)
    i=rep%len(a)
    return a[i:]+a[:i]
old=json.loads((design.LEAN/"manifest.json").read_bytes())
warm=next(c for c in old["cases"].values() if len(c["counts"][0])==k and len(c["counts"])==2 and c["ambient_C"]==35 and c["deadline_ms"]==35 and sum(c["counts"][0])==128)
work=[(None,a,warm) for a in design.ARMS]+[(t,a,cases[t]) for t in tags for a in order(t)]
if k==4:
    batch=st.e.records([c for t,a,c in work])

def solve(c):
    st.menu.cache_clear()
    vr.enable(lean)
    reduced.stats.clear()
    assert st.local.exact_menu is vr.quota_menu and vr.cfg==lean
    if arm!="F4":
        reduced.params=reduced.grid["Freq2"]
        st.x.retime=reduced.retime
    assert st.x.retime is (vr.retime if arm=="F4" else reduced.retime)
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
    assert len(seeds)==len(tuned)<=(2 if arm=="C" else 4) and z["screen_attempts"]<=384
    initial=arm=="F4" or (arm=="Freq2" and not any(cert[h]["safe"] for h in tuned))
    assert set(cert)==set(tuned+(list(seeds) if initial else []))
    assert w==min((h for h,v in cert.items() if v["safe"]),key=lambda h:(cert[h]["J"],h),default=None)
    assert not w or st.x.schedule_hash(r["plans"][w])==w
    row=dict(status="ok" if w else "temperature" if cert else "timing" if z["screen_attempts"] else "empty",
             cpu=cpu,wall=wall,checks=z["screen_attempts"],pairs=list(zip(seeds,tuned)),winner=w,
             cert={h:[bool(v["safe"]),float(v["J"]),float(v["peak"]),float(v["upper"]),v["mapping"]] for h,v in cert.items()},
             ct=z["stage_s"]["certificate"],dp=z["stage_s"]["refine"],jobs=r["jobs_hash"],menu=z["local_hash"],
             inlet=float(r["history"]["entry_peak"]))
    return row,r["plans"][w] if w else None

buf={}; plans={}; i=0
print("ready",k,core,len(tags),flush=True)
for t,arm,c in work:
    row, plan=solve(c)
    row["slots"]=reduced.stats.copy()
    if t is None:
        assert row["winner"]
        if arm=="F4": block.warm(c)
        continue
    buf[arm]=row
    if plan is not None: plans[row["winner"]]=plan
    if len(buf)==3:
        b,f,u=[buf[a] for a in design.ARMS]
        for a,v in buf.items():
            assert [p for p,q in v["pairs"]]==[p for p,q in b["pairs"][:len(v["pairs"])]]
            assert all(v.get(x)==b.get(x) for x in ("menu","jobs","inlet"))
            assert all(max(z[2:4])<=80 for z in v["cert"].values() if z[0])
            for h,z in v["cert"].items():
                if h in b["cert"]: assert b["cert"][h]==z
        assert u["pairs"]==f["pairs"][:2]
        assert all(z==f["cert"][h] for h,z in u["cert"].items())
        assert not u["winner"] or u["winner"]==f["winner"]
        dst=out/(t+".gz")
        obj=dict(arms=buf,core=core,input=design.key(c))
        if os.getenv("KEEP_PLANS")=="1":
            obj["plans"]={h:p.tolist() for h,p in plans.items()}
        dst.with_suffix(".tmp").write_bytes(gzip.compress(json.dumps(obj,allow_nan=False,separators=(",",":")).encode(),mtime=0))
        dst.with_suffix(".tmp").replace(dst)
        buf={};plans={};i+=1
        if i<3 or i%25==0 or i==len(tags):
            print(core,i,len(tags),t,f["status"],round(f["cpu"],4),flush=True)
assert i==len(tags) and not buf
