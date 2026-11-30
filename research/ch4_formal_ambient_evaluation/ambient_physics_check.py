"""Fixed-schedule electrothermal preflight for the three registered boundaries."""
import ast
import hashlib
import inspect
import json
import os
import resource
import shutil
import sys
import tempfile
import time
from pathlib import Path

from ambient_physics import install

HERE = Path(__file__).resolve().parent
PREVIOUS = HERE.parent / "ch3_formal_energy_evaluation"
FIXTURE = HERE / "config/ambient_physics_fixture"
PARTS = ("base_J","activity_J","switch_J","temperature_J","external_J")
SOURCE_COMMIT = "b7998513e9712775dfe8e26723ff00dd37eac2d9"
sha = lambda data: hashlib.sha256(data).hexdigest()


def read(path):
    return json.loads(path.read_bytes())


def classifier_probes(fn):
    """Execute only the original classification statements with diagnostic bounds."""
    tree = ast.parse(inspect.getsource(fn)).body[0]
    start = next(i for i,s in enumerate(tree.body) if isinstance(s,ast.Assign)
                 and any(getattr(t,"id",None)=="status" for t in s.targets))
    assert isinstance(tree.body[start+1],ast.If) and tree.body[start+1].test.id=="cert"
    classify = compile(ast.fix_missing_locations(ast.Module(tree.body[start:start+2],[])),
                       "<frozen continuous classification>","exec")
    examples = ((79.9995,80.,20.,20.001,"SAFE"),(80.02,80.0201,30.,30.001,"HOT"),
                (79.9999,80.0001,30.,30.001,"UNRESOLVED"),(100.01,100.0101,40.,40.001,"OUT_OF_MODEL"),
                (60.,60.0001,19.97,19.971,"OUT_OF_MODEL"),(99.9999,100.0001,30.,30.001,"UNRESOLVED"))
    records=[]
    for lo,hi,mn,mnu,expected in examples:
        ns=dict(cert=True,lo=[lo],hi=[hi],mn=[mn],mnu=[mnu],err=1e-9)
        exec(classify,ns)
        assert ns["status"]==expected, (lo,hi,mn,mnu,expected,ns["status"])
        records.append(dict(peak_lo=lo,peak_hi=hi,minimum_lo=mn,minimum_hi=mnu,status=expected))
    return records


def shadow(flow,trace):
    """Independent absolute-temperature ODE, exact matrix exponential per physical event."""
    import numpy as np
    from scipy.linalg import expm
    p=flow.p
    x=np.r_[p.initial,1.,0.]
    predicted=p.initial.copy()
    search_err=0.; thermal_err=0.
    for row in trace:
        dt=(row[1]-row[0])/10000
        base,slope=row[2:6],row[6:10]
        matrix=np.zeros((6,6))
        matrix[:4,:4]=(np.diag(slope)-p.G)/p.cap[:,None]
        matrix[:4,4]=(p.G@np.full(4,float(p.ta))+base-35*slope)/p.cap
        matrix[5,:4]=slope
        matrix[5,4]=-35*sum(slope)
        x=expm(dt*matrix)@x
        predicted=flow.propagate(predicted,row[2:10],dt)
        search_err=max(search_err,float(max(abs(predicted-row[18:22]))))
        thermal_err=max(thermal_err,float(max(abs(x[:4]-row[18:22]))))
    assert max(search_err,thermal_err)<1e-7
    return dict(max_event_search_vs_certificate_C=search_err,
                max_absolute_ode_vs_certificate_C=thermal_err,independent_temperature_J=float(x[5]))


