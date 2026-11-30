"""Exercise the frozen HOT handoff and actual direct optimizer on a neutral witness."""
import inspect
import json
import os
from pathlib import Path
import sys
import tempfile
import time

from ambient_physics import install

HERE = Path(__file__).resolve().parent
FIXTURE = HERE/"config/ambient_physics_fixture"
sys.path.insert(0,str(HERE.parent/"ch3_formal_energy_evaluation"))
from formal_data import dump, read_json, records
from run_formal import load_runtime


def probe(tr, temperature, folder):
    import heat
    import numpy as np

    f, m, online = tr.f, tr.m, tr.paired.online
    native = m.build
    install(tr,temperature)
    bound = m.build
    bindings = []
    def build(obj, target):
        eng, flow = bound(obj, target)
        assert eng.p.ta == flow.p.ta == temperature
        assert np.array_equal(eng.p.initial,flow.p.initial)
        bindings.append(dict(path=target.relative_to(folder).as_posix(), ambient=eng.p.ta,
                             initial_C=eng.p.initial.tolist()))
        return eng, flow
    m.build = build
    m.u2.REG = m.RUN[0].REG = FIXTURE
    proof = read_json(HERE/"config/ambient_physics.json")
    obj = dict(case=f"NEUTRAL_LL_T{temperature}",word="LL",ambient=temperature,
               horizon_ticks=23010,input="neutral.csv",input_sha256=proof["input_sha256"])
    eng, flow = m.build(obj,folder/"handoff")
    eng.out = folder/"search/physical"
    row = proof["temperatures"][str(temperature)]
    cfg = m.genes(read_json(FIXTURE/"original35/plan.json"))
    engine_heat = eng.cert.__globals__
    symbol = next(k for k,v in engine_heat.items() if v is heat.evaluate)
    thermal = engine_heat[symbol]
    source = inspect.getsource(thermal)
    change = 'max(hi)<=80 else "HOT" if max(lo)>80'
    assert source.count(change)==1
    threshold = float(max(eng.p.initial))-0.1
    patched = source.replace(change,f'max(hi)<={threshold!r} else "HOT" if max(lo)>{threshold!r}')
    context = dict(thermal.__globals__)
    exec(compile(patched,"<neutral HOT classifier fixture>","exec"),context)
    engine_heat[symbol] = context[thermal.__name__]
    try:
        hot, hot_trace = eng.cert(cfg,eng.replay(cfg))
    finally:
        engine_heat[symbol] = thermal
    point = m.endpoint(hot)
    assert point["status"]=="HOT" and point["slack"]>=0 and point["peak"]==max(row["peak_hi_C"])
    assert hot["plan_sha256"]==row["plan"] and np.array_equal(hot_trace[0,14:18],row["initial_C"])
    start = time.perf_counter()
    f.ORIGIN = m.CLOCK = start
    original = online.select, online.refine_hot, f.arm_alarm
    # Force the nomination only in this fixture. The HOT handoff, DP and
    # post-optimization continuous certification run at the registered model.
    seed = {"t":0., "point":point}
    online.select = lambda *args: ([seed],{"fixture":True})
    online.refine_hot = tr.cold.direct
    f.arm_alarm = lambda _deadline: None
    try:
        online.refine(obj,folder,[seed])
    finally:
        online.select, online.refine_hot, f.arm_alarm = original
        m.build = native
    events = records(folder/"refine.jsonl")
    assert [e["rank"] for e in events if e["event"]=="map_end"]==[4]
    assert any(e["event"]=="map_start" and e["kind"]=="HOT" for e in events)
    certs = [e["point"] for e in events if e["event"]=="certificate" and e["stage"]=="map4/direct"]
    assert certs and bindings[-1]["path"]=="map4/handoff"
    for cert in certs:
        p = folder/"map4/direct/evidence"/obj["case"]/cert["plan"]/"trace.npz"
        with np.load(p,allow_pickle=False) as data:
            assert np.array_equal(data["events"][0,14:18],row["initial_C"])
        assert cert["status"]=="SAFE" and cert["peak"]<=80
    return dict(neutral_seed_threshold_C=threshold, seed=point, results=certs, binds=bindings,
                actual_direct=True, live_thermal_limit_C=80, wall_s=time.perf_counter()-start)


def main():
    with tempfile.TemporaryDirectory() as folder:
        scratch = Path(folder)
        os.environ.update(U1_OUT=str(scratch/"scratch"),M1G_RAW=str(scratch/"template"),
                          NUMBA_CACHE_DIR=str(scratch/"jit"))
        load_runtime(scratch)
        import transfer as tr
        tr.init()
        evidence = {str(t):probe(tr,t,scratch/f"T{t}") for t in (25,35,45)}
    dump(HERE/"config/hot_preflight.json",dict(passed=True, temperatures=evidence,
         fixture_only="Lower diagnostic threshold for seed certification and forced HOT nomination; all three actual HOT mapping calls and post-DP certification use the frozen 80 C model."))
    print("HOT direct handoff passed at 25, 35 and 45 C")


if __name__=="__main__":
    main()
