"""Isolated observer for production records. Exactly one solve per worker."""
from pathlib import Path
import contextlib, time, sys, platform
sys.path.insert(0,str(Path(__file__).resolve().parent))
from evidence import *
sys.path.insert(0,str(HY))
from hybrid import Observe, environment, encoded, digest


def execute(env,tag,arm,rep,target):
    c=data(ALG/"cases.json")[tag]
    x=env["x"]; np=env["np"]; e=env["algorithm"]
    if arm=="Core":
        for mod in sys.modules.values():
            f=getattr(mod,"__file__",None)
            if f and Path(f).is_relative_to(REF):
                raise AssertionError(f)
    obs=Observe()
    with contextlib.ExitStack() as ctx:
        obs.install(env,ctx)
        tic=time.perf_counter()
        try:
            it=e.records([c])
            r=next(it)
        except RuntimeError as error:
            if "infeasible" not in str(error).lower():raise
            proof=e.witness(c,x.px.dur)
            if not proof:raise
            sec=time.perf_counter()-tic
            jobs,H=env["formal"].workload(c["counts"],c["scene_s"],10*c["deadline_ms"],10*c["tail_ms"])
            v=dict(status="proven_infeasible",case=c,diagnosis=proof,winner=None,plan=None,certificate=None,
                   jobs_hash=x.schedule_hash(jobs),jobs=jobs,H_ticks=H)
            r=dict(certificates={})
        else:
            sec=time.perf_counter()-tic
            v=e.delivery(r)
        it.close()
    st=v.get("search") or {}
    checks=st.get("screen_attempts",st.get("attempts",0))
    src,tr=obs.export(checks)
    plans=v["plan"]
    event=None; trajectory=None
    if plans is not None:
        assert x.schedule_hash(plans)==v["winner"]
        tt,power,_,_=x.cm.ledger(v["jobs"],plans,v["H_ticks"],v["entry"])
        z=np.r_[v["initial_rise_K"],1.,0.]
        states=[z]
        for dt,row in zip(np.diff(tt),power):
            M=x.cm.matrices(c["plant"],tuple(row[:8]),tuple(row[8:]),int(dt))[0]
            z=M@z
            states.append(z)
        assert abs(z[9]-v["certificate"]["J"])<1e-6
        mat=np.asarray(states)
        event=float(35+mat[:,x.px.obs].max())
        trajectory=dict(events=len(tt),ticks=digest(tt.astype("<i8").tobytes()),
               temperatures=digest(mat[:,:8].astype("<f8").tobytes()),end_rise_K=z[:8],peak_event_C=event)
    seeds=[a["id"] for a in st.get("events",[]) if a["stage"]=="construct"]
    picks=st.get("seeds_for_joint",[])
    certs=r["certificates"]
    assert checks<=384 and len(certs)<=24 and len(seeds)<=20 and len(picks)<=4
    assert st.get("screened",0)<=(20 if st.get("route")=="direct" else 128)
    profile=hashlib.sha256()
    for file in sorted(ALG.rglob("*")):
        if file.suffix in (".py",".json"):profile.update(file.read_bytes())
    j=v.pop("jobs")
    import numba, scipy
    result=dict(arm=arm,tag=tag,rep=rep,sec=sec,checks=checks,delivery=v,certificates=certs,
           event_peak_C=event,trajectory=trajectory,requests=len(j),seeds=seeds,picks=picks,
           joint_results=st.get("joint_results",[]),route=src.get("route"),source=digest(encoded(src)),
           trace=tr,engine=profile.hexdigest() if arm=="Core" else None,
           platform=[platform.system(),platform.release(),os.getenv("PROCESSOR_IDENTIFIER"),sys.version.split()[0],
                np.__version__,scipy.__version__,numba.__version__],threads=os.environ["NUMBA_NUM_THREADS"])
    raw=encoded(result)
    with target.open("xb") as out:out.write(raw)
    print(arm,tag,rep,v["status"],round(sec,3),checks,result["route"],flush=True)


if __name__=="__main__":
    arm,tag,number,path=sys.argv[1:]
    target=Path(path)
    if arm=="Core":
        sys.path.insert(0,str(ROOT))
        from algorithm.algorithm import _worker
        e=_worker()
        import maps, multirank, numpy
        execute(dict(x=e.x,np=numpy,formal=e.formal,RankedPaths=multirank.RankedPaths,
                     maps=maps,algorithm=e),tag,arm,int(number),target)
    else:
        with environment(arm.removeprefix("research")) as env:
            env["reset_menu"]()
            with env["globals_for_solve"]():
                execute(env,tag,arm,int(number),target)