def check_one(tr,frequency,literature,lib,ta,scratch):
    import numpy as np
    oldplan=read(FIXTURE/"original35/plan.json")
    oldcert=read(FIXTURE/"original35/certificate.json")
    first=read(PREVIOUS/"config/admission_pass.json")["cells"]["C2"]["first"]
    assert oldcert["plan_sha256"]==first["plan"]==sha((FIXTURE/"original35/plan.json").read_bytes().strip())
    old_npz=FIXTURE/"original35/trace.npz"
    with np.load(old_npz) as original:
        old_trace=original["events"]
    input_sha=sha((FIXTURE/"inputs/neutral.csv").read_bytes())
    obj=dict(word="LL",ambient=ta,case=f"NEUTRAL_LL_T{ta}",input="neutral.csv",input_sha256=input_sha,
             horizon_ticks=23010)
    api=tr.m.RUN[0]
    api.REG=tr.m.u2.REG=FIXTURE
    raw=scratch/f"T{ta}"
    raw.mkdir()
    e,flow=tr.m.build(obj,raw)
    p=flow.p
    assert e.p.ta==p.ta==ta and e.p.horizon==p.horizon==23010
    assert np.array_equal(e.p.initial,p.initial) and np.array_equal(api.e.initial(flow)["temperature"],p.initial)
    residual=p.idle35+p.idle_beta*(p.initial-35)-p.G@(p.initial-ta)
    assert max(abs(residual))<1e-12 and min(p.initial)>ta
    # The same trace-bound scheduling decisions are certified through both engines.
    cfg=tr.m.genes(oldplan)
    code=tr.m.u2.encoded(cfg)
    target=raw/"search"; flow.eng.out=target
    cert,trace=flow.certify(code)
    search_dir=target/"evidence"/obj["case"]/cert["plan_sha256"]
    plan=read(search_dir/"plan.json")
    assert plan["rows"]==oldplan["rows"] and plan["low"]==oldplan["low"] and cert["switches"]==oldcert["switches"]
    assert np.array_equal(trace[:,:14],old_trace[:,:14]) and np.array_equal(trace[0,14:18],p.initial)
    assert trace[0,0]==0 and trace[-1,1]==p.horizon and np.array_equal(trace[:-1,18:22],trace[1:,14:18])
    handoff,other=e.cert(cfg,e.replay(cfg))
    assert handoff["metrics"]==cert["metrics"] and np.array_equal(other,trace)
    # Both per-task literature methods call this native physical evaluator.
    book=literature.Calendar(p)
    probe=literature.HeatProbe(p)
    idle_probe=probe.peak()
    assert abs(idle_probe-max(p.initial))<1e-9
    for i,(u,k,t) in enumerate(plan["rows"]):
        book.add(i,u,k,t)
        probe.add(i,u,k,t,1)
    native=lib.certify_native(flow,book,raw/"native")
    assert native["metrics"]==cert["metrics"] and native["plan_sha256"]==cert["plan_sha256"]
    envelope=shadow(flow,trace)
    met=cert["metrics"]
    sum5=sum(met[k] for k in PARTS)
    assert abs(sum5-met["E_J"])<1e-8 and abs(met["temperature_J"]-envelope["independent_temperature_J"])<1e-8
    assert abs(met["external_J"]-.3*p.horizon/10000)<1e-12 and abs(met["switch_J"]-.0015*len(cert["switches"]))<1e-12
    assert cert["E35_exact"]==oldcert["E35_exact"] and abs(cert["E35_J"]+met["temperature_J"]-sum5)<1e-8
    assert np.allclose([met[k] for k in PARTS if k!="temperature_J"],
                       [oldcert["metrics"][k] for k in PARTS if k!="temperature_J"],rtol=0,atol=1e-10)
    if ta==35:
        assert met==oldcert["metrics"] and cert["plan_sha256"]==oldcert["plan_sha256"]
        assert np.array_equal(trace,old_trace)
    dp={}
    for u in (2,3):
        ids=[i for i,(unit,k) in enumerate(cfg) if unit==u]
        args=frequency.data_for(e,ids,u,0,trace)
        beta,idle_beta,actual=args[6:9]
        t=np.r_[trace[:,0],trace[-1,1]]
        knots=np.r_[trace[:,14+u],trace[-1,18+u]]
        expected=float(np.dot(np.diff(t),(knots[1:]+knots[:-1])*.5-35))
        delta=e.scale/10000
        for k,v in enumerate(idle_beta):
            assert v==(p.idle[u,k][1]-p.idle[u,0][1])*delta
        for i,gene in enumerate(ids):
            assert all(v==(p.profile[e.types[gene]+".main",u,k][2]-p.idle[u,0][1])*delta
                       for k,v in enumerate(beta[i]))
        assert np.isclose(actual[-1],expected,rtol=1e-11,atol=1e-7)
        dp[("GPU","NPU")[u-2]]=dict(integral_K_seconds=float(actual[-1]/10000),
            independent_K_seconds=expected/10000,scaled_busy_slope_sha256=sha(beta.tobytes()),
            scaled_idle_slope_sha256=sha(idle_beta.tobytes()))
    stored=FIXTURE/f"T{ta}"
    stored.mkdir(exist_ok=True)
    for n in ("plan.json","certificate.json","trace.npz"):
        shutil.copyfile(search_dir/n,stored/n)
    return dict(initial_C=p.initial.tolist(),max_idle_balance_residual_W=float(max(abs(residual))),
                plan=cert["plan_sha256"],certificate_sha256=sha((stored/"certificate.json").read_bytes()),
                trace_sha256=sha(trace.tobytes()),trace_columns=31,trace_rows=len(trace),
                starts_at_tick=0,horizon_ticks=p.horizon,energy_tail_ms=301,thermal_limit_C=80,
                status=met["status"],peak_hi_C=met["peak_hi"],minimum_lo_C=met["minimum_lo"],
                min_deadline_slack_ms=met["min_deadline_slack_ms"],energy_J=met["E_J"],
                reference_energy_35_J=cert["E35_J"],parts_J={k:met[k] for k in PARTS},
                closure_residual_J=sum5-met["E_J"],energy_bounds_J=met["E_bounds"],
                zhou_empty_probe_peak_C=float(idle_probe),zhou_full_approximate_probe_C=float(probe.peak()),
                search_propagator=flow.propagate.__name__,direct_DP=dp,
                search_handoff_and_per_task_certifier_agree=True,**envelope)


