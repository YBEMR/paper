"""Verify true deadlines, final-window capacity and the extended energy objective."""
import hashlib
import inspect
import json
from pathlib import Path
import shutil
import sys
import time
from unittest.mock import patch

from deadline_adapter import bound

HERE=Path(__file__).resolve().parent
REG=HERE/"inputs"
OLD=HERE.parent/"ch3_formal_ambient_evaluation/config/ambient_physics_fixture/original35"
PARTS=("base_J","activity_J","switch_J","temperature_J","external_J")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def candidate_signature(tr,obj,dest):
    from simplified import expand
    api=tr.m.RUN[0]
    flow=tr.m.u2.make_flow(api,obj,dest)
    log=dict(actions=[],groups=[])
    pool,ok=expand(flow,0,[api.e.initial(flow)],"NT",time.perf_counter(),float("inf"),log)
    assert pool and ok
    raw=tr.m.u2.raw
    return dict(retained=len(pool),actions=len(log["actions"]),pool_sha256=digest(raw(list(pool.items()))),
                action_sha256=digest(raw(log["actions"])))


def constructor(tr,obj,dest):
    import frequency
    import literature
    import numpy as np
    import simplified
    import interface
    bench=sys.modules["frozen_bench"]
    api,fourth,_,_=tr.m.RUN
    with bound(tr,obj,REG) as (rows,changes):
        eng,flow=tr.m.build(obj,dest)
        actual=[r["deadline_tick"] for r in rows]
        assert eng.p.req==flow.p.req==rows and eng.D==flow.eng.D==actual
        assert eng.p.horizon==flow.p.horizon==flow.args[-1]==obj["horizon_ticks"]
        assert flow.windows==obj["windows"] and eng.groups[-1][-1]==len(rows)-1
        assert np.array_equal(flow.args[5],actual) and np.array_equal(eng.p.initial,flow.p.initial)
        assert flow.p.ta==eng.p.ta==35
        assert np.max(abs(flow.p.idle35+flow.p.idle_beta*(flow.p.initial-35)-flow.p.G@(flow.p.initial-35)))<1e-12
        assert simplified.synthesize is api.e.synthesize
        expected_capacity=1+obj["deadline_ms"]/1000
        assert simplified.synthesize.__globals__["window_capacity_s"]==expected_capacity
        probe=None
        if obj["id"]=="NEUTRAL":
            # At 1.20 s this integer fixture has no feasible added quota. At 1.30
            # and 1.40 s it has a different feasible integer face. Preserve the
            # frozen sampler's rule that always retains its supplied center.
            time_planes=np.array([[1.35,-.02,0.],[.1,.01,0.]])
            probe=simplified.synthesize(time_planes,np.empty((0,3)),[(0,0)],np.zeros(5),
                                        np.array([0.,1.,1.]),4,4,5)
            assert ((len(probe)==1)==(obj["deadline_ms"]==200))
            assert all(max(time_planes[:,0]+time_planes[:,1:]@v)<=expected_capacity+1e-9 for v in probe[1:])
        for j,indices in enumerate(eng.groups):
            assert all(rows[i]["scene"]==j and rows[i]["release_tick"]//10000==j for i in indices)
            assert len(indices)==(60 if obj["word"][j]=="L" else 100)
        n=len(rows)
        for u in (2,3):
            for reserve in (0,13):
                info=frequency.data_for(eng,range(n),u,reserve,None)
                assert np.array_equal(info[1],np.array(actual)-np.array(eng.q)-reserve)
                assert np.array_equal(info[0],eng.a) and np.array_equal(info[2],[(r["release_tick"]//10000)*10000 for r in rows])
                assert info[8].shape==(obj["horizon_ticks"]+1,)
        with patch.object(bench,"ACTIVE",flow,create=True):
            model=bench.operators()["Compact"](flow.p)
            assert model.d==tuple(actual) and model.n==n
        assert all(literature.hard_limit(flow.p,3*i+2)==actual[i] for i in range(n))
        if obj["id"]=="NEUTRAL":
            for method,mod in (("NT",api),("Q4",fourth)):
                p,_=interface.problem(method,mod,obj,dest/"interface")
                assert p.req==rows and p.horizon==obj["horizon_ticks"]
            # Exercise the frozen retry branch deterministically. data_for above
            # tests its real DP constraint arrays separately for every request.
            seen=[]
            def infeasible_trial(engine,config,reserve,trace):
                seen.append(reserve)
                assert engine.D==actual
                return config,[],0.,0.
            with patch.object(tr.m,"solve",infeasible_trial),patch.object(tr.m,"log",lambda *a,**kw:None), \
                 patch.object(tr.m,"timing",lambda *a:(False,-1,0.,None)):
                assert tr.m.optimize(eng,flow,(),(None,None,None,None),dest,"clock-probe",True) is None
            assert seen==[0,13] and eng.D==actual
        return dict(case=obj["case"],deadline_ms=obj["deadline_ms"],tail_ms=obj["tail_ms"],window_capacity_s=expected_capacity,
                    initial_C=flow.p.initial.tolist(),requests=n,horizon_ticks=eng.p.horizon,windows=flow.windows,
                    last_window_n=len(eng.groups[-1]),search_requests_sha256=digest(tr.m.u2.table(flow.p.req)),
                    handoff_requests_sha256=digest(tr.m.u2.table(eng.p.req)),dp_reserve_ticks=[0,13],
                    minimum_real_deadline=min(actual),maximum_real_deadline=max(actual),
                    ga_verified_requests=model.n,integer_capacity_probe=probe,
                    patched_functions=changes if obj["id"]=="NEUTRAL" else None)


def fixed(tr,obj,dest,native=False):
    import numpy as np
    import literature
    import model
    archive=json.loads((OLD/"plan.json").read_bytes())
    cfg=tr.m.genes(archive)
    eng,flow=tr.m.build(obj,dest)
    p=eng.p
    r=eng.replay(cfg)
    if r is None:
        assert obj["deadline_ms"]==200
        return dict(old_plan_timing_feasible=False)
    output=dest/"search"
    flow.eng.out=output
    c,trace=flow.certify(tr.m.u2.encoded(cfg))
    m=c["metrics"]
    actual=output/"evidence"/obj["case"]/c["plan_sha256"]
    plan=json.loads((actual/"plan.json").read_bytes())
    assert plan["rows"]==archive["rows"] and trace[0,0]==0 and trace[-1,1]==p.horizon and trace.shape[1]==31
    assert np.array_equal(trace[:-1,1],trace[1:,0]) and np.array_equal(trace[0,14:18],p.initial)
    assert all(p.finish(i,tuple(row))<=p.req[i//3]["deadline_tick"] for i,row in enumerate(plan["rows"]) if i%3==2)
    assert np.allclose(np.sum([m[k] for k in PARTS]),m["E_J"],rtol=0,atol=1e-8)
    assert abs(m["external_J"]-.3*p.horizon/10000)<1e-10
    parallel,trace2=eng.cert(cfg,r)
    assert parallel["metrics"]==m and np.array_equal(trace,trace2)
    book=literature.Calendar(p)
    for i,(u,k,t) in enumerate(plan["rows"]):
        book.add(i,u,k,t)
    external=sys.modules["experiment"].certify_native(flow,book,dest/"literature")
    assert external["metrics"]==m and external["plan_sha256"]==c["plan_sha256"]
    # Make the last post violate its actual deadline by one tick while still inside the accounting window.
    bad=list(map(tuple,plan["rows"]))
    idx=len(bad)-1
    u,k,_=bad[idx]
    bad[idx]=(u,k,p.req[-1]["deadline_tick"]-p.dur(idx,u,k)+1)
    assert p.finish(idx,bad[idx])<=p.horizon
    try:
        model.transitions(p,bad,frozenset(map(tuple,plan["low"])))
    except model.Invalid as exc:
        assert "deadline" in str(exc),str(exc)
    else:
        raise AssertionError("late completion accepted")
    if obj["tail_ms"]==301:
        old=json.loads((OLD/"certificate.json").read_bytes())
        with np.load(OLD/"trace.npz") as f: assert np.array_equal(trace,f["events"])
        assert c["metrics"]==old["metrics"] and c["plan_sha256"]==old["plan_sha256"] and c["E35_exact"]==old["E35_exact"]
    cert_summary=dict(old_plan_timing_feasible=True,status=m["status"],J=m["E_J"],direct_search_reference_J=c["E35_J"],
                      deadline_ms=obj["deadline_ms"],tail_ms=obj["tail_ms"],horizon_ticks=p.horizon,
                      parts={k:m[k] for k in PARTS},trace_sha256=digest(trace.tobytes()),min_slack_ms=m["min_deadline_slack_ms"],
                      last_completed_tick=max(p.finish(i,row) for i,row in enumerate(plan["rows"])),same_request_rows=True,
                      illegal_completion_tick=p.finish(idx,bad[idx]),illegal_rejected=True,plan_sha256=c["plan_sha256"])
    if not native:
        saved=HERE/"config"/"fixed_deadline_witnesses"/f"D{obj['deadline_ms']}_tail{obj['tail_ms']}"
        saved.mkdir(parents=True,exist_ok=True)
        for name in ("plan.json","certificate.json","trace.npz"):
            shutil.copyfile(actual/name,saved/name)
    return cert_summary


def input_and_physics(tr,cases,historical,dest):
    api=tr.m.RUN[0]
    with patch.object(api,"REG",REG),patch.object(tr.m.u2,"REG",REG):
        before=candidate_signature(tr,historical,dest/"historical-native-candidates")
        old=fixed(tr,historical,dest/"historical-native",True)
    with bound(tr,historical,REG):
        new=fixed(tr,historical,dest/"historical-registered")
        after=candidate_signature(tr,historical,dest/"historical-registered-candidates")
    assert before==after and old==new
    identity=[constructor(tr,o,dest/"checks") for o in cases.values()]
    physics={}
    for d in (200,300,400):
        obj=cases["NEUTRAL",d]
        with bound(tr,obj,REG):
            physics[d]=fixed(tr,obj,dest/f"D{d}")
    current=physics[300]
    assert current["J"]>old["J"] and current["last_completed_tick"]==old["last_completed_tick"]
    delta={k:current["parts"][k]-old["parts"][k] for k in PARTS}
    assert abs(delta["external_J"]-.03)<1e-10 and abs(delta["activity_J"])<1e-10
    return dict(passed=True,constructor_checks=identity,historical_candidate_regression=after,
                native_and_adapted_300_301_identical=True,historical_physics=old,fixed_schedule=physics,
                added_100ms_total_J=current["J"]-old["J"],added_100ms_parts_J=delta,
                added_100ms_reference_objective_J=current["direct_search_reference_J"]-old["direct_search_reference_J"])
