"""Independent paired calls, or a separate all-mappings diagnostic."""
from pathlib import Path
import os,sys,hashlib,random,gzip,time,json,inspect
ROOT=Path(__file__).resolve().parent
BASE=Path(os.environ.get("C_DIR",ROOT.parent/"x1_ch4_fixed2_20261228"))
raw=(BASE/"run.py").read_bytes()
assert hashlib.sha256(raw).hexdigest()=="dbe23a1d1cc9c2a83aefa80fd9e11574f5de416de0f9d8b4e3e57c90f50b4b86"
assert hashlib.sha256((BASE/"design.py").read_bytes()).hexdigest()=="7d559b8d09551c62ce4ced53b46db2d2f7300720bd107e34882cbc6915c29279"
# Reuse the exact three prior callables, path and pin checks, affinity & solver setup.
ns=dict(__file__=str(BASE/"run.py"),__name__="pinned_C")
exec(compile(raw.decode().split("m=design.checked()")[0],ns["__file__"],"exec"),ns)
st,vr,block,reduced,lean,np,ctx,fixed,design,k,lane,lanes,core,limit=(
    ns[x] for x in "st vr block reduced lean np ctx fixed design k lane lanes core limit".split())
sys.path.insert(0,str(ROOT))
import score
mode=os.getenv("RUN","main")
assert mode in ("main","all4")
diag=mode=="all4"
arms=("All4",) if diag else ("F4","Freq2","C","P")
def engine():
    orig=inspect.getsource(vr.original)
    start=orig.index("        if direct:")
    end=orig.index("        elapsed=time.perf_counter()-start",start)
    body="""
        assert direct
        after=[];picks=[]
        plans=list(stream(active_policy,ms,modes,j,H,entry,plant,ini,case,limit,start+600.))
        assert len(plans)<=4
        candidate_time=time.perf_counter()-tick
        cpu0=time.process_time()
        wall0=time.perf_counter()
        if len(plans)>2 or (diag and plans):
            values,states=score.scores(rt,j,plans,H,entry,ini*plant.beta)
            ids=score.choose(values)
        else:
            values,states,ids=[],0,list(range(len(plans)))
        nomination_time=time.perf_counter()-wall0
        info=dict(score_s=time.process_time()-cpu0,values=values,states=states,ids=ids,
                  pool=[x.schedule_hash(p) for p in plans])
        if diag:
            for label,step in [('fixed',H+1),('dense',1)]:
                info[label]=score.scores(rt,j,plans,H,entry,ini*plant.beta,step)[0]
            ids=list(range(len(plans)))
        for i in ids:
            p=plans[i];h=info['pool'][i];picks.append(h)
            t0=time.perf_counter()
            z=x.retime(j,p,H,entry,None,ini[None,:]*plant.beta)
            assert np.array_equal(z[:,0]>=8,p[:,0]>=8)
            refine_time+=time.perf_counter()-t0
            after.append(submit(z,'joint',h))
            if done():break
        stats.update(seeds_for_joint=picks,joint_results=after,screen_attempts=active_policy.checks,ranking=info)
        construct_time=0.
"""
    scope=dict(vr.original.__globals__,stream=ctx["stream"],rt=reduced.rt,score=score,diag=diag)
    exec(compile(orig[:start]+body+orig[end:],"<potential>","exec"),scope)
    return scope["solve_case"]
potential=engine()
def tap(*args,**kw):
    solver=vr.run if arm=="F4" else ctx["extended"] if arm=="Freq2" else fixed if arm=="C" else potential
    return solver(*args,**kw)
st.original=tap
m=design.checked()
cases=m["cases"]
out=Path(os.environ["OUT"])
out.mkdir(parents=True,exist_ok=True)
rep=int(os.environ.get("REPEAT","0"))
assert 0<=rep<=3
tags=sorted(t for t in cases if len(cases[t]["counts"][0])==k)
random.Random(2026122818+k).shuffle(tags)
tags=tags[lane::lanes]
if rep:
    tags=[t for t in tags if (m['meta'][t]['pair']-1)%10==0]
    if rep%2:tags.reverse()
if os.getenv("SUBSET"):
    keep=Path(os.environ['SUBSET']).read_text().splitlines()
    tags=[t for t in tags if t in keep]
tags=tags[:limit or None]
assert not any((out/(t+".gz")).exists() for t in tags)
def order(t):
    a=list(arms)
    random.Random("potential-v1:"+t).shuffle(a)
    return a[rep:]+a[:rep]
old=json.loads((design.LEAN/"manifest.json").read_bytes())
warm=next(c for c in old["cases"].values() if len(c["counts"][0])==k and len(c["counts"])==2 and c["ambient_C"]==35 and c["deadline_ms"]==35 and sum(c["counts"][0])==128)
work=[(None,a,warm) for a in arms]+[(t,a,cases[t]) for t in tags for a in order(t)]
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
    assert len(seeds)==len(tuned)<=(2 if arm in ("C","P") else 4) and z["screen_attempts"]<=384
    initial=arm=="F4" or (arm=="Freq2" and not any(cert[h]["safe"] for h in tuned))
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
        assert len(seeds)==(len(row["rank"]["pool"]) if diag else len(row["rank"]["ids"]))
    row["cand"]=z["stage_s"]["candidate"]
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
    if len(buf)==len(arms):
        if not diag:
            b,f,u,v=[buf[a] for a in arms]
            pool=[p for p,h in b["pairs"]]
            for y in buf.values():
                assert all(y.get(x)==b.get(x) for x in ("menu","jobs","inlet"))
                for h,z in y["cert"].items():
                    if h in b["cert"]:assert b["cert"][h]==z
                    assert not z[0] or max(z[2:4])<=80
            assert [p for p,q in f["pairs"]]==pool[:len(f["pairs"])]
            assert u["pairs"]==f["pairs"][:2]
            assert not u["winner"] or u["winner"]==f["winner"]
            assert v["checks"]==b["checks"]
            if pool:
                info=v["rank"]
                assert info["pool"]==pool and [pool[i] for i in info["ids"]]==[p for p,h in v["pairs"]]
                assert len(info["ids"])==min(2,len(pool))
                for p,h in v["pairs"]:
                    if p in dict(f["pairs"]):
                        assert (p,h) in f["pairs"] and v["cert"][h]==f["cert"][h]
        dst=out/(t+".gz")
        obj=dict(arms=buf,core=core,input=design.key(c))
        if rep==0 and not diag:
            obj["plans"]={h:p.tolist() for h,p in plans.items()}
        dst.with_suffix(".tmp").write_bytes(gzip.compress(json.dumps(obj,allow_nan=False,separators=(",",":")).encode(),mtime=0))
        dst.with_suffix(".tmp").replace(dst)
        buf={};plans={};i+=1
        if i<3 or i%25==0 or i==len(tags):
            print(core,i,len(tags),t,row['status'],round(row["cpu"],4),flush=True)
assert i==len(tags) and not buf