def main():
    start=time.perf_counter()
    sys.path.insert(0,str(PREVIOUS))
    from run_formal import load_runtime
    with tempfile.TemporaryDirectory() as folder:
        scratch=Path(folder)
        os.environ.update(U1_OUT=str(scratch/"scratch"),M1G_RAW=str(scratch/"template"),NUMBA_CACHE_DIR=str(scratch/"jit"))
        unit=load_runtime(scratch)
        import transfer as tr
        tr.init()
        import frequency, literature, heat, model, adapter
        from simplified import expand
        bench=unit.load_bench()
        lib=sys.modules["experiment"]
        assert tr.m.optimize.__globals__["solve"] is frequency.solve
        assert frequency.solve.__globals__["data_for"] is frequency.data_for
        assert lib.zhou.__globals__["HeatProbe"] is literature.HeatProbe
        assert lib.li_map is literature.li_map and lib.certify_native.__globals__["evaluate"] is heat.evaluate
        assert bench.m is tr.m and tr.f.m is tr.paired.hot.m is tr.m
        assert "c.propagate" in inspect.getsource(expand)
        native=tr.m.build
        registrations={}
        for ta in (35,25,45):
            tr.m.build=native
            install(tr,ta)
            assert (tr.m.build is native)==(ta==35)
            registrations[str(ta)]=check_one(tr,frequency,literature,lib,ta,scratch)
        totals=[registrations[str(ta)]["energy_J"] for ta in (25,35,45)]
        assert totals[0]<totals[1]<totals[2]
        probes=classifier_probes(heat.evaluate)
        files=[("handoff_before_ambient_binding",inspect.getsourcefile(native)),("adapter",adapter.__file__),
               ("search_expansion",inspect.getsourcefile(expand)),("model",model.__file__),("continuous_certificate",heat.__file__),
               ("dp_cost",frequency.__file__),("dp_native",Path(frequency.__file__).with_name("dp.so")),
               ("dp_cpp",Path(frequency.__file__).with_name("dp.cpp")),("literature",literature.__file__),
               ("baseline_certification",lib.__file__),("direct_safe_hot",tr.cold.__file__),
               ("ambient_interface",HERE/"ambient_physics.py")]
        source={label:dict(file=str(path),sha256=sha(Path(path).read_bytes())) for label,path in files}
    usage=resource.getrusage(resource.RUSAGE_SELF)
    result=dict(passed=True,fixture="first certified C2 schedule of the frozen neutral admission, 2 light windows",
                reference_commit=SOURCE_COMMIT,reference_plan=read(FIXTURE/"original35/certificate.json")["plan_sha256"],
                reference_certificate_sha256=sha((FIXTURE/"original35/certificate.json").read_bytes()),
                input_sha256=sha((FIXTURE/"inputs/neutral.csv").read_bytes()),requests=120,
                power_reference_C=35,valid_temperature_C=[20,100],thermal_limit_C=80,temperatures=registrations,
                classifier_bound_probes=probes,source_sha256=source,formal_solves=0,
                cpu_s=usage.ru_utime+usage.ru_stime,wall_s=time.perf_counter()-start)
    path=HERE/"config/ambient_physics.json"
    path.write_text(json.dumps(result,indent=2,allow_nan=False)+"\n",encoding="utf8")
    print("Fixed-schedule regression passed:",[(x,registrations[x]["energy_J"]) for x in ("25","35","45")])


if __name__=="__main__": main()

